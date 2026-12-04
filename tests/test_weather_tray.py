"""Offline unit checks for weather parsing, rendering, and persistence."""

from __future__ import annotations

import json
import fcntl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

from weather_tray import storage
from weather_tray.icons import describe_weather, notifier_pixmaps, weather_kind
from weather_tray.sni import INTROSPECTION, StatusNotifierItem
from weather_tray.ui import temperature_text, wind_direction, wind_text
from weather_tray.weather import WeatherError, fetch_weather, search_locations


class Response:
    def __init__(self, payload: dict):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit: int):
        return self.payload


class WeatherTests(unittest.TestCase):
    @patch("weather_tray.weather.urllib.request.urlopen")
    def test_forecast_requests_all_fields_and_parses_payload(self, urlopen):
        urlopen.return_value = Response(
            {
                "timezone": "America/La_Paz",
                "current": {"temperature_2m": 22, "weather_code": 1},
                "hourly": {"time": ["2026-12-04T10:00"], "is_day": [1]},
                "daily": {"time": ["2026-12-04"]},
            }
        )
        result = fetch_weather(
            {"name": "Test", "latitude": -16.5, "longitude": -68.1, "timezone": "auto"}, 5
        )
        self.assertEqual(result["timezone"], "America/La_Paz")
        self.assertEqual(result["current"]["temperature_2m"], 22)
        request = urlopen.call_args.args[0]
        self.assertIn("forecast_hours=24", request.full_url)
        self.assertIn("forecast_days=5", request.full_url)
        self.assertIn("relative_humidity_2m", request.full_url)
        self.assertIn("precipitation_probability_max", request.full_url)

    @patch("weather_tray.weather.urllib.request.urlopen")
    def test_location_search_maps_name_coordinates_and_timezone(self, urlopen):
        urlopen.return_value = Response(
            {"results": [{"name": "La Paz", "country": "Bolivia", "latitude": -16.5, "longitude": -68.1, "timezone": "America/La_Paz"}]}
        )
        self.assertEqual(
            search_locations("La Paz"),
            [{"name": "La Paz, Bolivia", "latitude": -16.5, "longitude": -68.1, "timezone": "America/La_Paz"}],
        )

    @patch("weather_tray.weather.urllib.request.urlopen")
    def test_malformed_payload_is_a_recoverable_error(self, urlopen):
        urlopen.return_value = Response({"current": {}, "daily": {}})
        with self.assertRaises(WeatherError):
            fetch_weather({"latitude": 0, "longitude": 0}, 7)

    @patch("weather_tray.weather.urllib.request.urlopen", side_effect=TimeoutError("offline"))
    def test_network_timeout_is_a_recoverable_error(self, _urlopen):
        with self.assertRaises(WeatherError):
            fetch_weather({"latitude": 0, "longitude": 0}, 7)

    def test_wmo_codes_units_and_rendered_icons(self):
        self.assertEqual(weather_kind(0, False), "night")
        self.assertEqual(describe_weather(95), "Thunderstorm")
        self.assertEqual(temperature_text(0, "fahrenheit"), "32°F")
        self.assertEqual(wind_text(3.6, "ms"), "1 m/s")
        self.assertEqual(wind_direction(90), "E")
        pixmaps = notifier_pixmaps("rain", "28°C", stale=True)
        self.assertEqual([(width, height) for width, height, _data in pixmaps], [(32, 32), (48, 48)])
        self.assertEqual(len(pixmaps[0][2]), 32 * 32 * 4)


class StorageTests(unittest.TestCase):
    def test_config_and_cache_round_trip_in_xdg_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            with patch.object(storage.paths, "CONFIG_FILE", temp_path / "config" / "config.json"), patch.object(
                storage.paths, "CACHE_FILE", temp_path / "cache" / "weather.json"
            ):
                config = {**storage.DEFAULT_CONFIG, "location": {"name": "Test", "latitude": 1.0, "longitude": 2.0, "timezone": "auto"}}
                storage.save_config(config)
                self.assertEqual(storage.load_config(), config)
                weather = {"fetched_at": "2026-12-04T12:00:00-04:00", "current": {"temperature_2m": 25}}
                storage.save_cache(weather, config["location"])
                self.assertEqual(storage.load_cache()["weather"], weather)

    def test_single_instance_lock_excludes_a_second_process(self):
        with tempfile.TemporaryDirectory() as temp:
            lock_path = Path(temp) / "run.lock"
            with lock_path.open("a+") as first, lock_path.open("a+") as second:
                fcntl.flock(first.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(second.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


class CacheLocationTests(unittest.TestCase):
    def test_cache_is_accepted_only_for_matching_coordinates(self):
        from weather_tray.app import WeatherTrayApp

        self.assertTrue(WeatherTrayApp._same_location({"latitude": 1, "longitude": 2}, {"latitude": 1, "longitude": 2}))
        self.assertFalse(WeatherTrayApp._same_location({"latitude": 1, "longitude": 2}, {"latitude": 3, "longitude": 4}))


class TrayProtocolTests(unittest.TestCase):
    def test_status_notifier_xml_menu_layout_and_pixmap_signatures(self):
        Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
        item = StatusNotifierItem.__new__(StatusNotifierItem)
        item.revision = 4
        item.status = "Active"
        item._build_menu([{"id": 1, "label": "Forecast", "children": [{"id": 2, "label": "Today"}]}])
        root = {"id": 0, "label": "", "children": item.menu_tree}
        layout = item._layout_node(root, -1, [])
        reply = GLib.Variant.new_tuple(GLib.Variant("u", item.revision), layout)
        pixmaps = notifier_pixmaps("clear", "28°")
        icon = GLib.Variant("a(iiay)", pixmaps)
        self.assertEqual(reply.get_type_string(), "(u(ia{sv}av))")
        submenu = layout.get_child_value(2).get_child_value(0).get_variant()
        self.assertEqual(submenu.get_type_string(), "(ia{sv}av)")
        self.assertEqual(submenu.get_child_value(0).get_int32(), 1)
        entry = submenu.get_child_value(2).get_child_value(0).get_variant()
        self.assertEqual(entry.get_type_string(), "(ia{sv}av)")
        self.assertEqual(entry.get_child_value(0).get_int32(), 2)
        self.assertEqual(icon.get_type_string(), "a(iiay)")
        self.assertFalse(item._item_property(None, None, None, None, "ItemIsMenu").unpack())

    def test_registered_dbus_callbacks_use_gi_callback_signatures(self):
        class Invocation:
            def return_value(self, result):
                self.result = result

        item = StatusNotifierItem.__new__(StatusNotifierItem)
        item.activate_callback = lambda: False
        invocation = Invocation()
        with patch("weather_tray.sni.GLib.idle_add") as idle_add:
            item._item_method(None, None, "/StatusNotifierItem", "org.kde.StatusNotifierItem", "Activate", GLib.Variant("(ii)", (0, 0)), invocation)
        idle_add.assert_called_once_with(item.activate_callback)
        self.assertEqual(invocation.result.get_type_string(), "()")

        item.revision = 1
        item.menu_action = lambda _action: None
        item._build_menu([{"id": 1, "label": "Forecast", "action": "forecast"}])
        invocation = Invocation()
        item._menu_method(None, None, "/Menu", "com.canonical.dbusmenu", "GetLayout", GLib.Variant("(iias)", (0, -1, [])), invocation)
        self.assertEqual(invocation.result.get_type_string(), "(u(ia{sv}av))")


if __name__ == "__main__":
    unittest.main()
