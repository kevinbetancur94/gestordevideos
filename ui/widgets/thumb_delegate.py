"""Miniatura en una celda de tabla, con el mismo modo discreto que las tarjetas."""

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from ui import icons, theme
from ui.discreet import discreet, render
from ui.metrics import Metrics
from ui.thumbs import loader

THUMB = QSize(64, 36)
ICON = 16


class ThumbDelegate(QStyledItemDelegate):
    """Pinta la miniatura de `Qt.UserRole` (URL); nítida con cursor o fila elegida."""

    def __init__(self, parent: object = None) -> None:
        super().__init__(parent)  # type: ignore[arg-type]
        self._cache: dict[tuple[str, str, bool], QImage] = {}
        loader.cleared.connect(self._cache.clear)

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QSize:
        return THUMB + QSize(Metrics.S * 2, Metrics.S)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        super().paint(painter, option, QModelIndex())  # fondo y selección
        state = option.state
        revealed = bool(
            state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected)
        )
        url = index.data(Qt.ItemDataRole.UserRole)
        image = loader.get(url) if url else None
        left = option.rect.left() + Metrics.S
        top = option.rect.top() + (option.rect.height() - THUMB.height()) // 2
        target = QRectF(left, top, THUMB.width(), THUMB.height())
        shape = QPainterPath()
        shape.addRoundedRect(target, Metrics.XS, Metrics.XS)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        made = self._made(url, image, revealed)
        if made is not None:
            painter.setClipPath(shape)
            painter.drawImage(target.toRect(), made)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.active.bg_elevated))
            painter.drawPath(shape)
            icon = icons.pixmap("film", theme.active.text_muted, ICON)
            painter.drawPixmap(
                int(target.center().x() - ICON / 2),
                int(target.center().y() - ICON / 2),
                icon,
            )
        painter.restore()

    def _made(
        self, url: str | None, image: QImage | None, revealed: bool
    ) -> QImage | None:
        level = discreet.level
        key = (url or "", level, revealed)
        if key not in self._cache:
            made = render(image, level, revealed, THUMB)
            if made is None:
                return None
            self._cache[key] = made
        return self._cache[key]
