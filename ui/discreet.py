"""Modo discreto (anexo §13): cómo se ve una miniatura según el nivel elegido.

Las funciones son puras sobre `QImage`; `discreet` guarda el nivel vigente y
avisa a los widgets cuando cambia.
"""

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QImage

MOSAIC_W = 32  # ancho al que se reduce antes de ampliar sin suavizado
LEVELS = ("mosaico", "oculto", "off")


class Discreet(QObject):
    """Nivel vigente (`mosaico` por defecto)."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.level = "mosaico"

    def set_level(self, level: str) -> None:
        if level in LEVELS and level != self.level:
            self.level = level
            self.changed.emit()


discreet = Discreet()


def sharp(image: QImage, size: QSize) -> QImage:
    """Versión nítida: rellena el hueco recortando lo que sobre."""
    fitted = image.scaled(
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    left = (fitted.width() - size.width()) // 2
    top = (fitted.height() - size.height()) // 2
    return fitted.copy(left, top, size.width(), size.height())


def mosaic(image: QImage, size: QSize) -> QImage:
    """Formas y colores, sin detalle: 32 px de ancho ampliados por vecino cercano."""
    small = sharp(image, size).scaledToWidth(
        MOSAIC_W, Qt.TransformationMode.SmoothTransformation
    )
    return small.scaled(
        size,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )


def render(
    image: QImage | None, level: str, revealed: bool, size: QSize
) -> QImage | None:
    """Lo que se pinta según el nivel; `None` es el rectángulo con icono."""
    if image is None or (level == "oculto" and not revealed):
        return None
    return sharp(image, size) if level == "off" or revealed else mosaic(image, size)
