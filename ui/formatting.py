"""Números legibles: tamaños, velocidades y tiempos."""

import strings


def _scaled(value: float, units: tuple[str, ...]) -> tuple[float, str]:
    index = 0
    while value >= 1000 and index < len(units) - 1:
        value, index = value / 1000, index + 1
    return value, units[index]


def size(count: float) -> str:
    value, unit = _scaled(count, ("B", "KB", "MB", "GB", "TB"))
    return strings.UI_SIZE.format(value=value, unit=unit)


def speed(bps: float) -> str:
    value, unit = _scaled(bps, ("B", "KB", "MB", "GB"))
    text = strings.UI_SPEED if unit != "B" else strings.UI_SPEED_BYTES
    return text.format(value=value, unit=unit)


def clock(seconds: float) -> str:
    """`m:ss` o `h:mm:ss`."""
    hours, rest = divmod(max(0, int(seconds)), 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02}:{secs:02}"
    return f"{minutes}:{secs:02}"
