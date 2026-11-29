"""Barra de progreso de 6 px con degradado y brillo que la recorre (anexo §8).

Descargando: degradado acento a violeta con brillo animado. Procesando: violeta
liso, sin brillo. Sin porcentaje conocido (`None`): un tramo que va y viene. El
brillo usa el reloj compartido y solo corre mientras la barra se ve.
"""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from ui import theme
from ui.anim import AnimatedWidget, AnimationClock
from ui.metrics import Metrics
from ui.widgets.status_pill import Tone, tone_color

GLOW_ALPHA = 110
SEGMENT = 0.3  # ancho del tramo sin porcentaje, respecto a la barra


class ProgressBar(AnimatedWidget):
    """Progreso de 0 a 1, o `None` si aún no se conoce."""

    def __init__(self, clock: AnimationClock, parent: QWidget | None = None) -> None:
        super().__init__(clock, parent)
        self._value: float | None = 0.0
        self._tone = Tone.ACTIVE
        self._phase = 0.0
        self.setFixedHeight(Metrics.BAR_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        theme.bus.changed.connect(self.update)
        self._refresh_animation()

    @property
    def value(self) -> float | None:
        """Progreso vigente."""
        return self._value

    @property
    def tone(self) -> Tone:
        """Tono vigente."""
        return self._tone

    def set_progress(self, value: float | None, tone: Tone) -> None:
        """Fija el avance (se acota a 0..1) y el tono."""
        self._value = None if value is None else min(max(value, 0.0), 1.0)
        self._tone = tone
        self._refresh_animation()
        self.update()

    def _refresh_animation(self) -> None:
        moving = self._tone is Tone.ACTIVE and (self._value is None or self._value > 0)
        self.set_animating(moving)

    def tick(self, elapsed_ms: int) -> None:
        self._phase = (elapsed_ms % Metrics.GLOW_MS) / Metrics.GLOW_MS
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(120, Metrics.BAR_H)

    def _fill(self, track: QRectF) -> QRectF:
        if self._value is None:
            width = track.width() * SEGMENT
            left = track.left() - width + self._phase * (track.width() + width)
            return QRectF(left, track.top(), width, track.height())
        return QRectF(
            track.left(), track.top(), track.width() * self._value, track.height()
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.active
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.rect())
        radius = track.height() / 2
        shape = QPainterPath()
        shape.addRoundedRect(track, radius, radius)
        painter.fillPath(shape, QColor(colors.border))
        fill = self._fill(track)
        if fill.width() <= 0:
            return
        painter.setClipPath(shape)
        painter.setClipRect(fill, Qt.ClipOperation.IntersectClip)
        if self._tone is Tone.ACTIVE and self._value is not None:
            gradient = QLinearGradient(fill.topLeft(), fill.topRight())
            gradient.setColorAt(0, QColor(colors.accent))
            gradient.setColorAt(1, QColor(colors.violet))
            painter.fillRect(fill, gradient)
            self._paint_glow(painter, fill, QColor(colors.text_primary))
        else:
            painter.fillRect(fill, QColor(tone_color(self._tone)))

    def _paint_glow(self, painter: QPainter, fill: QRectF, color: QColor) -> None:
        width = max(24.0, fill.width() * 0.25)
        left = fill.left() - width + self._phase * (fill.width() + width)
        glow = QLinearGradient(QPointF(left, 0), QPointF(left + width, 0))
        clear, bright = QColor(color), QColor(color)
        clear.setAlpha(0)
        bright.setAlpha(GLOW_ALPHA)
        glow.setColorAt(0, clear)
        glow.setColorAt(0.5, bright)
        glow.setColorAt(1, clear)
        painter.fillRect(QRectF(left, fill.top(), width, fill.height()), glow)
