"""Portada de «Para ti»: un video grande, con su miniatura y los botones a mano."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import strings
from ui.fonts import text
from ui.metrics import Metrics
from ui.widgets.buttons import pill
from ui.widgets.shelf import Card
from ui.widgets.thumbnail import Thumbnail

THUMB_MAX_W = 400


class HeroCard(QFrame):
    """Solo muestra y avisa; qué video va lo decide quien la use."""

    download = Signal(str)
    open_link = Signal(str)
    another = Signal()
    hide_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("hero")
        self.card: Card | None = None
        self.thumb = Thumbnail(wide=True)
        self.thumb.setMaximumWidth(THUMB_MAX_W)
        self.kicker = QLabel(strings.UI_HERO_KICKER)
        self.kicker.setProperty("role", "kicker")
        self.kicker.setFont(text(Metrics.FONT_CAPTION, QFont.Weight.Bold))
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.title.setFont(text(Metrics.FONT_H2, QFont.Weight.DemiBold))
        self.title.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum
        )
        self.meta = QLabel()
        self.meta.setWordWrap(True)
        self.meta.setProperty("role", "secondary")
        self.get = pill(strings.UI_ACT_DOWNLOAD, primary=True)
        self.watch = pill(strings.UI_ACT_WATCH)
        self.next = pill(strings.UI_HERO_NEXT)
        self.dismiss = pill(strings.UI_HERO_HIDE)
        self.get.clicked.connect(self._download)
        self.watch.clicked.connect(self._open)
        self.next.clicked.connect(self.another)
        self.dismiss.clicked.connect(self.hide_requested)

        buttons = QHBoxLayout()
        buttons.setSpacing(Metrics.S)
        for button in (self.get, self.watch, self.next, self.dismiss):
            buttons.addWidget(button)
        buttons.addStretch(1)
        info = QWidget()
        column = QVBoxLayout(info)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(Metrics.S)
        column.addWidget(self.kicker)
        column.addWidget(self.title)
        column.addWidget(self.meta)
        column.addStretch(1)
        column.addLayout(buttons)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(Metrics.M, Metrics.M, Metrics.M, Metrics.M)
        self.row.setSpacing(Metrics.L)
        self.row.addWidget(self.thumb, 0, Qt.AlignmentFlag.AlignTop)
        self.row.addWidget(info, 1)
        self.setVisible(False)

    def set_kicker(self, label: str) -> None:
        self.kicker.setText(label)

    def set_card(self, card: Card | None) -> None:
        """`None` la oculta: sin sugerencias no hay portada."""
        self.card = card
        self.setVisible(card is not None)
        if card is None:
            return
        self.title.setText(card.title)
        self.meta.setText(card.meta)
        self.thumb.set_url(card.thumb)
        self.setAccessibleName(strings.UI_HERO_NAME.format(title=card.title))

    def _download(self) -> None:
        if self.card is not None:
            self.download.emit(self.card.id)

    def _open(self) -> None:
        if self.card is not None:
            self.open_link.emit(self.card.id)
