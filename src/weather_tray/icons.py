"""Small Cairo weather glyphs and temperature-bearing StatusNotifier pixmaps."""

from __future__ import annotations

import math

import cairo


def weather_kind(code: int | float | None, is_day: bool = True) -> str:
    try:
        code = int(code) if code is not None else -1
    except (TypeError, ValueError):
        code = -1
    if code == 0:
        return "clear" if is_day else "night"
    if code == 1:
        return "mostly-clear" if is_day else "mostly-clear-night"
    if code == 2:
        return "partly-cloudy" if is_day else "partly-cloudy-night"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "thunder"
    return "unknown"


def describe_weather(code: int | float | None) -> str:
    try:
        code = int(code) if code is not None else -1
    except (TypeError, ValueError):
        code = -1
    descriptions = {
        0: "Clear sky",
        1: "Mainly clear",
        2: "Partly cloudy",
        3: "Overcast",
        45: "Fog",
        48: "Depositing rime fog",
        51: "Light drizzle",
        53: "Drizzle",
        55: "Dense drizzle",
        56: "Light freezing drizzle",
        57: "Dense freezing drizzle",
        61: "Light rain",
        63: "Rain",
        65: "Heavy rain",
        66: "Light freezing rain",
        67: "Heavy freezing rain",
        71: "Light snow",
        73: "Snow",
        75: "Heavy snow",
        77: "Snow grains",
        80: "Light rain showers",
        81: "Rain showers",
        82: "Heavy rain showers",
        85: "Light snow showers",
        86: "Heavy snow showers",
        95: "Thunderstorm",
        96: "Thunderstorm with light hail",
        99: "Thunderstorm with heavy hail",
    }
    return descriptions.get(code, "Weather unavailable")


