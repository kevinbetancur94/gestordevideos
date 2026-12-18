"""Ruleta: un video al azar a lo grande, con «Otro» para girar otra vez.

Está pensada para no decidir: se gira, sale algo, y se descarga, se ve en línea o
se gira de nuevo. Solo usa lo que «Para ti» ya tiene cargado, sin pedir nada.
"""

import random

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont, QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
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

SPIN_TICKS = 8  # cuántos videos pasan antes de quedarse en uno
SPIN_MS = 70
WIDTH = 560


class RouletteDialog(QDialog):
    download = Signal(str)  # id de la sugerencia
    open_link = Signal(str)
    react = Signal(str, str)  # id y «hot» o «cold»

    def __init__(self, cards: list[Card], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(strings.UI_ROULETTE_TITLE)
        self.setObjectName("roulette")
        self.setMinimumWidth(WIDTH)
        self.cards = cards
        self.card: Card | None = None
        self._last: str | None = None
        self._left = 0
        self._timer = QTimer(self)
        self._timer.setInterval(SPIN_MS)
        self._timer.timeout.connect(self._tick)

        self.kicker = QLabel(strings.UI_ROULETTE_KICKER)
        self.kicker.setProperty("role", "kicker")
        self.kicker.setFont(text(Metrics.FONT_CAPTION, QFont.Weight.Bold))
        self.thumb = Thumbnail(wide=True)
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.title.setFont(text(Metrics.FONT_H2, QFont.Weight.DemiBold))
        self.title.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum
        )
        self.meta = QLabel()
        self.meta.setWordWrap(True)
        self.meta.setProperty("role", "secondary")

        self.spin = pill(strings.UI_ROULETTE_SPIN, primary=True)
        self.get = pill(strings.UI_ACT_DOWNLOAD)
        self.watch = pill(strings.UI_ACT_WATCH)
        self.hot = pill(strings.UI_MENU_HOT)
        self.cold = pill(strings.UI_MENU_COLD)
        self.spin.clicked.connect(self.start)
        self.get.clicked.connect(self._download)
        self.watch.clicked.connect(self._open)
        self.hot.clicked.connect(lambda: self._react("hot"))
        self.cold.clicked.connect(lambda: self._react("cold"))

        main = QHBoxLayout()
        main.setSpacing(Metrics.S)
        for button in (self.spin, self.get, self.watch):
            main.addWidget(button)
        main.addStretch(1)
        reactions = QHBoxLayout()
        reactions.setSpacing(Metrics.S)
        for button in (self.hot, self.cold):
            reactions.addWidget(button)
        reactions.addStretch(1)

        column = QVBoxLayout(self)
        column.setContentsMargins(Metrics.L, Metrics.L, Metrics.L, Metrics.L)
        column.setSpacing(Metrics.S)
        for part in (self.kicker, self.thumb, self.title, self.meta):
            column.addWidget(part)
        column.addLayout(main)
        column.addLayout(reactions)

    def set_spicy(self, on: bool) -> None:
        self.kicker.setText(
            strings.UI_ROULETTE_KICKER_SPICY if on else strings.UI_ROULETTE_KICKER
        )

    def start(self) -> None:
        """Gira: pasan varios videos y se queda en uno distinto del anterior."""
        if len(self.cards) == 0:
            return
        self._left = SPIN_TICKS
        if self._left <= 0:
            self._settle()
            return
        self._timer.start()

    def _tick(self) -> None:
        self._left -= 1
        if self._left <= 0:
            self._timer.stop()
            self._settle()
        else:
            self._show(random.choice(self.cards))

    def _settle(self) -> None:
        options = [c for c in self.cards if c.id != self._last] or self.cards
        self._show(random.choice(options))
        self._last = self.card.id if self.card else None

    def _show(self, card: Card) -> None:
        self.card = card
        self.title.setText(card.title)
        self.meta.setText(card.meta)
        self.thumb.set_url(card.thumb)

    def _settled(self) -> Card | None:
        """La tarjeta elegida, o `None` mientras la ruleta aún gira."""
        return None if self._timer.isActive() else self.card

    def _download(self) -> None:
        if card := self._settled():
            self.download.emit(card.id)

    def _open(self) -> None:
        if card := self._settled():
            self.open_link.emit(card.id)

    def _react(self, value: str) -> None:
        if card := self._settled():
            self.react.emit(card.id, value)
            if value == "cold":  # no le gustó: lo quita de la ruleta y gira
                self.cards = [c for c in self.cards if c.id != card.id]
                if self.cards:
                    self.start()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Right, Qt.Key.Key_Return):
            self.start()
        elif event.key() == Qt.Key.Key_D:
            self._download()
        else:
            super().keyPressEvent(event)
