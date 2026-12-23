"""Tarjeta de la Biblioteca: miniatura 16:9, título, datos y etiquetas."""

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRectF, QSize, Qt, Slot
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
PAD = 10
TEXT_H = 84
CARD = QSize(THUMB.width() + 2 * PAD, THUMB.height() + TEXT_H + 2 * PAD)
ICON = 28

# Roles del modelo de la vista.
ID, THUMB_URL, META, TAGS, MISSING, BADGE, DURATION = (
    Qt.ItemDataRole.UserRole + n for n in range(1, 8)
)


class LibraryDelegate(QStyledItemDelegate):
    """Pinta cada vídeo; la miniatura sigue el modo discreto (nítida con el cursor)."""

    def __init__(self, parent: object = None) -> None:
        super().__init__(parent)  # type: ignore[arg-type]
        self._cache: dict[tuple[str, str, bool], QImage] = {}
        loader.cleared.connect(self._cache.clear)
        self._view = parent if isinstance(parent, QAbstractItemView) else None
        loader.ready.connect(self._arrived)

    @Slot(str)
    def _arrived(self, _url: str) -> None:
        """Llegó una imagen: se repinta, si no la tarjeta seguía vacía."""
        if self._view is not None:
            self._view.viewport().update()

    def sizeHint(
        self,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QSize:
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

        target = QRectF(
            card.left() + PAD - 4, card.top() + PAD - 4, THUMB.width(), THUMB.height()
        )
        url = index.data(THUMB_URL)
        image = loader.get(url) if url else None
        made = self._made(url, image, selected or hover)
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
