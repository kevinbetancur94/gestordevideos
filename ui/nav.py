"""Entradas de la barra lateral y su posición: un solo lugar para el orden."""

import strings

DOWNLOADS, HISTORY, LIBRARY, SUGGESTIONS, SETTINGS = range(5)

ITEMS = (
    ("download", strings.UI_NAV_DOWNLOADS),
    ("history", strings.UI_NAV_HISTORY),
    ("library", strings.UI_NAV_LIBRARY),
    ("lightbulb", strings.UI_NAV_SUGGESTIONS),
    ("settings", strings.UI_NAV_SETTINGS),
)
assert len(ITEMS) == SETTINGS + 1
