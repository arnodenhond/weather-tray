"""XDG paths used by Weather Tray."""

import os
from pathlib import Path


def _xdg(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default)).expanduser()


CONFIG_HOME = _xdg("XDG_CONFIG_HOME", "~/.config")
DATA_HOME = _xdg("XDG_DATA_HOME", "~/.local/share")
CACHE_HOME = _xdg("XDG_CACHE_HOME", "~/.cache")
STATE_HOME = _xdg("XDG_STATE_HOME", "~/.local/state")

APP_CONFIG_DIR = CONFIG_HOME / "weather-tray"
APP_DATA_DIR = DATA_HOME / "weather-tray"
APP_CACHE_DIR = CACHE_HOME / "weather-tray"
APP_STATE_DIR = STATE_HOME / "weather-tray"

CONFIG_FILE = APP_CONFIG_DIR / "config.json"
CACHE_FILE = APP_CACHE_DIR / "weather.json"
LOCK_FILE = APP_STATE_DIR / "run.lock"


def ensure_dirs() -> None:
    for path in (APP_CONFIG_DIR, APP_DATA_DIR, APP_CACHE_DIR, APP_STATE_DIR):
        path.mkdir(parents=True, exist_ok=True)
