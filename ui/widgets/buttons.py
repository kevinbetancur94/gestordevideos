"""Botones con tamaño cómodo para cabeceras y barras (los del tema, no los de Qt)."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from ui.metrics import Metrics


def pill(label: str, primary: bool = False) -> QPushButton:
    """Botón con relleno, alto fijo y ancho mínimo; `primary` lleva el degradado."""
    button = QPushButton(label)
    button.setProperty("role", "primary" if primary else "action")
    button.setProperty("pill", True)
    button.setFixedHeight(Metrics.PILL_H_BTN)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button
