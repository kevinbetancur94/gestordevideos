"""Título que pulsa una vez al color de acento (aviso de candidato válido)."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from ui import theme
from ui.anim import AnimatedWidget, AnimationClock
from ui.fonts import text
from ui.metrics import Metrics

PULSE_MS = 700


class PulseTitle(AnimatedWidget):
    """Texto cuyo color va al acento y vuelve; el reloj solo corre mientras pulsa."""

    def __init__(
        self, label: str, clock: AnimationClock, parent: QWidget | None = None
    ) -> None:
        super().__init__(clock, parent)
        self._text = label
        self._age = PULSE_MS  # en reposo
        self.setFont(text(Metrics.FONT_TITLE))
        self.setFixedHeight(self.fontMetrics().height() + Metrics.XS)
        self.set_animating(False)
        theme.bus.changed.connect(self.update)

    def pulse(self) -> None:
        self._age = 0
        self.set_animating(True)
        self.update()

    def is_pulsing(self) -> bool:
        return self._age < PULSE_MS

    def tick(self, elapsed_ms: int) -> None:
        self._age += elapsed_ms
        if self._age >= PULSE_MS:
            self._age = PULSE_MS
            self.set_animating(False)
        self.update()

    def strength(self) -> float:
        """0 en reposo, 1 en el punto medio del pulso."""
        return 1.0 - abs(2 * self._age / PULSE_MS - 1.0) if self.is_pulsing() else 0.0

    def paintEvent(self, event: QPaintEvent) -> None:
        palette = theme.active
        base, accent = QColor(palette.text_primary), QColor(palette.accent)
        k = self.strength()

        def mix(a: int, b: int) -> int:
            return round(a + (b - a) * k)

        color = QColor(
            mix(base.red(), accent.red()),
            mix(base.green(), accent.green()),
            mix(base.blue(), accent.blue()),
        )
        flags = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(color)
        painter.drawText(self.rect(), int(flags), self._text)
