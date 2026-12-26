"""Cabecera de «Para ti»: saludo, ánimos, sorpresa, resumen de la semana y sorpresas."""

from datetime import datetime

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QFont, QResizeEvent
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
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
    ("adrenaline", strings.UI_MOOD_ADRENALINE),
    ("night", strings.UI_MOOD_NIGHT),
    ("intense", strings.UI_MOOD_INTENSE),
    ("laugh", strings.UI_MOOD_LAUGH),
    ("new", strings.UI_MOOD_NEW),
    ("homemade", strings.UI_MOOD_HOMEMADE),
    ("soft", strings.UI_MOOD_SOFT),
    ("romantic", strings.UI_MOOD_ROMANTIC),
    ("forbidden", strings.UI_MOOD_FORBIDDEN),
)
PER_ROW = 5
MOOD_H = 38


class ForYouPanel(QWidget):
    """Solo muestra y avisa; qué hace cada botón lo decide `HomeController`."""

    mood = Signal(str)
    reveal = Signal()
    hide_again = Signal()
    search = Signal(str, bool)  # texto escrito y si es solo en las fuentes +18
    favorites_changed = Signal(bool, list)  # (adult, lista de búsquedas guardadas)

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
        self.pin_button = pill(strings.UI_SEARCH_PIN)
        self.pin_button.setToolTip(strings.UI_SEARCH_PIN_TIP)
        self.pin_button.clicked.connect(self._pin_search)
        self.source_picker = QComboBox()
        self.source_picker.setToolTip(strings.UI_SEARCH_SOURCE_TIP)
        self.source_picker.setAccessibleName(strings.UI_SEARCH_SOURCE_ALL)
        self._sources: list[tuple[str, bool]] = []
        self._favorites: dict[bool, list[str]] = {False: [], True: []}
        self.source_picker.currentIndexChanged.connect(self._on_source_changed)
        self._refresh_sources()
        self.search_field.returnPressed.connect(self._search)
        self.search_button.clicked.connect(self._search)
        search_row = QHBoxLayout()
        search_row.addWidget(self.search_field, 1)
        search_row.addWidget(self.source_picker)
        search_row.addWidget(self.search_button)
        search_row.addWidget(self.pin_button)
        self.favs_bar = QWidget()
        self.favs_row = QHBoxLayout(self.favs_bar)
        self.favs_row.setContentsMargins(0, 0, 0, 0)
        self.favs_row.setSpacing(Metrics.XS)
        self.favs_bar.setVisible(False)
        self.moods: dict[str, QPushButton] = {}
        self.grid = QGridLayout()
        self.grid.setSpacing(Metrics.S)
        for key, label in MOODS:
            button = pill(f"{strings.UI_MOOD_ICONS[key]}  {label}", primary=True)
            button.setProperty("mood", key)
            button.setFixedHeight(MOOD_H)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setFont(text(Metrics.FONT_BODY, QFont.Weight.DemiBold))
            button.clicked.connect(lambda _=False, k=key: self._on_mood(k))
            self.moods[key] = button
        self._columns = 0
        self._place(PER_ROW)

        self.teaser_kicker = QLabel(strings.UI_TEASER_KICKER)
        self.teaser_kicker.setProperty("role", "kicker")
        self.teaser_kicker.setFont(text(Metrics.FONT_CAPTION, QFont.Weight.Bold))
        self.teaser = QLabel()
        self.teaser.setWordWrap(True)
        self.teaser.setFont(text(Metrics.FONT_TITLE, QFont.Weight.DemiBold))
        self.reveal_button = pill(strings.UI_HOME_REVEAL, primary=True)
        self.reveal_button.clicked.connect(self.reveal)
        self.teaser_row = QFrame()
        self.teaser_row.setObjectName("teaserCard")
        teaser = QHBoxLayout(self.teaser_row)
        teaser.setContentsMargins(Metrics.L, Metrics.M, Metrics.L, Metrics.M)
        teaser.setSpacing(Metrics.M)
        teaser_copy = QVBoxLayout()
        teaser_copy.setContentsMargins(0, 0, 0, 0)
        teaser_copy.setSpacing(Metrics.XS)
        teaser_copy.addWidget(self.teaser_kicker)
        teaser_copy.addWidget(self.teaser)
        teaser.addLayout(teaser_copy, 1)
        teaser.addWidget(self.reveal_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.hide_button = pill(strings.UI_HOME_HIDE)
        self.hide_button.clicked.connect(self.hide_again)
        self.hide_button.setVisible(False)
        teaser.addWidget(self.hide_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.teaser_row.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Metrics.S)
        layout.addWidget(self.greeting)
        layout.addLayout(search_row)
        layout.addWidget(self.favs_bar)
        layout.addLayout(self.grid)
        layout.addWidget(self.teaser_row)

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

    def _on_mood(self, key: str) -> None:
        """«Tentación» pasa el buscador a +18; otras categorías, a general."""
        if key == "forbidden" and self.spicy:
            idx = self.source_picker.findData("a:")
            if idx >= 0 and not self.is_adult_selected():
                self.source_picker.setCurrentIndex(idx)
        elif key != "forbidden" and self.is_adult_selected():
            self.source_picker.setCurrentIndex(0)
        self.mood.emit(key)

    def _on_source_changed(self, *_: object) -> None:
        self.search_field.setPlaceholderText(
            strings.UI_SEARCH_PLACEHOLDER_ADULT
            if self.is_adult_selected()
            else strings.UI_SEARCH_PLACEHOLDER
        )
        self._refresh_favorites()

    def refresh_greeting(self, hour: int | None = None) -> None:
        now = datetime.now().hour if hour is None else hour
        self.greeting.setText(home.greeting(now, self.spicy))

    def set_teaser(self, count: int, shown: bool = False) -> None:
        """Con sorpresas veladas pide «Descubrir»; ya a la vista, ofrece taparlas."""
        self._count, self._shown = count, shown
        if shown:
            text = strings.UI_SPICY_SHOWN if self.spicy else strings.UI_HOME_SHOWN
        else:
            text = strings.UI_SPICY_TEASER if self.spicy else strings.UI_HOME_TEASER
        self.teaser_kicker.setText(
            strings.UI_SPICY_TEASER_KICKER if self.spicy else strings.UI_TEASER_KICKER
        )
        self.teaser.setText(text.format(count=count))
        self.reveal_button.setVisible(not shown)
        self.hide_button.setVisible(shown)
        self.teaser_row.setVisible(count > 0)

    def set_spicy(self, spicy: bool) -> None:
        """Tono provocativo (solo con la mayoría de edad confirmada)."""
        self.spicy = spicy
        self._refresh_sources()
        self._on_source_changed()
        self.reveal_button.setText(
            strings.UI_SPICY_REVEAL if spicy else strings.UI_HOME_REVEAL
        )
        self.hide_button.setText(
            strings.UI_SPICY_HIDE if spicy else strings.UI_HOME_HIDE
        )
        self.refresh_greeting()
        self.set_teaser(self._count, self._shown)

    def set_sources(self, items: list[tuple[str, bool]]) -> None:
        """Fuentes activas (nombre, +18) para el selector único del buscador."""
        self._sources = list(items)
        self._refresh_sources()

    def _refresh_sources(self, *_: object) -> None:
        current = str(self.source_picker.currentData() or "g:")
        self.source_picker.blockSignals(True)
        self.source_picker.clear()
        self.source_picker.addItem(strings.UI_SEARCH_SOURCE_ALL, "g:")
        self.source_picker.addItem(strings.UI_SEARCH_SOURCE_YT, "g:youtube")
        for name, is_adult in self._sources:
            if not is_adult:
                self.source_picker.addItem(name, f"g:{name}")
        if self.spicy:
            self.source_picker.addItem(strings.UI_SEARCH_SOURCE_ADULT_ALL, "a:")
            for name, is_adult in self._sources:
                if is_adult:
                    self.source_picker.addItem(
                        strings.UI_SEARCH_SOURCE_ADULT_ITEM.format(name=name),
                        f"a:{name}",
                    )
        index = self.source_picker.findData(current)
        self.source_picker.setCurrentIndex(max(index, 0))
        self.source_picker.blockSignals(False)

    def is_adult_selected(self) -> bool:
        """Si la opción elegida en el desplegable busca en sitios +18."""
        data = str(self.source_picker.currentData() or "")
        return bool(self.spicy and data.startswith("a:"))

    def selected_source(self) -> str | None:
        """`"youtube"`, nombre de una fuente o `None` si busca en todas."""
        data = str(self.source_picker.currentData() or "")
        _, _, name = data.partition(":")
        return name or None

    def set_favorites(self, adult: bool, items: list[str]) -> None:
        """Búsquedas rápidas guardadas para el modo general o +18."""
        self._favorites[adult] = [t.strip() for t in items if t.strip()][:10]
        self._refresh_favorites()

    def _pin_search(self) -> None:
        query = " ".join(self.search_field.text().split())[:100]
        if not query:
            return
        adult = self.is_adult_selected()
        current = [
            q for q in self._favorites[adult] if q.casefold() != query.casefold()
        ]
        self._favorites[adult] = [query, *current][:10]
        self._refresh_favorites()
        self.favorites_changed.emit(adult, list(self._favorites[adult]))

    def _remove_favorite(self, adult: bool, query: str) -> None:
        self._favorites[adult] = [q for q in self._favorites[adult] if q != query]
        self._refresh_favorites()
        self.favorites_changed.emit(adult, list(self._favorites[adult]))

    def _run_favorite(self, query: str) -> None:
        self.search_field.setText(query)
        self._search()

    def _favorite_menu(
        self, button: QPushButton, adult: bool, query: str, pos: QPoint
    ) -> None:
        menu = QMenu(button)
        menu.addAction(strings.UI_SEARCH_FAV_REMOVE).triggered.connect(
            lambda: self._remove_favorite(adult, query)
        )
        menu.exec(button.mapToGlobal(pos))

    def _refresh_favorites(self, *_: object) -> None:
        adult = self.is_adult_selected()
        items = self._favorites[adult]
        while self.favs_row.count():
            slot = self.favs_row.takeAt(0)
            widget = slot.widget() if slot else None
            if widget is not None:
                widget.deleteLater()
        if items:
            label = QLabel(strings.UI_SEARCH_FAVS)
            label.setProperty("role", "secondary")
            self.favs_row.addWidget(label)
            for query in items:
                btn = pill(query)
                btn.setToolTip(strings.UI_SEARCH_FAV_TIP)
                btn.clicked.connect(lambda _=False, q=query: self._run_favorite(q))
                btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                btn.customContextMenuRequested.connect(
                    lambda pos, b=btn, a=adult, q=query: self._favorite_menu(
                        b, a, q, pos
                    )
                )
                self.favs_row.addWidget(btn)
            self.favs_row.addStretch(1)
        self.favs_bar.setVisible(bool(items))

    def _search(self) -> None:
        text = " ".join(self.search_field.text().split())
        if text:
            self.search.emit(text, self.is_adult_selected())

    def set_busy(self, busy: bool) -> None:
        for button in (
            *self.moods.values(),
            self.search_button,
            self.pin_button,
            self.source_picker,
        ):
            button.setEnabled(not busy)
