"""Vista Biblioteca: lo descargado como tarjetas, con búsqueda y etiquetas.

Solo muestra; qué hacen «Reproducir», «Mostrar carpeta» y «Etiquetas» lo decide
`LibraryController`.
"""

from pathlib import Path

from PySide6.QtCore import QModelIndex, QPoint, Qt, Signal
from PySide6.QtGui import QFont, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMenu,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Download
from ui import formatting
from ui.fonts import text
from ui.metrics import Metrics
from ui.widgets.empty_state import EmptyState
from ui.widgets.library_delegate import (
    CARD,
    ID,
    META,
    MISSING,
    TAGS,
    THUMB_URL,
    LibraryDelegate,
)

GRID, EMPTY = 0, 1


class LibraryView(QWidget):
    """Tarjetas filtrables por texto y etiqueta."""

    play = Signal(str)
    folder = Signal(str)
    edit_tags = Signal(str)
    recommend = Signal(str)
    refresh = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.items: list[Download] = []
        self.can_recommend = False
        self.tags: dict[str, list[str]] = {}
        self.model = QStandardItemModel(self)

        title = QLabel(strings.UI_LIB_TITLE)
        title.setFont(text(Metrics.FONT_H2, QFont.Weight.DemiBold))
        self.search = QLineEdit()
        self.search.setPlaceholderText(strings.UI_LIB_SEARCH)
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(strings.UI_LIB_SEARCH)
        self.tag_filter = QComboBox()
        self.tag_filter.setAccessibleName(strings.UI_LIB_TAG_FILTER)
        self.count = QLabel()
        self.count.setProperty("role", "secondary")

        self.list = QListView()
        self.list.setModel(self.model)
        self.list.setAccessibleName(strings.UI_LIB_LIST_NAME)
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setUniformItemSizes(True)
        self.list.setGridSize(CARD)
        self.list.setSpacing(0)
        self.list.setMouseTracking(True)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.setItemDelegate(LibraryDelegate(self.list))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.activated.connect(self._play)
        self.list.doubleClicked.connect(self._play)

        self.empty = EmptyState(
            "library", strings.UI_LIB_EMPTY, strings.UI_LIB_EMPTY_HINT
        )
        self.body = QStackedWidget()
        self.body.addWidget(self.list)
        self.body.addWidget(self.empty)
        self.body.setCurrentIndex(EMPTY)

        tools = QHBoxLayout()
        tools.addWidget(self.search, 1)
        tools.addWidget(self.tag_filter)
        tools.addWidget(self.count)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.L, Metrics.L, Metrics.L, Metrics.M)
        layout.setSpacing(Metrics.M)
        layout.addWidget(title)
        layout.addLayout(tools)
        layout.addWidget(self.body, 1)

        self.search.textChanged.connect(self._rebuild)
        self.tag_filter.currentIndexChanged.connect(self._rebuild)

    # --- datos

    def set_items(self, items: list[Download], tags: dict[str, list[str]]) -> None:
        """Reemplaza todo; el filtro de etiqueta se conserva si sigue existiendo."""
        self.items, self.tags = items, tags
        self._fill_tag_filter()
        self._rebuild()

    def set_tags(self, id: str, tags: list[str]) -> None:
        if tags:
            self.tags[id] = tags
        else:
            self.tags.pop(id, None)
        self._fill_tag_filter()
        self._rebuild()

    def _fill_tag_filter(self) -> None:
        current = self.tag_filter.currentData()
        names = sorted({tag for tags in self.tags.values() for tag in tags})
        self.tag_filter.blockSignals(True)
        self.tag_filter.clear()
        self.tag_filter.addItem(strings.UI_LIB_ALL_TAGS, None)
        for name in names:
            self.tag_filter.addItem(f"#{name}", name)
        index = self.tag_filter.findData(current) if current else 0
        self.tag_filter.setCurrentIndex(max(index, 0))
        self.tag_filter.blockSignals(False)

    def _visible(self) -> list[Download]:
        needle = self.search.text().strip().casefold()
        wanted = self.tag_filter.currentData()
        shown = []
        for item in self.items:
            tags = self.tags.get(item.id, [])
            haystack = (
                f"{item.title or ''} {item.site or ''} {' '.join(tags)}".casefold()
            )
            if needle in haystack and (wanted is None or wanted in tags):
                shown.append(item)
        return shown

    def _rebuild(self) -> None:
        shown = self._visible()
        self.model.clear()
        for item in shown:
            cell = QStandardItem(item.title or item.url)
            cell.setData(item.id, ID)
            cell.setData(item.thumbnail_url, THUMB_URL)
            cell.setData(self._meta(item), META)
            cell.setData(self.tags.get(item.id, []), TAGS)
            cell.setData(not (item.path and Path(item.path).is_file()), MISSING)
            cell.setToolTip(item.title or item.url)
            self.model.appendRow(cell)
        self.count.setText(
            strings.UI_LIB_COUNT.format(shown=len(shown), total=len(self.items))
        )
        self.body.setCurrentIndex(GRID if shown else EMPTY)

    @staticmethod
    def _meta(item: Download) -> str:
        parts = [item.site or ""]
        if item.duration_s:
            parts.append(formatting.clock(item.duration_s))
        if item.size_bytes:
            parts.append(formatting.size(item.size_bytes))
        text_ = " · ".join(p for p in parts if p)
        if not (item.path and Path(item.path).is_file()):
            text_ = strings.UI_LIB_MISSING
        return text_

    # --- acciones

    def current_id(self) -> str | None:
        index = self.list.currentIndex()
        return index.data(ID) if index.isValid() else None

    def _play(self, index: QModelIndex) -> None:
        if index.isValid():
            self.play.emit(index.data(ID))

    def _menu(self, point: QPoint) -> None:
        index = self.list.indexAt(point)
        if not index.isValid():
            return
        id = index.data(ID)
        menu = QMenu(self)
        menu.addAction(strings.UI_MENU_PLAY, lambda: self.play.emit(id))
        menu.addAction(strings.UI_MENU_OPEN_FOLDER, lambda: self.folder.emit(id))
        menu.addAction(strings.UI_LIB_EDIT_TAGS, lambda: self.edit_tags.emit(id))
        if self.can_recommend:
            menu.addAction(strings.UI_RECO_MENU, lambda: self.recommend.emit(id))
        menu.exec(self.list.viewport().mapToGlobal(point))
