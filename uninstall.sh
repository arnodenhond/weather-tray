#!/bin/sh
set -eu

PURGE=false
if [ "${1:-}" = "--purge" ]; then
    PURGE=true
elif [ "$#" -gt 0 ]; then
    echo "Usage: $0 [--purge]" >&2
    exit 2
fi

DATA_HOME=${XDG_DATA_HOME:-"$HOME/.local/share"}
CONFIG_HOME=${XDG_CONFIG_HOME:-"$HOME/.config"}
CACHE_HOME=${XDG_CACHE_HOME:-"$HOME/.cache"}
STATE_HOME=${XDG_STATE_HOME:-"$HOME/.local/state"}
INSTALL_DIR="$DATA_HOME/weather-tray/app"
BIN_FILE="$HOME/.local/bin/weather-tray"
LAUNCHER_DESKTOP="$DATA_HOME/applications/weather-tray.desktop"
AUTOSTART_DESKTOP="$CONFIG_HOME/autostart/weather-tray.desktop"
MARKER='X-Weather-Tray-Managed=true'

if [ -x "$BIN_FILE" ]; then
    "$BIN_FILE" --quit >/dev/null 2>&1 || true
fi

if [ -f "$BIN_FILE" ] && grep -qF 'WEATHER_TRAY_MANAGED=true' "$BIN_FILE"; then
    rm -f "$BIN_FILE"
fi
for desktop_file in "$LAUNCHER_DESKTOP" "$AUTOSTART_DESKTOP"; do
    if [ -f "$desktop_file" ] && grep -qF "$MARKER" "$desktop_file"; then
        rm -f "$desktop_file"
    fi
done
if [ -f "$INSTALL_DIR/.weather-tray-managed" ]; then
    rm -rf "$INSTALL_DIR/weather_tray" "$INSTALL_DIR/.weather-tray-managed"
    rmdir "$INSTALL_DIR" 2>/dev/null || true
fi

if [ "$PURGE" = true ]; then
    rm -rf "$CONFIG_HOME/weather-tray" "$CACHE_HOME/weather-tray" "$STATE_HOME/weather-tray"
    echo "Weather Tray removed, including its settings and cache."
else
    echo "Weather Tray removed. Settings and cached weather were preserved. Use --purge to remove them."
fi
