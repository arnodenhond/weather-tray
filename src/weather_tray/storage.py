"""Small atomic JSON stores for user settings and weather cache."""

import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

from . import paths


DEFAULT_CONFIG: dict[str, Any] = {
    "location": None,
    "temperature_unit": "celsius",
    "wind_speed_unit": "kmh",
    "refresh_minutes": 30,
    "forecast_days": 7,
    "show_temperature": True,
    "show_weather_icon": True,
    "autostart": True,
}


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def load_config() -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    try:
        with paths.CONFIG_FILE.open(encoding="utf-8") as stream:
            saved = json.load(stream)
        if isinstance(saved, dict):
            config.update(saved)
    except (OSError, ValueError, TypeError):
        pass
    if config.get("refresh_minutes") not in (15, 30, 60):
        config["refresh_minutes"] = 30
    if config.get("forecast_days") not in (3, 5, 7):
        config["forecast_days"] = 7
    if config.get("temperature_unit") not in ("celsius", "fahrenheit"):
        config["temperature_unit"] = "celsius"
    if config.get("wind_speed_unit") not in ("kmh", "mph", "ms", "kn"):
        config["wind_speed_unit"] = "kmh"
    location = config.get("location")
    if location is not None:
        try:
            latitude = float(location["latitude"])
            longitude = float(location["longitude"])
            if not (math.isfinite(latitude) and math.isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180):
                raise ValueError
            config["location"] = {
                "name": str(location.get("name") or f"{latitude:.4f}, {longitude:.4f}"),
                "latitude": latitude,
                "longitude": longitude,
                "timezone": str(location.get("timezone") or "auto"),
            }
        except (KeyError, TypeError, ValueError):
            config["location"] = None
    return config


def save_config(config: dict[str, Any]) -> None:
    _atomic_json(paths.CONFIG_FILE, config)


def load_cache() -> dict[str, Any] | None:
    try:
        with paths.CACHE_FILE.open(encoding="utf-8") as stream:
            value = json.load(stream)
        if isinstance(value, dict) and isinstance(value.get("weather"), dict):
            return value
    except (OSError, ValueError, TypeError):
        pass
    return None


def save_cache(weather: dict[str, Any], location: dict[str, Any]) -> None:
    _atomic_json(
        paths.CACHE_FILE,
        {"fetched_at": weather.get("fetched_at"), "location": location, "weather": weather},
    )
