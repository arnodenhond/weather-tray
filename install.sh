#!/bin/sh
set -eu

SOURCE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA_HOME=${XDG_DATA_HOME:-"$HOME/.local/share"}
CONFIG_HOME=${XDG_CONFIG_HOME:-"$HOME/.config"}
BIN_DIR="$HOME/.local/bin"
INSTALL_DIR="$DATA_HOME/weather-tray/app"
APP_DIR="$INSTALL_DIR/weather_tray"
DESKTOP_DIR="$DATA_HOME/applications"
LAUNCHER_DESKTOP="$DESKTOP_DIR/weather-tray.desktop"
AUTOSTART_DIR="$CONFIG_HOME/autostart"
AUTOSTART_DESKTOP="$AUTOSTART_DIR/weather-tray.desktop"
MARKER='X-Weather-Tray-Managed=true'

if ! /usr/bin/python3 -c 'import gi, cairo; gi.require_version("Gtk", "3.0"); exec("from gi.repository import Gtk, Gio")' >/dev/null 2>&1; then
    cat >&2 <<'EOF'
Weather Tray needs the distro GTK3, PyGObject, and Cairo bindings.
On Raspberry Pi OS/Debian, install them with:
  sudo apt install python3-gi gir1.2-gtk-3.0 python3-cairo
EOF
    exit 1
fi

mkdir -p "$BIN_DIR" "$DESKTOP_DIR" "$AUTOSTART_DIR" "$INSTALL_DIR"

if [ -e "$INSTALL_DIR" ] && [ ! -f "$INSTALL_DIR/.weather-tray-managed" ]; then
    if [ -n "$(find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 -print -quit)" ]; then
        echo "Refusing to replace unmarked application data at $INSTALL_DIR" >&2
        exit 1
    fi
fi
for desktop_file in "$LAUNCHER_DESKTOP" "$AUTOSTART_DESKTOP"; do
    if [ -e "$desktop_file" ] && ! grep -qF "$MARKER" "$desktop_file"; then
        echo "Refusing to replace unmarked desktop entry: $desktop_file" >&2
        exit 1
    fi
done

rm -rf "$APP_DIR"
mkdir -p "$APP_DIR"
cp "$SOURCE_DIR"/src/weather_tray/*.py "$APP_DIR/"
printf '%s\n' 'Weather Tray application files; managed by Weather Tray install.sh' > "$INSTALL_DIR/.weather-tray-managed"

cat > "$BIN_DIR/weather-tray" <<EOF
#!/bin/sh
# WEATHER_TRAY_MANAGED=true
APP_INSTALL_DIR='$INSTALL_DIR'
PYTHONPATH="\$APP_INSTALL_DIR\${PYTHONPATH:+:\$PYTHONPATH}" exec /usr/bin/python3 -m weather_tray.main "\$@"
EOF
chmod 755 "$BIN_DIR/weather-tray"

cat > "$LAUNCHER_DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Weather Tray
Comment=Current weather and forecasts in the system tray
Exec="$BIN_DIR/weather-tray"
TryExec=$BIN_DIR/weather-tray
Icon=weather-showers
Terminal=false
StartupNotify=false
Categories=Utility;Weather;
$MARKER
EOF

cat > "$AUTOSTART_DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Weather Tray
Comment=Current weather and forecasts in the system tray
Exec="$BIN_DIR/weather-tray"
TryExec=$BIN_DIR/weather-tray
Terminal=false
StartupNotify=false
X-GNOME-Autostart-enabled=true
$MARKER
EOF

chmod 644 "$LAUNCHER_DESKTOP" "$AUTOSTART_DESKTOP"
echo "Installed Weather Tray. Launch it from the applications menu or run: $BIN_DIR/weather-tray"
