"""Chips de filtro con contador: Todas, Activas, En cola, Completadas, Fallidas."""

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QHBoxLayout, QWidget

import strings
from ui import theme
from ui.fonts import mono, text
from ui.metrics import Metrics
from ui.state import Filter

LABELS = {
    Filter.ALL: strings.UI_FILTER_ALL,
    Filter.ACTIVE: strings.UI_FILTER_ACTIVE,
    Filter.QUEUED: strings.UI_FILTER_QUEUED,
    Filter.COMPLETED: strings.UI_FILTER_COMPLETED,
    Filter.FAILED: strings.UI_FILTER_FAILED,
}


class Chip(QAbstractButton):
    """Un filtro: nombre en texto y contador en monoespaciada."""

    def __init__(self, wanted: Filter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filter = wanted
        self.count = 0
        self._label = text(Metrics.FONT_BODY, QFont.Weight.DemiBold)
        self._digits = mono(Metrics.FONT_CAPTION)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(Metrics.CHIP_H)
        theme.bus.changed.connect(self.update)
        self.set_count(0)

    def set_count(self, count: int) -> None:
        """Número mostrado junto al nombre."""
        self.count = count
        name = LABELS[self.filter]
        self.setAccessibleName(strings.UI_FILTER_NAME.format(name=name, count=count))
        self.setFixedWidth(self.sizeHint().width())
        self.update()

    def _widths(self) -> tuple[int, int]:
        label = QFontMetrics(self._label).horizontalAdvance(LABELS[self.filter])
        return label, QFontMetrics(self._digits).horizontalAdvance(str(self.count))

    def sizeHint(self) -> QSize:
        label, digits = self._widths()
        return QSize(label + digits + 2 * Metrics.M + Metrics.S, Metrics.CHIP_H)

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.active
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        radius = Metrics.RADIUS_CONTROL
        on = self.isChecked()
        border = colors.accent if self.hasFocus() else colors.border_strong
        if on:
            painter.setBrush(QColor(colors.bg_elevated))
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
        if on or self.hasFocus():
            painter.setPen(
                QPen(QColor(border), Metrics.FOCUS_W if self.hasFocus() else 1)
            )
        else:
            painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect, radius, radius)
        label, digits = self._widths()
        ink = QColor(colors.text_primary if on else colors.text_secondary)
        painter.setPen(ink)
        painter.setFont(self._label)
        left = Metrics.M
        box = QRectF(left, 0, label, self.height())
        painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, LABELS[self.filter])
        painter.setFont(self._digits)
        box = QRectF(left + label + Metrics.S, 0, digits, self.height())
        painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, str(self.count))


class FilterChips(QWidget):
    """Fila de chips excluyentes; avisa con `selected`."""

    selected = Signal(object)  # un `Filter`

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.chips = {wanted: Chip(wanted) for wanted in Filter}
        self.current = Filter.ALL
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Metrics.XS)
        for chip in self.chips.values():
            self._group.addButton(chip)
            layout.addWidget(chip)
        layout.addStretch()
        self.chips[Filter.ALL].setChecked(True)
        self._group.buttonClicked.connect(self._clicked)
        self.setAccessibleName(strings.UI_FILTERS_GROUP)

    def set_counts(self, counts: dict[Filter, int]) -> None:
        """Pone el contador de cada chip."""
        for wanted, chip in self.chips.items():
            if chip.count != counts.get(wanted, 0):
                chip.set_count(counts.get(wanted, 0))

    def _clicked(self, button: QAbstractButton) -> None:
        if isinstance(button, Chip) and button.filter is not self.current:
            self.current = button.filter
            self.selected.emit(button.filter)
