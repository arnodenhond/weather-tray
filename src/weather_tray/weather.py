"""Open-Meteo geocoding and forecast client using the Python standard library."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any


WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
USER_AGENT = "WeatherTray/1.0 (Raspberry Pi desktop weather app)"

CURRENT_FIELDS = ",".join(
    (
        "temperature_2m",
        "apparent_temperature",
        "relative_humidity_2m",
        "is_day",
        "precipitation",
        "weather_code",
        "pressure_msl",
        "wind_speed_10m",
        "wind_direction_10m",
    )
)
HOURLY_FIELDS = ",".join(
    ("temperature_2m", "weather_code", "precipitation_probability", "wind_speed_10m", "is_day")
)
DAILY_FIELDS = ",".join(
    (
        "weather_code",
        "temperature_2m_max",
        "temperature_2m_min",
        "precipitation_probability_max",
        "sunrise",
        "sunset",
    )
)


class WeatherError(Exception):
    """A recoverable network or API error."""


def _get_json(url: str, params: dict[str, Any], timeout: float = 10.0) -> dict[str, Any]:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{url}?{query}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read(2_000_000)
        result = json.loads(payload.decode("utf-8"))
    except (OSError, TimeoutError, UnicodeError, json.JSONDecodeError) as exc:
        raise WeatherError(str(exc)) from exc
    if not isinstance(result, dict):
        raise WeatherError("The weather service returned an unexpected response.")
    if result.get("error"):
        raise WeatherError(str(result.get("reason", "The weather service returned an error.")))
    return result


def search_locations(query: str, language: str = "en") -> list[dict[str, Any]]:
    query = query.strip()
    if len(query) < 2:
        return []
    data = _get_json(
        GEOCODING_URL,
        {"name": query, "count": 12, "language": language.lower(), "format": "json"},
    )
    results = data.get("results", [])
    if not isinstance(results, list):
        return []
    locations = []
    for result in results:
        try:
            name = str(result["name"])
            country = str(result.get("country", ""))
            admin1 = str(result.get("admin1", ""))
            label_parts = [name]
            if admin1 and admin1 != name:
                label_parts.append(admin1)
            if country:
                label_parts.append(country)
            locations.append(
                {
                    "name": ", ".join(label_parts),
                    "latitude": float(result["latitude"]),
                    "longitude": float(result["longitude"]),
                    "timezone": str(result.get("timezone") or "auto"),
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    return locations


def fetch_weather(location: dict[str, Any], forecast_days: int = 7) -> dict[str, Any]:
    latitude = float(location["latitude"])
    longitude = float(location["longitude"])
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise WeatherError("Latitude or longitude is outside its valid range.")
    days = max(1, min(7, int(forecast_days)))
    data = _get_json(
        WEATHER_URL,
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": CURRENT_FIELDS,
            "hourly": HOURLY_FIELDS,
            "daily": DAILY_FIELDS,
            "forecast_hours": 24,
            "forecast_days": days,
            "timezone": str(location.get("timezone") or "auto"),
        },
    )
    current = data.get("current")
    hourly = data.get("hourly")
    daily = data.get("daily")
    if not isinstance(current, dict) or not isinstance(hourly, dict) or not isinstance(daily, dict):
        raise WeatherError("The weather response is missing forecast data.")
    for field in ("temperature_2m", "weather_code"):
        if field not in current:
            raise WeatherError(f"The weather response is missing {field}.")
    return {
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "timezone": str(data.get("timezone") or location.get("timezone") or "auto"),
        "current": current,
        "hourly": hourly,
        "daily": daily,
        "units": {
            "current": data.get("current_units", {}),
            "hourly": data.get("hourly_units", {}),
            "daily": data.get("daily_units", {}),
        },
    }
