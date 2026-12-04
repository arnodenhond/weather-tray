"""Weather Tray application lifecycle, background updates, and menu actions."""

from __future__ import annotations

import fcntl
import logging
import os
import signal
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from .icons import describe_weather, notifier_pixmaps, weather_kind
from . import paths, storage
from .sni import StatusNotifierItem
from .ui import ForecastWindow, SettingsDialog, temperature_icon_text, temperature_text, wind_direction, wind_text
from .weather import WeatherError, fetch_weather, search_locations


class WeatherTrayApp:
    def __init__(self):
        paths.ensure_dirs()
        self._lock = paths.LOCK_FILE.open("a+")
        try:
            fcntl.flock(self._lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Weather Tray is already running.") from exc

        self.config = storage.load_config()
        self.location = self.config.get("location")
        cached = storage.load_cache()
        if cached and self._same_location(self.location, cached.get("location")):
            self.weather = cached.get("weather")
            self.last_success = cached.get("fetched_at")
        else:
            self.weather = None
            self.last_success = None
        self.error: str | None = None
        self.in_flight = False
        self._request_revision = 0
        self.retry_count = 0
        self.next_refresh = time.monotonic()
        self.forecast_window: ForecastWindow | None = None
        self.settings_dialog: SettingsDialog | None = None
        self._quit_requested = False
        self.pid_file = paths.APP_STATE_DIR / "weather-tray.pid"
        self._write_pid()

        self.tray = StatusNotifierItem(self.open_forecast, self._menu_action)
        self._update_tray()
        GLib.timeout_add_seconds(15, self._check_refresh)
        signal.signal(signal.SIGTERM, lambda *_args: GLib.idle_add(self.quit))
        signal.signal(signal.SIGINT, lambda *_args: GLib.idle_add(self.quit))

        if self.location:
            if not self.weather or self._cache_age() >= self._refresh_seconds():
                GLib.idle_add(self.refresh_now)
            else:
                self.next_refresh = time.monotonic() + max(1, self._refresh_seconds() - self._cache_age())
        else:
            GLib.idle_add(self.open_settings)

    def _write_pid(self) -> None:
        temporary = self.pid_file.with_suffix(".tmp")
        temporary.write_text(f"{os.getpid()}\n", encoding="ascii")
        os.replace(temporary, self.pid_file)

    def _refresh_seconds(self) -> int:
        return int(self.config.get("refresh_minutes", 30)) * 60

    @staticmethod
    def _same_location(first: dict[str, Any] | None, second: Any) -> bool:
        if not isinstance(first, dict) or not isinstance(second, dict):
            return False
        try:
            return (
                abs(float(first["latitude"]) - float(second["latitude"])) < 0.00001
                and abs(float(first["longitude"]) - float(second["longitude"])) < 0.00001
            )
        except (KeyError, TypeError, ValueError):
            return False

    def _cache_age(self) -> float:
        if not self.last_success:
            return float("inf")
        try:
            fetched = datetime.fromisoformat(str(self.last_success))
            if fetched.tzinfo is None:
                fetched = fetched.replace(tzinfo=datetime.now().astimezone().tzinfo)
            return max(0.0, (datetime.now().astimezone() - fetched).total_seconds())
        except (TypeError, ValueError):
            return float("inf")

    def _is_stale(self) -> bool:
        return bool(self.error) or self._cache_age() > self._refresh_seconds()

    def _check_refresh(self) -> bool:
        if not self._quit_requested and self.location and not self.in_flight and time.monotonic() >= self.next_refresh:
            self.refresh_now()
        return not self._quit_requested

    def refresh_now(self) -> bool:
        if not self.location:
            self.open_settings()
            return False
        if self.in_flight:
            return False
        self.in_flight = True
        self.error = None
        self._update_tray()
        location = dict(self.location)
        days = int(self.config.get("forecast_days", 7))
        request_revision = self._request_revision

        def worker() -> None:
            try:
                result = fetch_weather(location, days)
                GLib.idle_add(self._fetch_succeeded, result, location, request_revision)
            except Exception as exc:
                GLib.idle_add(self._fetch_failed, str(exc), request_revision)

        threading.Thread(target=worker, name="weather-update", daemon=True).start()
        return False

    def _fetch_succeeded(self, result: dict[str, Any], location: dict[str, Any], request_revision: int) -> bool:
        if request_revision != self._request_revision:
            self.in_flight = False
            self.refresh_now()
            return False
        try:
            storage.save_cache(result, location)
        except OSError as exc:
            logging.warning("Weather was updated, but the cache could not be saved: %s", exc)
        self.weather = result
        self.last_success = result.get("fetched_at")
        self.error = None
        self.in_flight = False
        self.retry_count = 0
        self.next_refresh = time.monotonic() + self._refresh_seconds()
        self._update_tray()
        return False

    def _fetch_failed(self, message: str, request_revision: int) -> bool:
        if request_revision != self._request_revision:
            self.in_flight = False
            self.refresh_now()
            return False
        self.error = message or "Weather update failed."
        self.in_flight = False
        self.retry_count += 1
        backoff = min(self._refresh_seconds(), 60 * (2 ** min(self.retry_count - 1, 8)))
        self.next_refresh = time.monotonic() + max(60, backoff)
        self._update_tray()
        return False

    def search_location(self, query: str, callback: Callable[[list[dict[str, Any]] | None, str | None], None]) -> None:
        def worker() -> None:
            try:
                result = search_locations(query)
                error = None
            except WeatherError as exc:
                result, error = None, str(exc)
            except Exception as exc:
                result, error = None, str(exc)
            GLib.idle_add(lambda: (callback(result, error), False)[1])

        threading.Thread(target=worker, name="weather-geocoding", daemon=True).start()

    def save_settings(self, config: dict[str, Any]) -> None:
        previous_location = self.location
        previous_days = int(self.config.get("forecast_days", 7))
        self.config = config
        self.location = config.get("location")
        location_changed = not self._same_location(previous_location, self.location)
        if location_changed or int(self.config.get("forecast_days", 7)) != previous_days:
            self._request_revision += 1
        if location_changed:
            self.weather = None
            self.last_success = None
            self.error = None
        storage.save_config(self.config)
        self.set_autostart(bool(self.config.get("autostart", True)))
        self.next_refresh = time.monotonic()
        if self.location and (self.location != previous_location or not self.weather):
            self.refresh_now()
        else:
            self._update_tray()
            if self.weather and self.location:
                self.refresh_now()

    def set_autostart(self, enabled: bool) -> None:
        autostart_dir = paths.CONFIG_HOME / "autostart"
        desktop_file = autostart_dir / "weather-tray.desktop"
        marker = "X-Weather-Tray-Managed=true"
        if not enabled:
            try:
                if marker in desktop_file.read_text(encoding="utf-8"):
                    desktop_file.unlink()
            except FileNotFoundError:
                pass
            return
        launcher = Path.home() / ".local/bin/weather-tray"
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Weather Tray\n"
            "Comment=Current weather and forecast in the system tray\n"
            f"Exec={launcher}\n"
            "TryExec=" + str(launcher) + "\n"
            "Terminal=false\n"
            "StartupNotify=false\n"
            "X-GNOME-Autostart-enabled=true\n"
            f"{marker}\n"
        )
        autostart_dir.mkdir(parents=True, exist_ok=True)
        if desktop_file.exists() and marker not in desktop_file.read_text(encoding="utf-8"):
            return
        self._atomic_text(desktop_file, content, 0o644)

    @staticmethod
    def _atomic_text(path: Path, content: str, mode: int) -> None:
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_text(content, encoding="utf-8")
        os.chmod(temporary, mode)
        os.replace(temporary, path)

    def open_forecast(self) -> bool:
        if not self.location:
            self.open_settings()
            return False
        if self.forecast_window is None:
            self.forecast_window = ForecastWindow(self)
        self.forecast_window.update(self.weather, self.location, self.config, self._is_stale())
        self.forecast_window.show()
        return False

    def open_settings(self) -> bool:
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self)
        else:
            self.settings_dialog.present()
        return False

    def _menu_action(self, action: str) -> None:
        actions = {
            "forecast": self.open_forecast,
            "refresh": self.refresh_now,
            "settings": self.open_settings,
            "quit": self.quit,
        }
        callback = actions.get(action)
        if callback:
            GLib.idle_add(callback)

    def _menu(self) -> list[dict[str, Any]]:
        location = str(self.location.get("name", "Choose location")) if self.location else "Choose location in Settings"
        rows: list[dict[str, Any]] = [
            {"id": 1, "label": location, "enabled": False},
        ]
        if self.weather:
            current = self.weather.get("current", {})
            temp = temperature_text(current.get("temperature_2m"), self.config.get("temperature_unit", "celsius"), 0)
            rows.extend(
                (
                    {"id": 2, "label": f"{temp} · {describe_weather(current.get('weather_code'))}", "enabled": False},
                    {"id": 3, "label": f"Feels like {temperature_text(current.get('apparent_temperature'), self.config.get('temperature_unit', 'celsius'), 0)}", "enabled": False},
                    {"id": 4, "label": f"Humidity {current.get('relative_humidity_2m', '—')}% · Wind {wind_text(current.get('wind_speed_10m'), self.config.get('wind_speed_unit', 'kmh'))} {wind_direction(current.get('wind_direction_10m'))}", "enabled": False},
                    {"id": 5, "separator": True},
                )
            )
            daily = self.weather.get("daily", {})
            dates = daily.get("time", [])
            highs = daily.get("temperature_2m_max", [])
            lows = daily.get("temperature_2m_min", [])
            codes = daily.get("weather_code", [])
            rain = daily.get("precipitation_probability_max", [])
            children = []
            for index in range(min(int(self.config.get("forecast_days", 7)), len(dates))):
                try:
                    day = datetime.fromisoformat(str(dates[index])).strftime("%a")
                except ValueError:
                    day = str(dates[index])
                low = temperature_text(lows[index] if index < len(lows) else None, self.config.get("temperature_unit", "celsius"), 0)
                high = temperature_text(highs[index] if index < len(highs) else None, self.config.get("temperature_unit", "celsius"), 0)
                code = codes[index] if index < len(codes) else None
                chance = rain[index] if index < len(rain) and rain[index] is not None else "—"
                children.append({"id": 20 + index, "label": f"{day}  {describe_weather(code)}  {low}–{high} · {chance}%", "enabled": False})
            if children:
                rows.append({"id": 6, "label": f"{int(self.config.get('forecast_days', 7))}-day forecast", "children": children})
        else:
            rows.append({"id": 2, "label": self.error or "Waiting for weather data", "enabled": False})
        rows.extend(
            (
                {"id": 7, "separator": True},
                {"id": 8, "label": "Open detailed forecast", "action": "forecast"},
                {"id": 9, "label": "Refresh now", "enabled": not self.in_flight, "action": "refresh"},
                {"id": 10, "label": "Settings…", "action": "settings"},
                {"id": 11, "separator": True},
                {"id": 12, "label": self._last_update_label(), "enabled": False},
                {"id": 13, "label": "Quit Weather Tray", "action": "quit"},
            )
        )
        return rows

    def _last_update_label(self) -> str:
        if not self.last_success:
            return "No successful update yet"
        try:
            updated = datetime.fromisoformat(str(self.last_success)).strftime("%H:%M")
        except ValueError:
            updated = str(self.last_success)
        return f"Last updated {updated}{' · stale' if self._is_stale() else ''}"

    def _tray_description(self) -> str:
        if not self.location:
            return "Choose a location in Weather Tray Settings."
        if not self.weather:
            return self.error or "Waiting for weather data."
        current = self.weather.get("current", {})
        unit = self.config.get("temperature_unit", "celsius")
        stale = "Weather data is stale. " if self._is_stale() else ""
        last = self._last_update_label()
        return (
            f"{self.location.get('name', 'Weather')} — "
            f"{temperature_text(current.get('temperature_2m'), unit, 1)}, "
            f"{describe_weather(current.get('weather_code'))}. {stale}{last}."
        )

    def _update_tray(self) -> None:
        if not hasattr(self, "tray"):
            return
        current = self.weather.get("current", {}) if self.weather else {}
        code = current.get("weather_code")
        day = bool(current.get("is_day", 1))
        kind = weather_kind(code, day)
        if not self.config.get("show_weather_icon", True):
            kind = "blank"
        if self.config.get("show_temperature", True):
            if self.weather:
                temp = temperature_icon_text(current.get("temperature_2m"), self.config.get("temperature_unit", "celsius"))
            else:
                temp = "--°" if not self.location else "…"
        else:
            temp = ""
        self.tray.update(
            notifier_pixmaps(kind, temp, self._is_stale() if self.weather else False),
            str(self.location.get("name", "Weather Tray")) if self.location else "Weather Tray",
            self._tray_description(),
        )
        self.tray.update_menu(self._menu())
        if self.forecast_window and self.forecast_window.window.get_visible():
            self.forecast_window.update(self.weather, self.location, self.config, self._is_stale())

    def quit(self) -> bool:
        if self._quit_requested:
            return False
        self._quit_requested = True
        self.tray.close()
        if self.forecast_window:
            self.forecast_window.window.destroy()
        if self.settings_dialog:
            self.settings_dialog.dialog.destroy()
        try:
            self.pid_file.unlink()
        except FileNotFoundError:
            pass
        try:
            fcntl.flock(self._lock.fileno(), fcntl.LOCK_UN)
            self._lock.close()
        except OSError:
            pass
        Gtk.main_quit()
        return False


def request_quit() -> bool:
    pid_file = paths.APP_STATE_DIR / "weather-tray.pid"
    try:
        pid = int(pid_file.read_text(encoding="ascii").strip())
        command = Path(f"/proc/{pid}/cmdline").read_bytes()
        if b"weather_tray" not in command:
            return False
        os.kill(pid, signal.SIGTERM)
        return True
    except (OSError, ValueError):
        return False
