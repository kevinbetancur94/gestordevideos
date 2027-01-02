"""Tarjeta de la Biblioteca: miniatura 16:9, título, datos y etiquetas."""

from PySide6.QtCore import (
    QModelIndex,
    QPersistentModelIndex,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Slot,
)
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
)

from ui import icons, theme
from ui.discreet import discreet, render
from ui.fonts import mono, text
from ui.metrics import Metrics
from ui.thumbs import loader

THUMB = QSize(232, 130)
THUMB_LARGE = QSize(336, 189)
THUMB_LIST = QSize(112, 63)
PAD = 10
TEXT_H = 84
CARD = QSize(THUMB.width() + 2 * PAD, THUMB.height() + TEXT_H + 2 * PAD)
CARD_LARGE = QSize(
    THUMB_LARGE.width() + 2 * PAD, THUMB_LARGE.height() + TEXT_H + 2 * PAD
)
ROW_LIST_H = 80
ICON = 28

# Roles del modelo de la vista.
ID, THUMB_URL, META, TAGS, MISSING, BADGE, DURATION = (
    Qt.ItemDataRole.UserRole + n for n in range(1, 8)
)


class LibraryDelegate(QStyledItemDelegate):
    """Pinta cada vídeo; la miniatura sigue el modo discreto (nítida con el cursor)."""

    def __init__(self, parent: object = None) -> None:
        super().__init__(parent)  # type: ignore[arg-type]
        self.mode = "grid"  # "grid", "large" o "list"
        self._cache: dict[tuple[str, str, bool, str], QImage] = {}
        loader.cleared.connect(self._cache.clear)
        self._view = parent if isinstance(parent, QAbstractItemView) else None
        self._repaint_pending = False
        self._repaint_timer = QTimer(self)
        self._repaint_timer.setSingleShot(True)
        self._repaint_timer.setInterval(40)
        self._repaint_timer.timeout.connect(self._flush_repaint)
        loader.ready.connect(self._arrived)

    @Slot(str)
    def _arrived(self, _url: str) -> None:
        """Repinta enseguida y agrupa llegadas en ráfaga para no trabar el scroll."""
        if self._view is None:
            return
        if not self._repaint_timer.isActive():
            self._view.viewport().update()
            self._repaint_pending = False
            self._repaint_timer.start()
        else:
            self._repaint_pending = True

    @Slot()
    def _flush_repaint(self) -> None:
        if self._view is not None and self._repaint_pending:
            self._repaint_pending = False
            self._view.viewport().update()

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QSize:
        if self.mode == "large":
            return CARD_LARGE
        if self.mode == "list":
            width = self._view.viewport().width() if self._view is not None else 600
            return QSize(max(width - 8, 320), ROW_LIST_H)
        return CARD

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        palette = theme.active
        state = option.state
        selected = bool(state & QStyle.StateFlag.State_Selected)
        hover = bool(state & QStyle.StateFlag.State_MouseOver)
        missing = bool(index.data(MISSING))
        card = QRectF(option.rect).adjusted(4, 4, -4, -4)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if hover and not selected:  # brillo suave alrededor de la tarjeta
            glow = QColor(palette.accent)
            glow.setAlpha(70)
            painter.setPen(QPen(glow, 4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(
                card.adjusted(-1, -1, 1, 1),
                Metrics.RADIUS_CARD,
                Metrics.RADIUS_CARD,
            )
        painter.setPen(QColor(palette.accent if selected or hover else palette.border))
        painter.setBrush(QColor(palette.bg_surface))
        painter.drawRoundedRect(card, Metrics.RADIUS_CARD, Metrics.RADIUS_CARD)
        if missing:
            painter.setOpacity(0.45)

        if self.mode == "list":
            self._paint_list(painter, card, index, selected, hover)
            painter.restore()
            return

        thumb_size = THUMB_LARGE if self.mode == "large" else THUMB
        target = QRectF(
            card.left() + PAD - 4,
            card.top() + PAD - 4,
            thumb_size.width(),
            thumb_size.height(),
        )
        url = index.data(THUMB_URL)
        image = loader.get(url) if url else None
        made = self._made(url, image, selected or hover, thumb_size)
        shape = QPainterPath()
        shape.addRoundedRect(target, Metrics.RADIUS_CONTROL, Metrics.RADIUS_CONTROL)
        painter.save()
        if made is not None:
            painter.setClipPath(shape)
            painter.drawImage(target.toRect(), made)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(palette.bg_elevated))
            painter.drawPath(shape)
            painter.drawPixmap(
                int(target.center().x() - ICON / 2),
                int(target.center().y() - ICON / 2),
                icons.pixmap("film", palette.text_muted, ICON),
            )
        painter.restore()
        badge = index.data(BADGE)
        if badge:
            self._badge(painter, target, str(badge))
        duration = index.data(DURATION)
        if duration:
            self._duration_pill(painter, target, str(duration))

        left, width = target.left(), target.width()
        top = target.bottom() + 6
        painter.setPen(QColor(palette.text_primary))
        painter.setFont(text(Metrics.FONT_BODY, QFont.Weight.DemiBold))
        title = index.data(Qt.ItemDataRole.DisplayRole) or ""
        painter.drawText(
            QRectF(left, top, width, 36),
            int(Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
            painter.fontMetrics().elidedText(
                title, Qt.TextElideMode.ElideRight, int(width) * 2 - 12
            ),
        )
        painter.setFont(text(Metrics.FONT_CAPTION))
        painter.setPen(QColor(palette.text_secondary))
        meta = index.data(META) or ""
        painter.drawText(
            QRectF(left, top + 38, width, 18),
            int(Qt.AlignmentFlag.AlignVCenter),
            painter.fontMetrics().elidedText(
                meta, Qt.TextElideMode.ElideRight, int(width)
            ),
        )
        tags = " ".join(f"#{t}" for t in (index.data(TAGS) or []))
        painter.setPen(QColor(palette.accent))
        painter.drawText(
            QRectF(left, top + 56, width, 18),
            int(Qt.AlignmentFlag.AlignVCenter),
            painter.fontMetrics().elidedText(
                tags, Qt.TextElideMode.ElideRight, int(width)
            ),
        )
        painter.restore()

    @staticmethod
    def _badge(painter: QPainter, target: QRectF, label: str) -> None:
        """Etiqueta pequeña sobre la esquina de la miniatura («En cola», «Nuevo»…)."""
        painter.save()
        painter.setFont(text(Metrics.FONT_CAPTION, QFont.Weight.DemiBold))
        width = painter.fontMetrics().horizontalAdvance(label) + 2 * Metrics.S
        box = QRectF(target.left() + 6, target.top() + 6, width, Metrics.PILL_H)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.active.accent))
        painter.drawRoundedRect(box, Metrics.XS, Metrics.XS)
        painter.setPen(QColor(theme.active.on_accent))
        painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter), label)
        painter.restore()

    @staticmethod
    def _duration_pill(painter: QPainter, target: QRectF, clock: str) -> None:
        """Insignia flotante de duración en la esquina inferior derecha."""
        painter.save()
        painter.setFont(mono(11))
        width = painter.fontMetrics().horizontalAdvance(clock) + 2 * Metrics.S
        height = 20
        box = QRectF(
            target.right() - width - 6, target.bottom() - height - 6, width, height
        )
        bg = QColor(theme.active.bg_base)
        bg.setAlpha(210)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(box, Metrics.XS, Metrics.XS)
        painter.setPen(QColor(theme.active.text_primary))
        painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter), clock)
        painter.restore()

    def _paint_list(
        self,
        painter: QPainter,
        card: QRectF,
        index: QModelIndex | QPersistentModelIndex,
        selected: bool,
        hover: bool,
    ) -> None:
        palette = theme.active
        thumb_y = card.top() + (card.height() - THUMB_LIST.height()) / 2
        target = QRectF(
            card.left() + 8, thumb_y, THUMB_LIST.width(), THUMB_LIST.height()
        )
        url = index.data(THUMB_URL)
        image = loader.get(url) if url else None
        made = self._made(url, image, selected or hover, THUMB_LIST)
        shape = QPainterPath()
        shape.addRoundedRect(target, Metrics.RADIUS_CONTROL, Metrics.RADIUS_CONTROL)
        painter.save()
        if made is not None:
            painter.setClipPath(shape)
            painter.drawImage(target.toRect(), made)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(palette.bg_elevated))
            painter.drawPath(shape)
            painter.drawPixmap(
                int(target.center().x() - 10),
                int(target.center().y() - 10),
                icons.pixmap("film", palette.text_muted, 20),
            )
        painter.restore()
        badge = index.data(BADGE)
        if badge:
            self._badge(painter, target, str(badge))
        duration = index.data(DURATION)
        if duration:
            self._duration_pill(painter, target, str(duration))

        left = target.right() + 12
        width = max(card.right() - left - 12, 80.0)
        painter.setPen(QColor(palette.text_primary))
        painter.setFont(text(Metrics.FONT_BODY, QFont.Weight.DemiBold))
        title = index.data(Qt.ItemDataRole.DisplayRole) or ""
        painter.drawText(
            QRectF(left, card.top() + 8, width, 22),
            int(Qt.AlignmentFlag.AlignVCenter),
            painter.fontMetrics().elidedText(
                title, Qt.TextElideMode.ElideRight, int(width)
            ),
        )
        painter.setFont(text(Metrics.FONT_CAPTION))
        painter.setPen(QColor(palette.text_secondary))
        meta = index.data(META) or ""
        painter.drawText(
            QRectF(left, card.top() + 31, width, 18),
            int(Qt.AlignmentFlag.AlignVCenter),
            painter.fontMetrics().elidedText(
                meta, Qt.TextElideMode.ElideRight, int(width)
            ),
        )
        tags = " ".join(f"#{t}" for t in (index.data(TAGS) or []))
        if tags:
            painter.setPen(QColor(palette.accent))
            painter.drawText(
                QRectF(left, card.top() + 50, width, 18),
                int(Qt.AlignmentFlag.AlignVCenter),
                painter.fontMetrics().elidedText(
                    tags, Qt.TextElideMode.ElideRight, int(width)
                ),
            )

    def _made(
        self,
        url: str | None,
        image: QImage | None,
        revealed: bool,
        size: QSize = THUMB,
    ) -> QImage | None:
        level = discreet.level
        key = (url or "", level, revealed, self.mode)
        if key not in self._cache:
            made = render(image, level, revealed, size)
            if made is None:
                return None
            if len(self._cache) >= 400:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = made
        return self._cache[key]
