"""Tema activo: único lugar con colores. Los nombres de campo son contrato."""

from dataclasses import dataclass, replace

from PySide6.QtCore import QObject, Signal


@dataclass(frozen=True)
class Theme:
    """Tokens de color (anexo §5)."""

    bg_base: str
    bg_surface: str
    bg_elevated: str
    border: str
    border_strong: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_pressed: str
    violet: str
    on_accent: str  # texto sobre el acento
    success: str
    warning: str
    danger: str


DARK = Theme(
    bg_base="#0E090D",
    bg_surface="#171018",
    bg_elevated="#221725",
    border="#322338",
    border_strong="#47324F",
    text_primary="#F6F2F7",
    text_secondary="#B6A8BE",
    text_muted="#82738C",
    accent="#FF2D6F",
    accent_hover="#FF5A8F",
    accent_pressed="#D81B5A",
    violet="#8B5CF6",
    on_accent="#FFFFFF",
    success="#4CC38A",
    warning="#FFB020",
    danger="#F0616D",
)


class _Bus(QObject):
    changed = Signal()


bus = _Bus()
active: Theme = DARK


def set_theme(theme: Theme) -> None:
    """Cambia el tema y avisa; los widgets no se recrean."""
    global active
    active = theme
    bus.changed.emit()


DEFAULT_ACCENT = "rosa"
# Atmósferas oscuras completas: cada una tiñe fondos, bordes y acento.
THEMES: dict[str, Theme] = {
    "rosa": DARK,
    "vino": replace(
        DARK,
        bg_base="#12090C",
        bg_surface="#1C1015",
        bg_elevated="#29171F",
        border="#3E232F",
        border_strong="#573142",
        text_primary="#F7F2F4",
        text_secondary="#BFA8B1",
        text_muted="#8D757F",
        accent="#E83663",
        accent_hover="#F45B82",
        accent_pressed="#B81D46",
        violet="#9D174D",
    ),
    "violeta": replace(
        DARK,
        bg_base="#090C15",
        bg_surface="#111727",
        bg_elevated="#1B233B",
        border="#2A3554",
        border_strong="#3B4A73",
        text_primary="#F1F5F9",
        text_secondary="#A6B4CE",
        text_muted="#7786A3",
        accent="#9D78FA",
        accent_hover="#B497FC",
        accent_pressed="#7C4DFF",
        violet="#38BDF8",
        on_accent="#090C15",
    ),
    "dorado": replace(
        DARK,
        bg_base="#0F0C09",
        bg_surface="#1A1510",
        bg_elevated="#261F17",
        border="#3B3024",
        border_strong="#544432",
        text_primary="#F7F4EE",
        text_secondary="#BFB5A4",
        text_muted="#8C8272",
        accent="#E5A024",
        accent_hover="#F3B94B",
        accent_pressed="#B7791F",
        violet="#F59E0B",
        on_accent="#120E09",
    ),
    "esmeralda": replace(
        DARK,
        bg_base="#08100E",
        bg_surface="#101D19",
        bg_elevated="#182B25",
        border="#244038",
        border_strong="#33594E",
        text_primary="#F0F7F4",
        text_secondary="#A3BFB5",
        text_muted="#738F85",
        accent="#10B981",
        accent_hover="#34D399",
        accent_pressed="#059669",
        violet="#06B6D4",
        on_accent="#08100E",
    ),
}
# Compatibilidad con pruebas y lectores que esperan las 4 tuplas de acento.
ACCENTS: dict[str, tuple[str, str, str, str]] = {
    key: (t.accent, t.accent_hover, t.accent_pressed, t.violet)
    for key, t in THEMES.items()
}


# ánimo -> (inicio, fin) del degradado de su botón; el texto siempre es claro
MOOD_COLORS: dict[str, tuple[str, str]] = {
    "soft": ("#3B4BB5", "#5B7CFA"),
    "intense": ("#B3261E", "#F2682B"),
    "new": ("#0E8F7E", "#38C98B"),
    "romantic": ("#C2185B", "#F06292"),
    "tease": ("#8E24AA", "#E040A0"),
    "couple": ("#D81B60", "#FF7A59"),
    "wild": ("#C62828", "#FF9800"),
    "night": ("#1A1B4B", "#5B2D8E"),
    "adrenaline": ("#E65100", "#F5B700"),
    "laugh": ("#2E7D32", "#C0CA33"),
    "direct": ("#880E4F", "#FF2D6F"),
    "homemade": ("#8D5B2A", "#D9954B"),
    "girls": ("#AD1457", "#BA68C8"),
    "forbidden": ("#12000A", "#D50032"),
}


def set_accent(key: str) -> str:
    """Aplica la atmósfera elegida (o la de fábrica si no existe); devuelve la clave."""
    chosen = key if key in THEMES else DEFAULT_ACCENT
    set_theme(THEMES[chosen])
    return chosen
