"""Genera `assets/app-icon.ico` desde el icono neutro (el modo discreto es el de
fábrica, así que el acceso directo tampoco delata la app)."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QByteArray, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QImageWriter, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

SIZE = 256


def make(svg: Path, target: Path) -> Path:
    """Escribe un .ico de SIZE×SIZE; `SystemExit` si Qt no puede."""
    app = QGuiApplication.instance() or QGuiApplication([])
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(svg)).render(painter, QRectF(0, 0, SIZE, SIZE))
    painter.end()
    writer = QImageWriter(str(target), QByteArray(b"ico"))
    if not writer.write(image):
        raise SystemExit(f"no se pudo escribir {target}: {writer.errorString()}")
    assert app is not None
    return target
