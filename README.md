# Weather Tray

Weather Tray is a small Python 3 and GTK3 application for Raspberry Pi OS. It shows the current temperature inside a generated tray icon, opens a menu and native forecast window, and uses Open-Meteo for current, hourly, daily, and location-search data ([forecast API](https://open-meteo.com/en/docs), [geocoding API](https://open-meteo.com/en/docs/geocoding-api)). It does not infer a location: choose a place in Settings or enter coordinates on first launch.

The tray uses the StatusNotifierItem and DBusMenu D-Bus protocols directly through GLib/Gio. This works with the `wf-panel-pi` tray host and avoids the deprecated `libayatana-appindicator` GTK API. GTK and Cairo draw the icon locally; weather requests use only Python's standard library.

## Screenshots

![Weather Tray icon with the expanded seven-day forecast menu](screenshots/tray-menu.png)

| Current conditions and hourly forecast | Seven-day forecast |
| --- | --- |
| ![Current conditions and upcoming hourly forecast](screenshots/forecast-current.png) | ![Daily highs, lows, and rain chances for seven days](screenshots/forecast-week.png) |

![Weather Tray settings](screenshots/settings.png)

## Install and run

Clone the repository and run the installer:

```sh
git clone https://github.com/arnodenhond/weather-tray.git
cd weather-tray
./install.sh
~/.local/bin/weather-tray
```

The installer checks for the already installed distro GTK3, PyGObject, and Cairo bindings, then installs a launcher and an XDG autostart entry for the current user. No root access, pip, or system service is used. On first launch, the Settings dialog asks you to search for a location or enter latitude and longitude. Weather downloads start after you save a location.

Click the tray icon to open the forecast. Right-click to open the tray menu, where you can refresh the weather, open Settings, or quit. Closing the forecast window hides it while the background tray application remains active. It retries registering with the tray host if the panel starts later.

## Settings and files

- Settings: `${XDG_CONFIG_HOME:-~/.config}/weather-tray/config.json`
- Cached response: `${XDG_CACHE_HOME:-~/.cache}/weather-tray/weather.json`
- Runtime lock and log: `${XDG_STATE_HOME:-~/.local/state}/weather-tray/`
- Installed Python application: `${XDG_DATA_HOME:-~/.local/share}/weather-tray/app/`
- Launcher: `~/.local/bin/weather-tray`
- Applications menu entry: `${XDG_DATA_HOME:-~/.local/share}/applications/weather-tray.desktop`
- Autostart entry: `${XDG_CONFIG_HOME:-~/.config}/autostart/weather-tray.desktop`

Default choices are Celsius, km/h, a 30-minute refresh interval, seven forecast days, temperature and weather symbol in the tray, and startup at login. Search results come from Open-Meteo's public geocoding endpoint. Manual coordinates use the location's timezone as reported by Open-Meteo's forecast endpoint.

Configuration and cache writes use atomic replacement. The last successful response is shown immediately on startup when it matches the configured coordinates. A failed update retains that response and marks it stale; retry delay backs off from one minute to the selected update interval. The app uses one worker at a time and the GTK main thread remains available while networking runs.

## Dependencies

Runtime packages, normally present on Raspberry Pi OS Trixie:

```sh
sudo apt install python3-gi gir1.2-gtk-3.0 python3-cairo
```

The install and uninstall scripts leave system packages alone.

## Maintenance

```sh
~/.local/bin/weather-tray --quit
./install.sh
./uninstall.sh
./uninstall.sh --purge
```

The installer can be repeated to update application files. Normal uninstall stops the app and removes only marked Weather Tray launch entries and installed application files while preserving settings and cached weather. `--purge` also removes Weather Tray's configuration, cache, and runtime state.

## Troubleshooting

- If the tray icon does not appear, inspect `~/.local/state/weather-tray/weather-tray.log` and check that the panel tray widget is enabled and its session D-Bus is available.
- Location search and forecasts require network access to `geocoding-api.open-meteo.com` and `api.open-meteo.com`. Cached conditions remain visible after a failed update.
- Run `~/.local/bin/weather-tray --quit` to stop the app from a terminal. A second launch exits if Weather Tray is already running.

## Checks

Run the local mocked checks from the source tree with the system Python:

```sh
PYTHONPATH=src /usr/bin/python3 -m unittest discover -s tests -v
```

The checks mock HTTP responses; they do not need to interrupt or alter network connectivity.
