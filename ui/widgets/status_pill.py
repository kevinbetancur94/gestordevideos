"""Tono por estado de descarga y la píldora que lo muestra (anexo §5).

El tono decide el color de la píldora y de la barra de progreso: descargando =
acento, procesando = violeta, completada = éxito, fallida = ámbar, en cola o
pausada = texto secundario.
"""

from enum import Enum, auto

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

import strings
from core.contracts import JobState
from ui import theme
from ui.fonts import text
from ui.metrics import Metrics


class Tone(Enum):
    """Familia de color de un estado."""

    ACTIVE = auto()
    PROCESSING = auto()
    DONE = auto()
    FAILED = auto()
    MUTED = auto()


_TONES = {
    JobState.RESOLVING: Tone.ACTIVE,
    JobState.DOWNLOADING: Tone.ACTIVE,
    JobState.PROCESSING: Tone.PROCESSING,
    JobState.COMPLETED: Tone.DONE,
    JobState.FAILED: Tone.FAILED,
}
_LABELS = {
    JobState.QUEUED: strings.UI_STATE_QUEUED,
    JobState.RESOLVING: strings.UI_STATE_RESOLVING,
    JobState.DOWNLOADING: strings.UI_STATE_DOWNLOADING,
    JobState.PROCESSING: strings.UI_STATE_PROCESSING,
    JobState.COMPLETED: strings.UI_STATE_COMPLETED,
    JobState.FAILED: strings.UI_STATE_FAILED,
    JobState.CANCELED: strings.UI_STATE_CANCELED,
}


def tone_of(state: JobState, paused: bool = False) -> Tone:
    """La pausa manda sobre el estado: una descarga pausada se ve apagada."""
    return Tone.MUTED if paused else _TONES.get(state, Tone.MUTED)


def label_of(state: JobState, paused: bool = False, live: bool = False) -> str:
    """Texto del estado, de `strings.py`."""
    if paused:
        return strings.UI_STATE_PAUSED
    if live and state is JobState.DOWNLOADING:
        return strings.UI_STATE_LIVE
    return _LABELS[state]


def tone_color(tone: Tone) -> str:
    """Color del tono en el tema activo (se lee en cada pintado)."""
    colors = theme.active
    return {
        Tone.ACTIVE: colors.accent,
        Tone.PROCESSING: colors.violet,
        Tone.DONE: colors.success,
        Tone.FAILED: colors.warning,
        Tone.MUTED: colors.text_secondary,
    }[tone]


class StatusPill(QWidget):
    """Píldora de estado: texto y borde del tono, fondo del mismo tono tenue."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = ""
        self._tone = Tone.MUTED
        self.setFont(text(Metrics.FONT_CAPTION, QFont.Weight.DemiBold))
        self.setFixedHeight(Metrics.PILL_H)
        theme.bus.changed.connect(self.update)

    @property
    def label(self) -> str:
        """Texto mostrado."""
        return self._text

    @property
    def tone(self) -> Tone:
        """Tono vigente."""
        return self._tone

    def set_text(self, text: str, tone: "Tone") -> None:
        """Texto y tono libres (estados que no son de descarga)."""
        self._text, self._tone = text, tone
        self.setFixedWidth(self.sizeHint().width())
        self.setAccessibleName(text)
        self.update()

    def set_state(
        self, state: JobState, paused: bool = False, live: bool = False
    ) -> None:
        """Texto y color según el estado de la descarga."""
        self._text = label_of(state, paused, live)
        self._tone = tone_of(state, paused)
        self.setFixedWidth(self.sizeHint().width())
        self.setAccessibleName(self._text)
        self.update()

    def sizeHint(self) -> QSize:
        width = self.fontMetrics().horizontalAdvance(self._text) + 2 * Metrics.S
        return QSize(width, Metrics.PILL_H)

    def paintEvent(self, event: QPaintEvent) -> None:
        color = QColor(tone_color(self._tone))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2
        tint = QColor(color)
        tint.setAlpha(36)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(tint)
        painter.drawRoundedRect(rect, radius, radius)
        painter.setPen(color)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._text)
