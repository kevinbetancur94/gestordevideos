"""Gráfica en línea de la velocidad: 80x18, últimas 60 muestras (anexo §8)."""

from collections.abc import Sequence

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QWidget

from ui import theme
from ui.metrics import Metrics

PAD = 3.0
LINE_W = 2.0
FILL_ALPHA = 70


class Sparkline(QWidget):
    """Línea suavizada con relleno degradado de baja opacidad."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._samples: list[float] = []
        self.setFixedSize(Metrics.SPARK_W, Metrics.SPARK_H)
        theme.bus.changed.connect(self.update)

    @property
    def samples(self) -> list[float]:
        """Muestras mostradas (como mucho las últimas 60)."""
        return list(self._samples)

    def set_samples(self, samples: Sequence[float]) -> None:
        """Con menos de dos muestras no se dibuja nada."""
        self._samples = [max(0.0, v) for v in samples[-Metrics.SPARK_SAMPLES :]]
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(Metrics.SPARK_W, Metrics.SPARK_H)

    def _points(self) -> list[QPointF]:
        count = len(self._samples)
        top = max(self._samples) or 1.0
        width = self.width() - 2 * PAD
        height = self.height() - 2 * PAD
        return [
            QPointF(PAD + width * i / (count - 1), PAD + height * (1 - v / top))
            for i, v in enumerate(self._samples)
        ]

    def _curve(self, points: list[QPointF]) -> QPainterPath:
        """Catmull-Rom a Bézier, con los puntos de control dentro del recuadro."""
        low, high = PAD, self.height() - PAD
        path = QPainterPath(points[0])
        for i in range(len(points) - 1):
            p0 = points[max(i - 1, 0)]
            p1, p2 = points[i], points[i + 1]
            p3 = points[min(i + 2, len(points) - 1)]
            c1 = QPointF(p1.x() + (p2.x() - p0.x()) / 6, p1.y() + (p2.y() - p0.y()) / 6)
            c2 = QPointF(p2.x() - (p3.x() - p1.x()) / 6, p2.y() - (p3.y() - p1.y()) / 6)
            c1.setY(min(max(c1.y(), low), high))
            c2.setY(min(max(c2.y(), low), high))
            path.cubicTo(c1, c2, p2)
        return path

    def paintEvent(self, event: QPaintEvent) -> None:
        if len(self._samples) < 2:
            return
        color = QColor(theme.active.accent)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        points = self._points()
        line = self._curve(points)
        area = QPainterPath(line)
        area.lineTo(points[-1].x(), self.height())
        area.lineTo(points[0].x(), self.height())
        area.closeSubpath()
        fade = QLinearGradient(0, 0, 0, self.height())
        top, bottom = QColor(color), QColor(color)
        top.setAlpha(FILL_ALPHA)
        bottom.setAlpha(0)
        fade.setColorAt(0, top)
        fade.setColorAt(1, bottom)
        painter.fillPath(area, fade)
        pen = QPen(color, LINE_W)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawPath(line)