def _rounded_rectangle(ctx: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    ctx.close_path()


def _cloud(ctx: cairo.Context, cx: float, cy: float, scale: float, color: tuple[float, float, float]) -> None:
    ctx.set_source_rgb(*color)
    ctx.arc(cx - scale * 0.34, cy + scale * 0.05, scale * 0.27, math.pi, 2 * math.pi)
    ctx.arc(cx, cy - scale * 0.12, scale * 0.34, math.pi, 2 * math.pi)
    ctx.arc(cx + scale * 0.34, cy + scale * 0.08, scale * 0.25, math.pi, 2 * math.pi)
    ctx.line_to(cx + scale * 0.58, cy + scale * 0.28)
    ctx.line_to(cx - scale * 0.59, cy + scale * 0.28)
    ctx.close_path()
    ctx.fill()


def draw_weather(ctx: cairo.Context, kind: str, size: float) -> None:
    """Draw a compact, theme-independent weather glyph in the upper half."""
    if kind == "blank":
        return
    cx, cy = size * 0.5, size * 0.30
    scale = size * 0.31
    yellow = (1.0, 0.78, 0.22)
    white = (0.90, 0.95, 1.0)
    blue = (0.38, 0.76, 1.0)

    if kind in ("clear", "mostly-clear", "partly-cloudy"):
        ctx.set_source_rgb(*yellow)
        ctx.set_line_width(size * 0.035)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        for angle in range(0, 360, 45):
            radians = math.radians(angle)
            x1, y1 = cx + math.cos(radians) * scale * 0.62, cy + math.sin(radians) * scale * 0.62
            x2, y2 = cx + math.cos(radians) * scale * 0.86, cy + math.sin(radians) * scale * 0.86
            ctx.move_to(x1, y1)
            ctx.line_to(x2, y2)
            ctx.stroke()
        ctx.arc(cx, cy, scale * 0.48, 0, 2 * math.pi)
        ctx.fill()
        if kind == "partly-cloudy":
            _cloud(ctx, cx + scale * 0.46, cy + scale * 0.45, scale * 0.68, white)
        return

    if kind in ("night", "mostly-clear-night", "partly-cloudy-night"):
        ctx.set_source_rgb(*yellow)
        ctx.arc(cx, cy, scale * 0.75, -math.pi * 0.42, math.pi * 1.58)
        ctx.arc(cx + scale * 0.37, cy - scale * 0.15, scale * 0.67, math.pi * 1.58, -math.pi * 0.42)
        ctx.close_path()
        ctx.fill()
        if kind == "partly-cloudy-night":
            _cloud(ctx, cx + scale * 0.39, cy + scale * 0.47, scale * 0.7, white)
        return

    if kind == "cloudy":
        _cloud(ctx, cx, cy, scale, white)
        return
    if kind == "fog":
        ctx.set_source_rgb(*white)
        ctx.set_line_width(size * 0.045)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        for row, inset in enumerate((0.22, 0.39, 0.56)):
            y = cy + size * inset
            ctx.move_to(size * 0.21, y)
            ctx.line_to(size * (0.79 if row != 1 else 0.7), y)
            ctx.stroke()
        return

    if kind in ("rain", "snow", "thunder"):
        _cloud(ctx, cx, cy - scale * 0.08, scale * 0.91, white)
        if kind == "rain":
            ctx.set_source_rgb(*blue)
            ctx.set_line_width(size * 0.04)
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            for offset in (-0.22, 0, 0.22):
                x = cx + size * offset
                ctx.move_to(x + size * 0.04, cy + size * 0.27)
                ctx.line_to(x - size * 0.03, cy + size * 0.39)
                ctx.stroke()
        elif kind == "snow":
            ctx.set_source_rgb(*white)
            for offset in (-0.2, 0, 0.2):
                x = cx + size * offset
                y = cy + size * 0.32
                ctx.arc(x, y, size * 0.035, 0, 2 * math.pi)
                ctx.fill()
        else:
            ctx.set_source_rgb(*yellow)
            ctx.move_to(cx + size * 0.02, cy + size * 0.24)
            ctx.line_to(cx - size * 0.12, cy + size * 0.44)
            ctx.line_to(cx - size * 0.01, cy + size * 0.44)
            ctx.line_to(cx - size * 0.07, cy + size * 0.59)
            ctx.line_to(cx + size * 0.13, cy + size * 0.36)
            ctx.line_to(cx + size * 0.02, cy + size * 0.36)
            ctx.close_path()
            ctx.fill()
        return

    ctx.set_source_rgb(*white)
    ctx.arc(cx, cy, size * 0.12, 0, 2 * math.pi)
    ctx.fill()


def _draw(ctx: cairo.Context, size: int, kind: str, temperature: str, stale: bool) -> None:
    ctx.set_antialias(cairo.ANTIALIAS_BEST)
    _rounded_rectangle(ctx, 1, 1, size - 2, size - 2, size * 0.20)
    ctx.set_source_rgba(0.055, 0.12, 0.21, 0.96)
    ctx.fill_preserve()
    ctx.set_source_rgba(0.42, 0.70, 0.90, 0.75)
    ctx.set_line_width(max(1, size * 0.025))
    ctx.stroke()

    draw_weather(ctx, kind, size)

    ctx.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    if temperature:
        font_size = size * (0.37 if len(temperature) > 3 else 0.43)
        ctx.set_font_size(font_size)
        extents = ctx.text_extents(temperature)
        text_width = extents[2]
        x = (size - text_width) / 2 - extents[0]
        y = size * 0.91
        ctx.set_source_rgba(0.04, 0.08, 0.14, 0.88)
        _rounded_rectangle(ctx, size * 0.08, size * 0.62, size * 0.84, size * 0.31, size * 0.09)
        ctx.fill()
        ctx.set_source_rgb(1, 1, 1)
        ctx.move_to(x, y)
        ctx.show_text(temperature)

    if stale:
        ctx.set_source_rgb(1.0, 0.58, 0.18)
        ctx.arc(size * 0.86, size * 0.14, size * 0.07, 0, 2 * math.pi)
        ctx.fill()


def cairo_surface(size: int, kind: str, temperature: str, stale: bool = False) -> cairo.ImageSurface:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surface)
    _draw(ctx, size, kind, temperature, stale)
    surface.flush()
    return surface


def notifier_pixmaps(kind: str, temperature: str, stale: bool = False) -> list[tuple[int, int, bytes]]:
    """Return StatusNotifierItem pixmaps in the spec's network-order ARGB32."""
    pixmaps = []
    for size in (32, 48):
        surface = cairo_surface(size, kind, temperature, stale)
        raw = bytes(surface.get_data())
        argb = bytearray(len(raw))
        # Cairo ARGB32 is BGRA in memory on this little-endian Raspberry Pi.
        for index in range(0, len(raw), 4):
            blue, green, red, alpha = raw[index : index + 4]
            argb[index : index + 4] = bytes((alpha, red, green, blue))
        pixmaps.append((size, size, bytes(argb)))
    return pixmaps
