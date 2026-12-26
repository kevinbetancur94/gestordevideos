"""Una fila de tarjetas con scroll horizontal, como en un catálogo."""

from dataclasses import dataclass

from PySide6.QtCore import QModelIndex, QPoint, Qt, Signal
from PySide6.QtGui import QFont, QResizeEvent, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListView,
    QMenu,
    QVBoxLayout,
    QWidget,
)

import strings
from ui.fonts import text
from ui.metrics import Metrics
from ui.widgets.buttons import pill
from ui.widgets.library_delegate import (
    BADGE,
    CARD,
    DURATION,
    ID,
    META,
    MISSING,
    THUMB_URL,
    LibraryDelegate,
)


@dataclass(frozen=True)
class Card:
    id: str
    title: str
    meta: str = ""
    thumb: str | None = None
    badge: str = ""
    duration: str = ""
    tooltip: str = ""
    missing: bool = False


class Shelf(QFrame):
    """Título y tarjetas; se oculta sola cuando no hay ninguna."""

    activated = Signal(str)  # id de la tarjeta (doble clic o Enter)
    chosen = Signal(str, str)  # (acción, id) del menú de clic derecho
    hide_requested = Signal()  # la persona pidió ocultar esta fila

    def __init__(
        self,
        title: str,
        parent: QWidget | None = None,
        *,
        hideable: bool = False,
        featured: bool = False,
    ) -> None:
        super().__init__(parent)
        self.model = QStandardItemModel(self)
        self._allowed = True
        self.entries: list[tuple[str, str]] = []  # (acción, texto) del menú
        self.heading = QLabel(title)
        if featured:
            self.setObjectName("featuredShelf")
            self.heading.setFont(text(Metrics.FONT_H2, QFont.Weight.Bold))
            self.heading.setProperty("role", "featured-title")
        else:
            self.heading.setFont(text(Metrics.FONT_TITLE, QFont.Weight.DemiBold))
            self.heading.setProperty("role", "shelf-title")
        self.hide_button = pill(strings.UI_SHELF_HIDE) if hideable else None
        if self.hide_button is not None:
            self.hide_button.clicked.connect(self.hide_requested)
        self.list = QListView()
        self.list.setObjectName("shelfList")
        self.list.setAccessibleName(title)
        self.list.setModel(self.model)
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setFlow(QListView.Flow.LeftToRight)
        self.list.setWrapping(True)  # las tarjetas bajan de fila en vez de desplazarse
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setUniformItemSizes(True)
        self.list.setGridSize(CARD)
        self.list.setSpacing(0)
        self.list.setMouseTracking(True)
        self.list.setFrameShape(QListView.Shape.NoFrame)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.setItemDelegate(LibraryDelegate(self.list))
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setFixedHeight(CARD.height())
        self.list.activated.connect(self._activate)
        self.list.doubleClicked.connect(self._activate)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        layout = QVBoxLayout(self)
        if featured:
            layout.setContentsMargins(Metrics.L, Metrics.M, Metrics.L, Metrics.M)
            layout.setSpacing(Metrics.S)
        else:
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(Metrics.XS)
        if self.hide_button is not None:
            header = QHBoxLayout()
            header.setContentsMargins(0, 0, 0, 0)
            header.addWidget(self.heading, 1)
            header.addWidget(self.hide_button)
            layout.addLayout(header)
        else:
            layout.addWidget(self.heading)
        layout.addWidget(self.list)
        self.picked = QLabel()
        self.picked.setProperty("role", "secondary")
        self.buttons = QWidget()
        self.buttons_row = QHBoxLayout(self.buttons)
        self.buttons_row.setContentsMargins(0, 0, 0, 0)
        self.bar = QWidget()
        bar = QVBoxLayout(self.bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(Metrics.XS)
        bar.addWidget(self.picked)
        bar.addWidget(self.buttons)
        self.bar.setVisible(False)  # solo con una tarjeta elegida y acciones definidas
        layout.addWidget(self.bar)
        self.has_actions = False
        self.action_list: list[tuple[str, str]] = []
        self.list.selectionModel().currentChanged.connect(self._sync_bar)
        self.model.modelReset.connect(self._sync_bar)
        self.model.rowsRemoved.connect(self._sync_bar)
        self.model.rowsRemoved.connect(self._fit)
        self.setVisible(False)

    def _fit(self, *_: object) -> None:
        """Alto justo para todas las filas con el ancho actual (sin desplazamiento)."""
        columns = max(1, self.list.width() // CARD.width())
        rows = max(1, -(-self.model.rowCount() // columns))
        self.list.setFixedHeight(rows * CARD.height() + 2)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def set_cards(self, cards: list[Card]) -> None:
        self.model.clear()
        for card in cards:
            cell = QStandardItem(card.title)
            cell.setData(card.id, ID)
            cell.setData(card.thumb, THUMB_URL)
            cell.setData(card.meta, META)
            cell.setData(card.missing, MISSING)
            cell.setData(card.badge, BADGE)
            cell.setData(card.duration, DURATION)
            cell.setToolTip(card.tooltip or card.title)
            self.model.appendRow(cell)
        self.setVisible(self._allowed and bool(cards))
        self._fit()

    @property
    def allowed(self) -> bool:
        return self._allowed

    def set_allowed(self, on: bool) -> None:
        self._allowed = on
        self.setVisible(on and self.model.rowCount() > 0)

    def set_badge(self, id: str, label: str) -> None:
        for row in range(self.model.rowCount()):
            cell = self.model.item(row)
            if cell.data(ID) == id:
                cell.setData(label, BADGE)

    def ids(self) -> list[str]:
        return [str(self.model.item(r).data(ID)) for r in range(self.model.rowCount())]

    def set_title(self, title: str) -> None:
        self.heading.setText(title)

    def remove(self, id: str) -> None:
        for row in range(self.model.rowCount()):
            if str(self.model.item(row).data(ID)) == id:
                self.model.removeRow(row)
                self.setVisible(self._allowed and self.model.rowCount() > 0)
                return

    def set_menu(self, entries: list[tuple[str, str]]) -> None:
        """Acciones del clic derecho: pares (identificador, texto)."""
        self.entries = entries

    def set_actions(self, actions: list[tuple[str, str]]) -> None:
        """Botones bajo la tarjeta elegida: pares (id, texto); el 1.º destaca."""
        while self.buttons_row.count():
            item = self.buttons_row.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.deleteLater()
        for position, (action, label) in enumerate(actions):
            button = pill(label, primary=position == 0)
            button.clicked.connect(lambda _=False, a=action: self._act(a))
            self.buttons_row.addWidget(button)
        self.buttons_row.addStretch(1)
        self.action_list = list(actions)
        self.has_actions = bool(actions)
        self._sync_bar()

    def selected_id(self) -> str | None:
        index = self.list.currentIndex()
        return str(index.data(ID)) if index.isValid() and index.data(ID) else None

    def _act(self, action: str) -> None:
        id = self.selected_id()
        if id:
            self.chosen.emit(action, id)

    def _sync_bar(self, *_: object) -> None:
        index = self.list.currentIndex()
        shown = self.has_actions and index.isValid()
        if shown:
            title = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            clipped = title if len(title) <= 70 else title[:69] + "…"
            self.picked.setText(strings.UI_ACT_SELECTED.format(title=clipped))
        self.bar.setVisible(shown)

    def menu_for(self, id: str) -> QMenu:
        menu = QMenu(self.list)
        for action, label in self.entries:
            menu.addAction(label).triggered.connect(
                lambda _=False, a=action: self.chosen.emit(a, id)
            )
        return menu

    def _menu(self, where: QPoint) -> None:
        index = self.list.indexAt(where)
        id = index.data(ID) if index.isValid() else None
        if id and self.entries:
            self.list.setCurrentIndex(index)
            self.menu_for(str(id)).exec(self.list.viewport().mapToGlobal(where))

    def _activate(self, index: QModelIndex) -> None:
        id = index.data(ID)
        if id:
            self.activated.emit(str(id))
