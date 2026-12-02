"""Miniatura de tarjeta y de panel, con el modo discreto aplicado."""

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QFocusEvent,
    QImage,
    QPainter,
    QPainterPath,
    QPaintEvent,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from ui import icons, theme
from ui.discreet import discreet, render
from ui.metrics import Metrics
from ui.thumbs import loader


class Thumbnail(QWidget):
    """Miniatura según el modo discreto; nítida solo con cursor o foco.

    `wide` es la grande del panel: ocupa el ancho disponible en 16:9 y se revela
    ella sola; en las tarjetas es la tarjeta la que avisa con `set_revealed`.
    """

    def __init__(self, wide: bool = False) -> None:
        super().__init__()
        self.wide = wide
        self.url: str | None = None
        self.revealed = False
        self._cache: dict[tuple[str, str, bool, int], QImage] = {}
        if wide:
            policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            policy.setHeightForWidth(True)
            self.setSizePolicy(policy)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        else:
            self.setFixedSize(Metrics.THUMB_W, Metrics.THUMB_H)
        theme.bus.changed.connect(self.update)
        discreet.changed.connect(self.update)
        loader.ready.connect(self._arrived)
        loader.cleared.connect(self._forget)

    def hasHeightForWidth(self) -> bool:
        return self.wide

    def heightForWidth(self, width: int) -> int:
        return width * Metrics.THUMB_H // Metrics.THUMB_W

    def sizeHint(self) -> QSize:
        if not self.wide:
            return super().sizeHint()
        width = Metrics.PANEL_W_SMALL
        return QSize(width, self.heightForWidth(width))

    def set_url(self, url: str | None) -> None:
        if url != self.url:
            self.url = url
            self.update()

    def set_revealed(self, revealed: bool) -> None:
        if revealed != self.revealed:
            self.revealed = revealed
            self.update()

    def shown(self) -> QImage | None:
        """Lo que se pinta: `None` es el rectángulo con icono."""
        image = loader.get(self.url) if self.url else None
        level, size = discreet.level, self.size() * self.devicePixelRatioF()
        key = (self.url or "", level, self.revealed, size.width())
        if key not in self._cache:
            made = render(image, level, self.revealed, size)
            if made is None:
                return None
            self._cache[key] = made
        return self._cache[key]

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        if self.wide:
            self.set_revealed(True)

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        if self.wide:
            self.set_revealed(self.hasFocus())

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        if self.wide:
            self.set_revealed(True)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if self.wide:
            self.set_revealed(self.underMouse())

    def _forget(self) -> None:
        self._cache.clear()
        self.update()

    def _arrived(self, url: str) -> None:
        if url == self.url:
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = Metrics.RADIUS_CONTROL
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), radius, radius)
        image = self.shown()
        if image is not None:
            painter.setClipPath(shape)
            image.setDevicePixelRatio(self.devicePixelRatioF())
            painter.drawImage(0, 0, image)
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.active.bg_elevated))
        painter.drawPath(shape)
        icon = icons.pixmap(
            "film", theme.active.text_muted, Metrics.ICON, self.devicePixelRatioF()
        )
        left = (self.width() - Metrics.ICON) // 2
        painter.drawPixmap(left, (self.height() - Metrics.ICON) // 2, icon)
