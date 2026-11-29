"""Tema activo: único lugar con colores. Los nombres de campo son contrato."""

from dataclasses import dataclass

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
