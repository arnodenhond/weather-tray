"""Command line entry point for Weather Tray."""

from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from . import __version__, paths
from .app import WeatherTrayApp, request_quit


def _configure_logging() -> None:
    paths.ensure_dirs()
    handler = RotatingFileHandler(
        paths.APP_STATE_DIR / "weather-tray.log",
        maxBytes=256 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=(handler, logging.StreamHandler(sys.stderr)),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lightweight Open-Meteo weather in the system tray")
    parser.add_argument("--version", action="version", version=f"Weather Tray {__version__}")
    parser.add_argument("--quit", action="store_true", help="ask the running tray application to exit")
    options = parser.parse_args(argv)
    if options.quit:
        return 0 if request_quit() else 1

    _configure_logging()
    try:
        initialized, _remaining = Gtk.init_check(None)
        if not initialized:
            logging.error("No GTK display is available in this graphical session.")
            return 1
        app = WeatherTrayApp()
    except RuntimeError as exc:
        if "already running" in str(exc).lower():
            return 0
        logging.exception("Weather Tray could not start")
        return 1
    except Exception:
        logging.exception("Weather Tray could not start")
        return 1

    try:
        Gtk.main()
    except KeyboardInterrupt:
        app.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
