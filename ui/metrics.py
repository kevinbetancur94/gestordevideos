"""Medidas que no dependen del tema (anexo §5), en píxeles lógicos.

Viven fuera de `theme.py` porque los widgets solo pueden importar de allí
`active`, `Theme`, `set_theme` y `bus`.
"""


class Metrics:
    """Radios, espaciado, tipografía, tamaños y duraciones."""

    RADIUS_CONTROL = 8
    RADIUS_CARD = 12
    RADIUS_DIALOG = 16
    XS, S, M, L, XL, XXL = 4, 8, 12, 16, 24, 32
    FONT_CAPTION, FONT_BODY, FONT_STRONG = 12, 13, 14
    FONT_TITLE, FONT_H2, FONT_H1 = 16, 20, 28
    SIDEBAR_W = 72
    CANDIDATES_W = 360  # panel de candidatos (anexo §5)
    NAV_H = 64
    ICON = 24
    ICON_EMPTY = 56
    STATUS_H = 28
    FOCUS_W = 2
    MIN_W, MIN_H = 1024, 640
    CLOCK_MS = 33
    BAR_H = 6
    SPARK_W, SPARK_H, SPARK_SAMPLES = 80, 18, 60
    PILL_H = 22
    GLOW_MS = 1800
    CARD_H = 112
    THUMB_W, THUMB_H = 128, 72
    ACTIONS_W = 168
    ACTION_BTN = 28
    ROW_TITLE, ROW_META, ROW_BAR, ROW_FOOT = 28, 18, 16, 22
    REC_DOT, REC_MS = 8, 1200
    COMMAND_H = 44
    COMMAND_BUTTON_W = 112
    CHIP_H = 32
    PILL_H_BTN, PILL_W = 36, 104  # botones de las filas y las cabeceras
    LIST_PAGE = 50
    TOAST_W, TOAST_MS, TOAST_MAX = 360, 4000, 3
    TOAST_ACTION_MS = 15000
    PANEL_W, PANEL_W_SMALL, PANEL_MS = 400, 360, 180
    PANEL_WIDE_MIN, PANEL_PUSH_MIN = 1280, 1180  # anchos de ventana
    SCRIM_ALPHA = 160
    DIALOG_W, DIALOG_H = 640, 420
