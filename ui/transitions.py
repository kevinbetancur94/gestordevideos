"""Transiciones suaves. Se pueden apagar (pruebas, sin animaciones)."""

from PySide6.QtCore import QPropertyAnimation, QTimer
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget
from shiboken6 import isValid

FADE_MS = 160
enabled = True


def fade_in(widget: QWidget | None, ms: int = FADE_MS) -> None:
    """Aparece en `ms`; al terminar quita el efecto para no costar al pintar."""
    if not enabled or widget is None:
        return
    previous = getattr(widget, "_fade", None)
    if previous is not None and isValid(previous):
        previous.stop()  # un cambio rápido de pestaña no deja dos fundidos a la vez
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(ms)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)

    def remove() -> None:
        # fuera de la señal `finished`: borrar el efecto dentro de ella rompe Qt
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)  # type: ignore[arg-type]
        if isValid(animation):
            animation.deleteLater()

    animation.finished.connect(lambda: QTimer.singleShot(0, widget, remove))
    widget._fade = animation  # type: ignore[attr-defined]
    animation.start()
