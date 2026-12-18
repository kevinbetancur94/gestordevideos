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
    bg_base="#0B0B0F",
    bg_surface="#14141B",
    bg_elevated="#1C1C26",
    border="#262633",
    border_strong="#34344A",
    text_primary="#F2F2F7",
    text_secondary="#A3A3B5",
    text_muted="#70708A",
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
# clave -> (acento, acento al pasar, acento pulsado, segundo color del degradado)
ACCENTS: dict[str, tuple[str, str, str, str]] = {
    "rosa": ("#FF2D6F", "#FF5A8F", "#D81B5A", "#8B5CF6"),
    "vino": ("#B3123F", "#D23A62", "#8E0E31", "#7A1E4B"),
    "violeta": ("#8B5CF6", "#A78BFA", "#6D3FD8", "#C026D3"),
    "dorado": ("#B7791F", "#D69E2E", "#975A16", "#F59E0B"),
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
    "mature": ("#4A148C", "#B03060"),
    "forbidden": ("#12000A", "#D50032"),
}


def set_accent(key: str) -> str:
    """Tema oscuro con ese acento (o el de fábrica si no existe); devuelve la clave."""
    chosen = key if key in ACCENTS else DEFAULT_ACCENT
    accent, hover, pressed, violet = ACCENTS[chosen]
    set_theme(
        replace(
            DARK,
            accent=accent,
            accent_hover=hover,
            accent_pressed=pressed,
            violet=violet,
        )
    )
    return chosen
