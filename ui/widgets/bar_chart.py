"""Gráfico de barras sencillo, dibujado a mano con los colores del tema."""

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from ui import theme
from ui.fonts import mono
from ui.metrics import Metrics

LABEL_H = 22
VALUE_H = 18
GAP = 0.35  # espacio entre barras, en fracción del ancho de cada una


@dataclass(frozen=True)
class Bar:
    label: str  # bajo la barra
    value: float
    caption: str  # sobre la barra, ya con formato
    tip: str  # al pasar el ratón


class BarChart(QWidget):
    """Barras verticales; el alto se reparte según el valor mayor."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bars: list[Bar] = []
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        theme.bus.changed.connect(self.update)

    def set_bars(self, bars: list[Bar], name: str) -> None:
        self.bars = bars
        self.setAccessibleName(name)
        self.setAccessibleDescription(
            "; ".join(f"{bar.label}: {bar.caption}" for bar in bars)
        )
        self.update()

    def _slots(self) -> list[QRectF]:
        """El área de cada barra (ancho completo de su ranura)."""
        if not self.bars:
            return []
        width = self.width() / len(self.bars)
        return [
            QRectF(i * width, 0, width, self.height()) for i in range(len(self.bars))
        ]

    def _bar_rect(self, index: int, slot: QRectF) -> QRectF:
        top = VALUE_H
        room = max(1.0, slot.height() - LABEL_H - top)
        biggest = max((bar.value for bar in self.bars), default=0) or 1
        height = room * self.bars[index].value / biggest
        inner = slot.width() / (1 + GAP)
        left = slot.left() + (slot.width() - inner) / 2
        bottom = top + room
        return QRectF(
            left,
            bottom - max(height, 2 if self.bars[index].value else 0),
            inner,
            max(height, 2 if self.bars[index].value else 0),
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = theme.active
        painter.setFont(mono(Metrics.FONT_CAPTION))
        muted = QColor(palette.text_secondary)
        for index, slot in enumerate(self._slots()):
            bar = self.bars[index]
            rect = self._bar_rect(index, slot)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(palette.accent if bar.value else palette.border))
            painter.drawRoundedRect(rect, 3, 3)
            painter.setPen(QColor(palette.text_primary))
            painter.drawText(
                QRectF(slot.left(), rect.top() - VALUE_H, slot.width(), VALUE_H),
                Qt.AlignmentFlag.AlignCenter,
                bar.caption if bar.value else "",
            )
            painter.setPen(muted)
            painter.drawText(
                QRectF(slot.left(), slot.bottom() - LABEL_H, slot.width(), LABEL_H),
                Qt.AlignmentFlag.AlignCenter,
                painter.fontMetrics().elidedText(
                    bar.label, Qt.TextElideMode.ElideRight, int(slot.width())
                ),
            )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        point: QPointF = event.position()
        for index, slot in enumerate(self._slots()):
            if slot.contains(point):
                QToolTip.showText(
                    event.globalPosition().toPoint(), self.bars[index].tip, self
                )
                return
        QToolTip.hideText()
