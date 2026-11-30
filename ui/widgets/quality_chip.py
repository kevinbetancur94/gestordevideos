"""Chip de una variante de calidad: «1080p · H.264 · ~120 MB» (anexo §9).

La mejor lleva borde de acento y la etiqueta «Mejor». Una variante que no se
puede elegir (DRM o calidad que exige sesión) se ve apagada y dice por qué.
"""

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget

import strings
from ui import theme
from ui.analysis import Block, Choice
from ui.fonts import mono, text
from ui.metrics import Metrics

BLOCK_TEXT = {Block.DRM: strings.UI_BLOCK_DRM, Block.LOGIN: strings.UI_BLOCK_LOGIN}


class QualityChip(QAbstractButton):
    """Una opción de calidad; se elige con clic o teclado."""

    def __init__(self, choice: Choice, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.choice = choice
        self._text_font = text(Metrics.FONT_BODY)
        self._tag_font = text(Metrics.FONT_CAPTION, QFont.Weight.DemiBold)
        self._size_font = mono(Metrics.FONT_CAPTION)
        self.setCheckable(True)
        self.setEnabled(choice.selectable)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(Metrics.CHIP_H)
        self.setAccessibleName(choice.label)
        self.setFixedWidth(self.sizeHint().width())
        if choice.selectable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        theme.bus.changed.connect(self.update)

    @property
    def tag(self) -> str:
        """Etiqueta de la derecha: «Mejor», el motivo del bloqueo o nada."""
        if self.choice.blocked is not None:
            return BLOCK_TEXT[self.choice.blocked]
        return strings.UI_BEST if self.choice.best else ""

    def _widths(self) -> tuple[int, int, int]:
        body = QFontMetrics(self._text_font).horizontalAdvance(self.choice.text)
        size = QFontMetrics(self._size_font).horizontalAdvance(self.choice.size)
        tag = QFontMetrics(self._tag_font).horizontalAdvance(self.tag)
        return body, size, tag

    def sizeHint(self) -> QSize:
        body, size, tag = self._widths()
        gaps = sum(Metrics.S for part in (size, tag) if part)
        return QSize(body + size + tag + gaps + 2 * Metrics.M, Metrics.CHIP_H)

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = theme.active
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        usable = self.isEnabled()
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        radius = Metrics.RADIUS_CONTROL
        fill = colors.bg_elevated if self.isChecked() else colors.bg_surface
        if self.hasFocus():
            line, width = colors.accent, Metrics.FOCUS_W
        elif self.choice.best and usable:
            line, width = colors.accent, 1
        else:
            hot = usable and (self.isChecked() or self.underMouse())
            line, width = (colors.border_strong if hot else colors.border), 1
        painter.setBrush(QColor(fill))
        painter.setPen(QPen(QColor(line), width))
        painter.drawRoundedRect(rect, radius, radius)

        body, size, tag = self._widths()
        ink = QColor(colors.text_primary if usable else colors.text_muted)
        quiet = QColor(colors.text_secondary if usable else colors.text_muted)
        x = float(Metrics.M)
        painter.setPen(ink)
        painter.setFont(self._text_font)
        painter.drawText(
            QRectF(x, 0, body, self.height()),
            Qt.AlignmentFlag.AlignVCenter,
            self.choice.text,
        )
        x += body
        if size:
            x += Metrics.S
            painter.setPen(quiet)
            painter.setFont(self._size_font)
            painter.drawText(
                QRectF(x, 0, size, self.height()),
                Qt.AlignmentFlag.AlignVCenter,
                self.choice.size,
            )
            x += size
        if tag:
            x += Metrics.S
            hint = colors.accent if self.choice.best and usable else colors.text_muted
            painter.setPen(QColor(hint))
            painter.setFont(self._tag_font)
            painter.drawText(
                QRectF(x, 0, tag, self.height()),
                Qt.AlignmentFlag.AlignVCenter,
                self.tag,
            )
