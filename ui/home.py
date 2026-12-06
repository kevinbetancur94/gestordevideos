"""Textos del inicio «Para ti» que dependen de la hora o de los datos (sin widgets)."""

import strings
from core.api_schema import WeeklySummary


def greeting(hour: int) -> str:
    if hour < 6:
        return strings.UI_HOME_GREET_NIGHT
    if hour < 12:
        return strings.UI_HOME_GREET_MORNING
    if hour < 19:
        return strings.UI_HOME_GREET_AFTERNOON
    return strings.UI_HOME_GREET_EVENING


def week_line(summary: WeeklySummary) -> str | None:
    """`None` si esta semana no hay nada que decir."""
    names = [strings.UI_TASTE_LABELS.get(t.tag, t.tag).lower() for t in summary.top]
    return strings.UI_HOME_WEEK.format(tags=" · ".join(names)) if names else None
