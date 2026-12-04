"""Compact GTK3 forecast and settings windows."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from .icons import draw_weather, weather_kind


def _number(value: Any, decimals: int = 0) -> str:
    try:
        return f"{float(value):.{decimals}f}"
    except (TypeError, ValueError):
        return "—"


def to_temperature(value: Any, unit: str) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number * 9 / 5 + 32 if unit == "fahrenheit" else number


def temperature_text(value: Any, unit: str, decimals: int = 0) -> str:
    converted = to_temperature(value, unit)
    if converted is None:
        return "—"
    suffix = "°F" if unit == "fahrenheit" else "°C"
    return f"{converted:.{decimals}f}{suffix}"


def temperature_icon_text(value: Any, unit: str) -> str:
    converted = to_temperature(value, unit)
    return "--°" if converted is None else f"{converted:.0f}°"


def wind_value(value: Any, unit: str) -> float | None:
    try:
        kmh = float(value)
    except (TypeError, ValueError):
        return None
    return {
        "kmh": kmh,
        "mph": kmh / 1.609344,
        "ms": kmh / 3.6,
        "kn": kmh / 1.852,
    }.get(unit, kmh)


def wind_text(value: Any, unit: str, decimals: int = 0) -> str:
    converted = wind_value(value, unit)
    if converted is None:
        return "—"
    label = {"kmh": "km/h", "mph": "mph", "ms": "m/s", "kn": "kn"}.get(unit, "km/h")
    return f"{converted:.{decimals}f} {label}"


def wind_direction(value: Any) -> str:
    try:
        angle = float(value) % 360
    except (TypeError, ValueError):
        return "—"
    compass = ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")
    return compass[int((angle + 11.25) / 22.5) % 16]


class WeatherGlyph(Gtk.DrawingArea):
    def __init__(self, code: Any, is_day: bool = True, size: int = 34):
        super().__init__()
        self.code = code
        self.is_day = is_day
        self.set_size_request(size, size)
        self.connect("draw", self._draw)

    def _draw(self, _widget: Gtk.Widget, ctx: cairo.Context) -> bool:
        allocation = self.get_allocation()
        size = float(min(allocation.width, allocation.height))
        ctx.save()
        ctx.translate((allocation.width - size) / 2, (allocation.height - size) / 2)
        ctx.scale(size / 64, size / 64)
        draw_weather(ctx, weather_kind(self.code, self.is_day), 64)
        ctx.restore()
        return False


class TemperatureRange(Gtk.DrawingArea):
    def __init__(self, low: Any, high: Any, minimum: float, maximum: float):
        super().__init__()
        self.low = low
        self.high = high
        self.minimum = minimum
        self.maximum = maximum
        self.set_size_request(72, 14)
        self.connect("draw", self._draw)

    def _draw(self, _widget: Gtk.Widget, ctx: cairo.Context) -> bool:
        width = max(1.0, float(self.get_allocated_width()))
        height = max(1.0, float(self.get_allocated_height()))
        pad = 3.0
        line_y = height / 2
        ctx.set_line_width(4)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_source_rgba(0.52, 0.62, 0.72, 0.25)
        ctx.move_to(pad, line_y)
        ctx.line_to(width - pad, line_y)
        ctx.stroke()
        span = max(0.1, self.maximum - self.minimum)
        try:
            x1 = pad + (float(self.low) - self.minimum) / span * (width - 2 * pad)
            x2 = pad + (float(self.high) - self.minimum) / span * (width - 2 * pad)
        except (TypeError, ValueError):
            return False
        x1 = max(pad, min(width - pad, x1))
        x2 = max(pad, min(width - pad, x2))
        ctx.set_source_rgb(0.18, 0.62, 0.91)
        ctx.move_to(x1, line_y)
        ctx.line_to(max(x1 + 3, x2), line_y)
        ctx.stroke()
        return False


class ForecastWindow:
    def __init__(self, app: Any):
        self.app = app
        self.window = Gtk.Window(title="Weather Tray — Forecast")
        self.window.set_default_size(520, 700)
        self.window.set_border_width(14)
        self.window.connect("delete-event", self._hide)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.scroll.add(self.body)
        self.window.add(self.scroll)
        self.last_signature: tuple[Any, ...] | None = None

    @staticmethod
    def _hide(window: Gtk.Window, _event: Any) -> bool:
        window.hide()
        return True

    def show(self) -> None:
        self.window.show_all()
        self.window.present()

    def update(self, weather: dict[str, Any] | None, location: dict[str, Any] | None, config: dict[str, Any], stale: bool) -> None:
        signature = (weather and weather.get("fetched_at"), location and location.get("name"), stale, config.get("temperature_unit"), config.get("wind_speed_unit"))
        if signature == self.last_signature:
            return
        self.last_signature = signature
        for child in self.body.get_children():
            self.body.remove(child)
            child.destroy()
        if not weather or not location:
            self.body.pack_start(self._section_title("Weather Tray"), False, False, 0)
            self.body.pack_start(Gtk.Label(label="Choose a location in Settings to begin."), False, False, 0)
            settings_button = Gtk.Button(label="Open Settings")
            settings_button.connect("clicked", lambda _button: self.app.open_settings())
            self.body.pack_start(settings_button, False, False, 0)
            self.window.show_all()
            return

        self.body.pack_start(self._section_title(str(location.get("name", "Weather"))), False, False, 0)
        current = weather.get("current", {})
        unit = config.get("temperature_unit", "celsius")
        wind_unit = config.get("wind_speed_unit", "kmh")
        is_day = bool(current.get("is_day", 1))

        current_row = Gtk.Box(spacing=12)
        current_row.pack_start(WeatherGlyph(current.get("weather_code"), is_day, 72), False, False, 0)
        summary = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        temp = Gtk.Label()
        temp.set_markup(f"<span size='xx-large' weight='bold'>{temperature_text(current.get('temperature_2m'), unit, 1)}</span>")
        temp.set_xalign(0)
        desc = Gtk.Label(label=f"{self._weather_description(current.get('weather_code'))}{' · stale' if stale else ''}")
        desc.set_xalign(0)
        summary.pack_start(temp, False, False, 0)
        summary.pack_start(desc, False, False, 0)
        summary.pack_start(Gtk.Label(label=f"Feels like {temperature_text(current.get('apparent_temperature'), unit, 1)}"), False, False, 0)
        current_row.pack_start(summary, True, True, 0)
        self.body.pack_start(current_row, False, False, 0)

        details = Gtk.Grid(column_spacing=18, row_spacing=7)
        details.attach(Gtk.Label(label="Humidity", xalign=0), 0, 0, 1, 1)
        details.attach(Gtk.Label(label=f"{_number(current.get('relative_humidity_2m'))}%", xalign=0), 1, 0, 1, 1)
        details.attach(Gtk.Label(label="Wind", xalign=0), 0, 1, 1, 1)
        details.attach(Gtk.Label(label=f"{wind_text(current.get('wind_speed_10m'), wind_unit)} {wind_direction(current.get('wind_direction_10m'))}", xalign=0), 1, 1, 1, 1)
        details.attach(Gtk.Label(label="Pressure", xalign=0), 0, 2, 1, 1)
        details.attach(Gtk.Label(label=f"{_number(current.get('pressure_msl'))} hPa", xalign=0), 1, 2, 1, 1)
        details.attach(Gtk.Label(label="Precipitation", xalign=0), 0, 3, 1, 1)
        details.attach(Gtk.Label(label=f"{_number(current.get('precipitation'), 1)} mm", xalign=0), 1, 3, 1, 1)
        daily = weather.get("daily", {})
        sunrise = (daily.get("sunrise") or [None])[0]
        sunset = (daily.get("sunset") or [None])[0]
        details.attach(Gtk.Label(label="Sunrise / sunset", xalign=0), 0, 4, 1, 1)
        details.attach(Gtk.Label(label=f"{self._time(sunrise)} / {self._time(sunset)}", xalign=0), 1, 4, 1, 1)
        self.body.pack_start(details, False, False, 0)

        self.body.pack_start(self._section_title("Next 24 hours"), False, False, 0)
        self._build_hourly(weather.get("hourly", {}), unit, wind_unit)
        forecast_days = int(config.get("forecast_days", 7))
        self.body.pack_start(self._section_title(f"{forecast_days}-day forecast"), False, False, 0)
        self._build_daily(daily, unit, forecast_days)
        updated = weather.get("fetched_at", "")
        self.body.pack_start(Gtk.Label(label=f"Updated {self._time(updated)} · Weather data by Open-Meteo"), False, False, 0)
        self.window.show_all()

    def _build_hourly(self, hourly: dict[str, Any], unit: str, wind_unit: str) -> None:
        times = hourly.get("time", [])
        temperatures = hourly.get("temperature_2m", [])
        codes = hourly.get("weather_code", [])
        rain = hourly.get("precipitation_probability", [])
        winds = hourly.get("wind_speed_10m", [])
        for index in range(min(24, len(times))):
            row = Gtk.Box(spacing=10)
            row.pack_start(Gtk.Label(label=self._time(times[index]), width_chars=6, xalign=0), False, False, 0)
            code = codes[index] if index < len(codes) else None
            is_day = bool(hourly.get("is_day", [1] * len(times))[index]) if index < len(hourly.get("is_day", [])) else True
            row.pack_start(WeatherGlyph(code, is_day, 28), False, False, 0)
            row.pack_start(Gtk.Label(label=temperature_text(temperatures[index] if index < len(temperatures) else None, unit, 0), width_chars=6, xalign=0), False, False, 0)
            row.pack_start(Gtk.Label(label=f"Rain {int(rain[index])}%" if index < len(rain) and rain[index] is not None else "Rain —", width_chars=9, xalign=0), False, False, 0)
            row.pack_start(Gtk.Label(label=wind_text(winds[index] if index < len(winds) else None, wind_unit), xalign=0), False, False, 0)
            self.body.pack_start(row, False, False, 0)

    def _build_daily(self, daily: dict[str, Any], unit: str, forecast_days: int = 7) -> None:
        dates = daily.get("time", [])
        highs = daily.get("temperature_2m_max", [])
        lows = daily.get("temperature_2m_min", [])
        codes = daily.get("weather_code", [])
        rain = daily.get("precipitation_probability_max", [])
        temperatures = [float(value) for value in list(highs) + list(lows) if isinstance(value, (int, float))]
        if unit == "fahrenheit":
            temperatures = [value * 9 / 5 + 32 for value in temperatures]
        minimum = min(temperatures, default=0)
        maximum = max(temperatures, default=1)
        for index in range(min(forecast_days, len(dates))):
            try:
                day = datetime.fromisoformat(str(dates[index])).strftime("%a %d")
            except ValueError:
                day = str(dates[index])
            row = Gtk.Box(spacing=8)
            row.pack_start(Gtk.Label(label=day, width_chars=7, xalign=0), False, False, 0)
            row.pack_start(WeatherGlyph(codes[index] if index < len(codes) else None, True, 28), False, False, 0)
            low = lows[index] if index < len(lows) else None
            high = highs[index] if index < len(highs) else None
            row.pack_start(Gtk.Label(label=temperature_text(low, unit), width_chars=5, xalign=1), False, False, 0)
            row.pack_start(TemperatureRange(to_temperature(low, unit), to_temperature(high, unit), minimum, maximum), True, True, 0)
            row.pack_start(Gtk.Label(label=temperature_text(high, unit), width_chars=5, xalign=0), False, False, 0)
            row.pack_start(Gtk.Label(label=f"{int(rain[index])}%" if index < len(rain) and rain[index] is not None else "—", width_chars=4, xalign=1), False, False, 0)
            self.body.pack_start(row, False, False, 0)

    @staticmethod
    def _section_title(text: str) -> Gtk.Label:
        label = Gtk.Label()
        label.set_markup(f"<b>{GLib.markup_escape_text(text)}</b>")
        label.set_xalign(0)
        return label

    @staticmethod
    def _time(value: Any) -> str:
        if not value:
            return "—"
        try:
            parsed = datetime.fromisoformat(str(value))
            return parsed.strftime("%H:%M")
        except ValueError:
            return str(value)

    @staticmethod
    def _weather_description(code: Any) -> str:
        from .icons import describe_weather

        return describe_weather(code)


class SettingsDialog:
    def __init__(self, app: Any):
        self.app = app
        self.dialog = Gtk.Dialog(title="Weather Tray Settings", flags=Gtk.DialogFlags.DESTROY_WITH_PARENT)
        self.dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.dialog.add_button("Save", Gtk.ResponseType.OK)
        self.dialog.set_default_size(480, 460)
        self.dialog.set_border_width(10)
        self.dialog.connect("response", self._response)
        self.location_choice: dict[str, Any] | None = None
        self.results: list[dict[str, Any]] = []

        content = self.dialog.get_content_area()
        content.set_spacing(9)
        content.set_border_width(12)
        grid = Gtk.Grid(column_spacing=9, row_spacing=8)
        content.pack_start(grid, True, True, 0)
        self.location_entry = Gtk.Entry()
        self.location_entry.set_placeholder_text("City, country or postal code")
        self.search_button = Gtk.Button(label="Search")
        self.search_button.connect("clicked", self._search)
        self.result_combo = Gtk.ComboBoxText()
        self.result_combo.connect("changed", self._select_result)
        self.latitude = Gtk.Entry()
        self.latitude.set_placeholder_text("Latitude")
        self.longitude = Gtk.Entry()
        self.longitude.set_placeholder_text("Longitude")
        self.location_note = Gtk.Label(label="Search for a place or enter coordinates. No location is inferred.")
        self.location_note.set_xalign(0)
        self.location_note.set_line_wrap(True)

        self._row(grid, 0, "Search location", self._pair(self.location_entry, self.search_button))
        self._row(grid, 1, "Search results", self.result_combo)
        self._row(grid, 2, "Latitude / longitude", self._pair(self.latitude, self.longitude))
        grid.attach(self.location_note, 0, 3, 2, 1)

        self.temperature = self._combo(("Celsius", "celsius"), ("Fahrenheit", "fahrenheit"))
        self.wind = self._combo(("km/h", "kmh"), ("mph", "mph"), ("m/s", "ms"), ("knots", "kn"))
        self.refresh = self._combo(("15 minutes", "15"), ("30 minutes", "30"), ("60 minutes", "60"))
        self.forecast_days = self._combo(("3 days", "3"), ("5 days", "5"), ("7 days", "7"))
        self._row(grid, 4, "Temperature", self.temperature)
        self._row(grid, 5, "Wind speed", self.wind)
        self._row(grid, 6, "Refresh interval", self.refresh)
        self._row(grid, 7, "Forecast length", self.forecast_days)

        self.show_temperature = Gtk.CheckButton(label="Show temperature in tray icon")
        self.show_weather_icon = Gtk.CheckButton(label="Show weather symbol in tray icon")
        self.autostart = Gtk.CheckButton(label="Start automatically at desktop login")
        content.pack_start(self.show_temperature, False, False, 0)
        content.pack_start(self.show_weather_icon, False, False, 0)
        content.pack_start(self.autostart, False, False, 0)
        self.error = Gtk.Label()
        self.error.set_xalign(0)
        self.error.set_line_wrap(True)
        content.pack_start(self.error, False, False, 0)

        self._load_config()
        self.dialog.show_all()

    @staticmethod
    def _pair(first: Gtk.Widget, second: Gtk.Widget) -> Gtk.Box:
        box = Gtk.Box(spacing=6)
        box.pack_start(first, True, True, 0)
        box.pack_start(second, False, False, 0)
        return box

    @staticmethod
    def _row(grid: Gtk.Grid, row: int, title: str, widget: Gtk.Widget) -> None:
        label = Gtk.Label(label=title, xalign=0)
        grid.attach(label, 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)

    @staticmethod
    def _combo(*items: tuple[str, str]) -> Gtk.ComboBoxText:
        combo = Gtk.ComboBoxText()
        for label, value in items:
            combo.append(value, label)
        return combo

    def _load_config(self) -> None:
        config = self.app.config
        location = config.get("location")
        if isinstance(location, dict):
            self.location_choice = dict(location)
            self.location_entry.set_text(str(location.get("name", "")))
            self.latitude.set_text(str(location.get("latitude", "")))
            self.longitude.set_text(str(location.get("longitude", "")))
        self._set_combo(self.temperature, str(config.get("temperature_unit", "celsius")))
        self._set_combo(self.wind, str(config.get("wind_speed_unit", "kmh")))
        self._set_combo(self.refresh, str(config.get("refresh_minutes", 30)))
        self._set_combo(self.forecast_days, str(config.get("forecast_days", 7)))
        self.show_temperature.set_active(bool(config.get("show_temperature", True)))
        self.show_weather_icon.set_active(bool(config.get("show_weather_icon", True)))
        self.autostart.set_active(bool(config.get("autostart", True)))

    @staticmethod
    def _set_combo(combo: Gtk.ComboBoxText, active_id: str) -> None:
        combo.set_active_id(active_id)

    def present(self) -> None:
        self.dialog.show_all()
        self.dialog.present()

    def _search(self, _button: Gtk.Button) -> None:
        query = self.location_entry.get_text().strip()
        if len(query) < 2:
            self.error.set_text("Enter at least two characters to search.")
            return
        self.search_button.set_sensitive(False)
        self.error.set_text("Searching…")

        def complete(results: list[dict[str, Any]] | None, error: str | None) -> None:
            self.search_button.set_sensitive(True)
            self.result_combo.remove_all()
            self.results = results or []
            if error:
                self.error.set_text(error)
                return
            for index, result in enumerate(self.results):
                self.result_combo.append(str(index), str(result["name"]))
            if self.results:
                self.result_combo.set_active(0)
                self.error.set_text("Select a result, or enter coordinates manually.")
            else:
                self.error.set_text("No matching locations found.")

        self.app.search_location(query, complete)

    def _select_result(self, combo: Gtk.ComboBoxText) -> None:
        active = combo.get_active_id()
        if active is None:
            return
        try:
            self.location_choice = dict(self.results[int(active)])
        except (ValueError, IndexError):
            return
        self.latitude.set_text(str(self.location_choice["latitude"]))
        self.longitude.set_text(str(self.location_choice["longitude"]))

    def _response(self, _dialog: Gtk.Dialog, response: int) -> None:
        if response != Gtk.ResponseType.OK:
            self.dialog.hide()
            return
        try:
            latitude = float(self.latitude.get_text().strip())
            longitude = float(self.longitude.get_text().strip())
        except ValueError:
            self.error.set_text("Choose a search result or enter valid latitude and longitude.")
            self.dialog.show_all()
            return
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            self.error.set_text("Latitude must be −90 to 90 and longitude −180 to 180.")
            self.dialog.show_all()
            return

        location = dict(self.location_choice or {})
        same = abs(float(location.get("latitude", latitude)) - latitude) < 0.00001 and abs(float(location.get("longitude", longitude)) - longitude) < 0.00001
        if not same:
            label = self.location_entry.get_text().strip() or f"{latitude:.4f}, {longitude:.4f}"
            location = {"name": label, "latitude": latitude, "longitude": longitude, "timezone": "auto"}
        config = {
            **self.app.config,
            "location": location,
            "temperature_unit": self.temperature.get_active_id() or "celsius",
            "wind_speed_unit": self.wind.get_active_id() or "kmh",
            "refresh_minutes": int(self.refresh.get_active_id() or "30"),
            "forecast_days": int(self.forecast_days.get_active_id() or "7"),
            "show_temperature": self.show_temperature.get_active(),
            "show_weather_icon": self.show_weather_icon.get_active(),
            "autostart": self.autostart.get_active(),
        }
        self.dialog.hide()
        self.app.save_settings(config)
