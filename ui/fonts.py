"""Tipografías incluidas, con las del sistema como respaldo."""

from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

ASSETS = Path(__file__).resolve().parent.parent / "assets"
TEXT = ["Inter", "Segoe UI", "system-ui", "sans-serif"]
NUMBERS = ["JetBrains Mono", "Consolas", "monospace"]


def load(folder: Path = ASSETS / "fonts") -> set[str]:
    """Registra los .ttf; devuelve las familias cargadas (puede ser ninguna)."""
    families: set[str] = set()
    for path in sorted(folder.glob("*.ttf")):
        number = QFontDatabase.addApplicationFont(str(path))
        if number >= 0:
            families.update(QFontDatabase.applicationFontFamilies(number))
    return families


def _font(families: list[str], size: int, weight: QFont.Weight) -> QFont:
    font = QFont()
    font.setFamilies(families)
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def text(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Fuente de texto."""
    return _font(TEXT, size, weight)


def mono(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Fuente para números: velocidad, ETA, tamaños y porcentajes."""
    font = _font(NUMBERS, size, weight)
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font
