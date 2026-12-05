"""Entradas de la barra lateral y su posición: un solo lugar para el orden."""

import strings

DOWNLOADS, CAPTURE, HISTORY, SUGGESTIONS, STATS, SETTINGS = range(6)

ITEMS = (
    ("download", strings.UI_NAV_DOWNLOADS),
    ("radar", strings.UI_NAV_CAPTURE),
    ("history", strings.UI_NAV_HISTORY),
    ("lightbulb", strings.UI_NAV_SUGGESTIONS),
    ("chart-column", strings.UI_NAV_STATS),
    ("settings", strings.UI_NAV_SETTINGS),
)
assert len(ITEMS) == SETTINGS + 1
