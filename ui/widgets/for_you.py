"""Cabecera de «Para ti»: saludo, ánimos, sorpresa, resumen de la semana y sorpresas."""

from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont, QResizeEvent
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import strings
from ui import home
from ui.fonts import text
from ui.metrics import Metrics
from ui.widgets.buttons import pill

MOODS = (
    ("soft", strings.UI_MOOD_SOFT),
    ("intense", strings.UI_MOOD_INTENSE),
    ("new", strings.UI_MOOD_NEW),
    ("romantic", strings.UI_MOOD_ROMANTIC),
    ("tease", strings.UI_MOOD_TEASE),
    ("couple", strings.UI_MOOD_COUPLE),
    ("wild", strings.UI_MOOD_WILD),
    ("night", strings.UI_MOOD_NIGHT),
    ("adrenaline", strings.UI_MOOD_ADRENALINE),
    ("laugh", strings.UI_MOOD_LAUGH),
    ("direct", strings.UI_MOOD_DIRECT),
    ("homemade", strings.UI_MOOD_HOMEMADE),
    ("girls", strings.UI_MOOD_GIRLS),
    ("forbidden", strings.UI_MOOD_FORBIDDEN),
)
PER_ROW = 5
MOOD_H = 52


class ForYouPanel(QWidget):
    """Solo muestra y avisa; qué hace cada botón lo decide `HomeController`."""

    mood = Signal(str)
    surprise = Signal()
    roulette = Signal()
    reveal = Signal()
    hide_again = Signal()
    sources = Signal()
    check_sources = Signal()
    search = Signal(str, bool)  # texto escrito y si es solo en las fuentes +18

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.spicy = False
        self._count = 0
        self._shown = False
        self.greeting = QLabel(home.greeting(datetime.now().hour))
        self.greeting.setFont(text(Metrics.FONT_TITLE, QFont.Weight.DemiBold))
        self.search_field = QLineEdit()
        self.search_field.setPlaceholderText(strings.UI_SEARCH_PLACEHOLDER)
        self.search_field.setAccessibleName(strings.UI_SEARCH_PLACEHOLDER)
        self.search_field.setMaxLength(100)
        self.search_field.setClearButtonEnabled(True)
        self.search_button = pill(strings.UI_SEARCH_BUTTON, primary=True)
        self.adult_toggle = pill(strings.UI_SEARCH_ADULT)
        self.adult_toggle.setCheckable(True)
        self.adult_toggle.setToolTip(strings.UI_SEARCH_ADULT_TIP)
        self.adult_toggle.setVisible(False)  # solo con la mayoría de edad confirmada
        self.search_field.returnPressed.connect(self._search)
        self.search_button.clicked.connect(self._search)
        search_row = QHBoxLayout()
        search_row.addWidget(self.search_field, 1)
        search_row.addWidget(self.adult_toggle)
        search_row.addWidget(self.search_button)
        self.moods: dict[str, QPushButton] = {}
        self.grid = QGridLayout()
        self.grid.setSpacing(Metrics.S)
        for key, label in MOODS:
            button = pill(f"{strings.UI_MOOD_ICONS[key]}  {label}", primary=True)
            button.setProperty("mood", key)
            button.setFixedHeight(MOOD_H)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setFont(text(Metrics.FONT_STRONG, QFont.Weight.DemiBold))
            button.clicked.connect(lambda _=False, k=key: self.mood.emit(k))
            self.moods[key] = button
        self._columns = 0
        self._place(PER_ROW)
        row = QHBoxLayout()
        self.surprise_button = pill(strings.UI_MOOD_SURPRISE)
        self.surprise_button.clicked.connect(self.surprise)
        row.addWidget(self.surprise_button)
        self.roulette_button = pill(strings.UI_ROULETTE_BUTTON)
        self.roulette_button.clicked.connect(self.roulette)
        row.addWidget(self.roulette_button)
        self.sources_button = pill(strings.UI_SRC_BUTTON)
        self.sources_button.clicked.connect(self.sources)
        row.addWidget(self.sources_button)
        self.check_button = pill(strings.UI_SRC_CHECK_BUTTON)
        self.check_button.clicked.connect(self.check_sources)
        row.addWidget(self.check_button)
        row.addStretch(1)

        self.week = QLabel()
        self.week.setProperty("role", "secondary")
        self.more = pill(strings.UI_HOME_WEEK_MORE)
        self.more.clicked.connect(lambda: self.mood.emit("same"))
        self.week_row = QWidget()
        week = QHBoxLayout(self.week_row)
        week.setContentsMargins(0, 0, 0, 0)
        week.addWidget(self.week)
        week.addWidget(self.more)
        week.addStretch(1)
        self.week_row.setVisible(False)

        self.teaser = QLabel()
        self.reveal_button = pill(strings.UI_HOME_REVEAL, primary=True)
        self.reveal_button.clicked.connect(self.reveal)
        self.teaser_row = QWidget()
        teaser = QHBoxLayout(self.teaser_row)
        teaser.setContentsMargins(0, 0, 0, 0)
        teaser.addWidget(self.teaser)
        teaser.addWidget(self.reveal_button)
        self.hide_button = pill(strings.UI_HOME_HIDE)
        self.hide_button.clicked.connect(self.hide_again)
        self.hide_button.setVisible(False)
        teaser.addWidget(self.hide_button)
        teaser.addStretch(1)
        self.teaser_row.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Metrics.S)
        layout.addWidget(self.greeting)
        layout.addLayout(search_row)
        layout.addLayout(self.grid)
        layout.addLayout(row)
        layout.addWidget(self.teaser_row)
        layout.addWidget(self.week_row)

    def _place(self, columns: int) -> None:
        """Reparte los ánimos en `columns` columnas; la última queda libre."""
        if columns == self._columns:
            return
        self._columns = columns
        for button in self.moods.values():
            self.grid.removeWidget(button)
        for index, button in enumerate(self.moods.values()):
            self.grid.addWidget(button, index // columns, index % columns)
        for column in range(len(MOODS) + 1):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Con menos ancho caben menos botones por fila: baja a más filas."""
        super().resizeEvent(event)
        widest = max(b.sizeHint().width() for b in self.moods.values())
        step = widest + Metrics.S
        self._place(max(2, min(len(MOODS), (event.size().width() + Metrics.S) // step)))

    def refresh_greeting(self, hour: int | None = None) -> None:
        now = datetime.now().hour if hour is None else hour
        self.greeting.setText(home.greeting(now, self.spicy))

    def set_week(self, line: str | None) -> None:
        self.week.setText(line or "")
        self.week_row.setVisible(bool(line))

    def set_teaser(self, count: int, shown: bool = False) -> None:
        """Con sorpresas veladas pide «Descubrir»; ya a la vista, ofrece taparlas."""
        self._count, self._shown = count, shown
        if shown:
            text = strings.UI_SPICY_SHOWN if self.spicy else strings.UI_HOME_SHOWN
        else:
            text = strings.UI_SPICY_TEASER if self.spicy else strings.UI_HOME_TEASER
        self.teaser.setText(text.format(count=count))
        self.reveal_button.setVisible(not shown)
        self.hide_button.setVisible(shown)
        self.teaser_row.setVisible(count > 0)

    def set_spicy(self, spicy: bool) -> None:
        """Tono provocativo (solo con la mayoría de edad confirmada)."""
        self.spicy = spicy
        self.adult_toggle.setVisible(spicy)
        if not spicy:
            self.adult_toggle.setChecked(False)
        self.reveal_button.setText(
            strings.UI_SPICY_REVEAL if spicy else strings.UI_HOME_REVEAL
        )
        self.hide_button.setText(
            strings.UI_SPICY_HIDE if spicy else strings.UI_HOME_HIDE
        )
        self.refresh_greeting()
        self.set_teaser(self._count, self._shown)

    def _search(self) -> None:
        text = " ".join(self.search_field.text().split())
        if text:
            self.search.emit(text, self.adult_toggle.isChecked())

    def set_busy(self, busy: bool) -> None:
        for button in (
            *self.moods.values(),
            self.more,
            self.surprise_button,
            self.search_button,
            self.adult_toggle,
        ):
            button.setEnabled(not busy)
