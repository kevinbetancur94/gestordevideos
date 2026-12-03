"""Duraciones ISO 8601 y plantillas `$Number$` de DASH."""

import re
import xml.etree.ElementTree as ET

DURATION = re.compile(
    r"^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)D)?"
    r"(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$"
)
TEMPLATE = re.compile(r"\$(RepresentationID|Number|Bandwidth|Time)(?:%0(\d+)d)?\$|\$\$")
YEAR_S, MONTH_S, DAY_S = 365 * 86400, 30 * 86400, 86400


class MpdError(ValueError):
    """MPD que no se puede planificar (ilegible, incompleto o no soportado)."""


def parse_duration(text: str | None) -> float | None:
    """`PT1H2M3.5S` a segundos; `None` si falta o no es una duración."""
    if not text:
        return None
    found = DURATION.match(text.strip())
    if found is None:
        return None
    years, months, days, hours, minutes, seconds = found.groups()
    return (
        int(years or 0) * YEAR_S
        + int(months or 0) * MONTH_S
        + int(days or 0) * DAY_S
        + int(hours or 0) * 3600
        + int(minutes or 0) * 60
        + float(seconds or 0)
    )


def expand(template: str, **values: int | str) -> str:
    """Sustituye `$Number$`, `$Time$`, `$Bandwidth$` y `$RepresentationID$`.

    Admite el ancho de relleno (`$Number%05d$`) y `$$` como un signo de dólar.
    Un identificador sin valor es un error: la plantilla no cuadra con el MPD.
    """

    def replace(match: re.Match[str]) -> str:
        name, width = match.group(1), match.group(2)
        if name is None:
            return "$"
        if name not in values:
            raise MpdError(f"la plantilla usa ${name}$ y no hay valor")
        value = values[name]
        if width and isinstance(value, int):
            return str(value).zfill(int(width))
        return str(value)

    return TEMPLATE.sub(replace, template)


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def child(parent: ET.Element, name: str) -> ET.Element | None:
    return next((c for c in parent if local(c.tag) == name), None)


def children(parent: ET.Element, name: str) -> list[ET.Element]:
    """Los hijos con ese nombre local."""
    return [c for c in parent if local(c.tag) == name]
