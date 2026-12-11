"""Textos del inicio «Para ti» que dependen de la hora o de los datos (sin widgets)."""

import strings
from core.api_schema import Source, SourceCheck, WeeklySummary
from core.suggest.sources import valid


def greeting(hour: int, spicy: bool = False) -> str:
    if hour < 6:
        return strings.UI_SPICY_GREET_NIGHT if spicy else strings.UI_HOME_GREET_NIGHT
    if hour < 12:
        return (
            strings.UI_SPICY_GREET_MORNING if spicy else strings.UI_HOME_GREET_MORNING
        )
    if hour < 19:
        return (
            strings.UI_SPICY_GREET_AFTERNOON
            if spicy
            else strings.UI_HOME_GREET_AFTERNOON
        )
    return strings.UI_SPICY_GREET_EVENING if spicy else strings.UI_HOME_GREET_EVENING


def week_line(summary: WeeklySummary) -> str | None:
    """`None` si esta semana no hay nada que decir."""
    names = [strings.UI_TASTE_LABELS.get(t.tag, t.tag).lower() for t in summary.top]
    return strings.UI_HOME_WEEK.format(tags=" · ".join(names)) if names else None


def format_sources(items: list[Source]) -> str:
    """Una fuente por línea; las desactivadas llevan `#` delante."""
    return "\n".join(
        f"{'' if s.enabled else '# '}{s.name} | {s.template}" for s in items
    )


def parse_sources(text: str) -> list[Source]:
    """Líneas `Nombre | dirección` (o solo la dirección); lo inválido se ignora."""
    found: list[Source] = []
    for raw in text.splitlines():
        line = raw.strip()
        enabled = not line.startswith("#")
        line = line.lstrip("#").strip()
        name, sep, template = line.partition("|")
        if not sep:
            name, template = "", name
        template = template.strip()
        if valid(template):
            found.append(Source(name=name.strip(), template=template, enabled=enabled))
    return found


def format_report(items: list[SourceCheck]) -> str:
    """Una línea por fuente: las que sirven primero, con cuántos videos trajeron."""
    ordered = sorted(items, key=lambda c: (c.status != "ok", -c.count, c.name.lower()))
    lines = [
        strings.UI_SRC_REPORT_OK.format(name=c.name, count=c.count)
        if c.status == "ok"
        else strings.UI_SRC_REPORT_BAD.format(name=c.name, detail=c.detail or "")
        for c in ordered
    ]
    return "\n".join(lines)
