"""Vista Biblioteca: lo descargado como tarjetas, con búsqueda y etiquetas.

Solo muestra; qué hacen «Reproducir», «Mostrar carpeta» y «Etiquetas» lo decide
`LibraryController`.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QModelIndex, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QFont, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMenu,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Download
from ui import formatting
from ui.fonts import text
from ui.metrics import Metrics
from ui.widgets.chips import ChipBar
from ui.widgets.empty_state import EmptyState
from ui.widgets.library_delegate import (
    BADGE,
    CARD,
    CARD_LARGE,
    DURATION,
    ID,
    META,
    MISSING,
    TAGS,
    THUMB_URL,
    LibraryDelegate,
)

GRID, EMPTY = 0, 1
RECENT_DAYS = 7


class LibraryView(QWidget):
    """Tarjetas filtrables por texto y etiqueta."""

    play = Signal(str)
    folder = Signal(str)
    edit_tags = Signal(str)
    recommend = Signal(str)
    open_link = Signal(str)
    react = Signal(str, str)  # id y «hot» o «cold»
    copy_link = Signal(str)
    delete = Signal(str)
    subtitles = Signal(str)
    cancel_subtitles = Signal()
    refresh = Signal()
    view_mode_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.items: list[Download] = []
        self.can_recommend = False
        self.tags: dict[str, list[str]] = {}
        self.model = QStandardItemModel(self)

        title = QLabel(strings.UI_LIB_TITLE)
        title.setProperty("role", "page-title")
        title.setFont(text(Metrics.FONT_H2, QFont.Weight.DemiBold))
        self.search = QLineEdit()
        self.search.setPlaceholderText(strings.UI_LIB_SEARCH)
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(strings.UI_LIB_SEARCH)
        self.site_filter = QComboBox()
        self.site_filter.setAccessibleName(strings.UI_LIB_SITE_ALL)
        self.site_filter.addItem(strings.UI_LIB_SITE_ALL, "")
        self.site_filter.setVisible(False)
        self.sort_box = QComboBox()
        self.sort_box.setAccessibleName(strings.UI_FILTER_SORT)
        for label, key in (
            (strings.UI_LIB_SORT_RECENT, "recent"),
            (strings.UI_LIB_SORT_LONG, "long"),
            (strings.UI_LIB_SORT_SHORT, "short"),
            (strings.UI_LIB_SORT_BIG, "big"),
        ):
            self.sort_box.addItem(label, key)
        self.view_box = QComboBox()
        self.view_box.setAccessibleName(strings.UI_LIB_VIEW)
        for label, key in (
            (strings.UI_LIB_VIEW_GRID, "grid"),
            (strings.UI_LIB_VIEW_LARGE, "large"),
            (strings.UI_LIB_VIEW_LIST, "list"),
        ):
            self.view_box.addItem(label, key)
        self.chips = ChipBar()
        self.count = QLabel()
        self.count.setProperty("role", "secondary")

        self.list = QListView()
        self.list.setObjectName("libraryList")
        self.list.setModel(self.model)
        self.list.setAccessibleName(strings.UI_LIB_LIST_NAME)
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setUniformItemSizes(True)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.verticalScrollBar().setSingleStep(36)
        self.list.setGridSize(CARD)
        self.list.setSpacing(0)
        self.list.setMouseTracking(True)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.delegate = LibraryDelegate(self.list)
        self.list.setItemDelegate(self.delegate)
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

        self.sub_panel = QFrame()
        self.sub_panel.setObjectName("card")
        self.sub_panel.setVisible(False)
        self.sub_title = QLabel()
        self.sub_title.setFont(text(Metrics.FONT_BODY, QFont.Weight.DemiBold))
        self.sub_status = QLabel()
        self.sub_status.setProperty("role", "secondary")
        self.sub_bar = QProgressBar()
        self.sub_bar.setRange(0, 100)
        self.sub_bar.setTextVisible(True)
        self.sub_cancel = QPushButton(strings.UI_ACTION_CANCEL)
        self.sub_cancel.clicked.connect(self.cancel_subtitles.emit)
        sub_head = QHBoxLayout()
        sub_head.addWidget(self.sub_title, 1)
        sub_head.addWidget(self.sub_cancel)
        sub_layout = QVBoxLayout(self.sub_panel)
        sub_layout.setContentsMargins(Metrics.M, Metrics.S, Metrics.M, Metrics.S)
        sub_layout.setSpacing(Metrics.XS)
        sub_layout.addLayout(sub_head)
        sub_layout.addWidget(self.sub_status)
        sub_layout.addWidget(self.sub_bar)

        tools = QHBoxLayout()
        tools.addWidget(self.search, 1)
        tools.addWidget(self.site_filter)
        tools.addWidget(self.sort_box)
        tools.addWidget(self.view_box)
        tools.addWidget(self.count)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.L, Metrics.L, Metrics.L, Metrics.M)
        layout.setSpacing(Metrics.M)
        layout.addWidget(title)
        layout.addLayout(tools)
        layout.addWidget(self.chips)
        layout.addWidget(self.sub_panel)
        layout.addWidget(self.body, 1)

        self.search.textChanged.connect(self._rebuild)
        self.site_filter.currentIndexChanged.connect(self._rebuild)
        self.sort_box.currentIndexChanged.connect(self._rebuild)
        self.view_box.currentIndexChanged.connect(self._view_box_changed)
        self.chips.changed.connect(self._rebuild)

    def set_view_mode(self, mode: str) -> None:
        """Cambia entre cuadrícula, iconos grandes y lista compacta."""
        if mode not in ("grid", "large", "list"):
            mode = "grid"
        idx = self.view_box.findData(mode)
        if idx >= 0 and self.view_box.currentIndex() != idx:
            self.view_box.blockSignals(True)
            self.view_box.setCurrentIndex(idx)
            self.view_box.blockSignals(False)
        self.delegate.mode = mode
        if mode == "list":
            self.list.setViewMode(QListView.ViewMode.ListMode)
            self.list.setGridSize(QSize())
            self.list.setSpacing(2)
        else:
            self.list.setViewMode(QListView.ViewMode.IconMode)
            self.list.setGridSize(CARD_LARGE if mode == "large" else CARD)
            self.list.setSpacing(0)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.verticalScrollBar().setSingleStep(36)
        self.list.doItemsLayout()
        self.list.viewport().update()

    def _view_box_changed(self) -> None:
        mode = str(self.view_box.currentData() or "grid")
        self.set_view_mode(mode)
        self.view_mode_changed.emit(mode)

    def show_subtitle_progress(self, title: str, percent: int, message: str) -> None:
        """Muestra o actualiza la barra de progreso del subtitulador."""
        self.sub_title.setText(strings.UI_SUB_BANNER_TITLE.format(title=title))
        self.sub_status.setText(message)
        if percent < 0:
            self.sub_bar.setRange(0, 0)
        else:
            self.sub_bar.setRange(0, 100)
            self.sub_bar.setValue(max(0, min(100, percent)))
        self.sub_panel.setVisible(True)

    def hide_subtitle_progress(self) -> None:
        self.sub_panel.setVisible(False)

    # --- datos

    def set_items(self, items: list[Download], tags: dict[str, list[str]]) -> None:
        """Reemplaza todo; el filtro de etiqueta se conserva si sigue existiendo."""
        self.items, self.tags = items, tags
        self._fill_site_filter()
        self._fill_tag_filter()
        self._rebuild()

    def remove_item(self, id: str) -> None:
        self.items = [d for d in self.items if d.id != id]
        self.tags.pop(id, None)
        self._fill_site_filter()
        self._fill_tag_filter()
        self._rebuild()

    def _fill_site_filter(self) -> None:
        current = str(self.site_filter.currentData() or "")
        sites = sorted({d.site for d in self.items if d.site})
        self.site_filter.blockSignals(True)
        self.site_filter.clear()
        self.site_filter.addItem(strings.UI_LIB_SITE_ALL, "")
        for site in sites:
            self.site_filter.addItem(site, site)
        idx = self.site_filter.findData(current)
        self.site_filter.setCurrentIndex(max(idx, 0))
        self.site_filter.setVisible(len(sites) > 1)
        self.site_filter.blockSignals(False)

    def set_tags(self, id: str, tags: list[str]) -> None:
        if tags:
            self.tags[id] = tags
        else:
            self.tags.pop(id, None)
        self._fill_tag_filter()
        self._rebuild()

    def _fill_tag_filter(self) -> None:
        names = sorted({tag for tags in self.tags.values() for tag in tags})
        self.chips.blockSignals(True)
        self.chips.set_tags(names)
        self.chips.blockSignals(False)

    def _visible(self) -> list[Download]:
        needle = self.search.text().strip().casefold()
        site = str(self.site_filter.currentData() or "")
        order = str(self.sort_box.currentData() or "recent")
        wanted, recent = self.chips.tag, self.chips.recent
        since = datetime.now(UTC) - timedelta(days=RECENT_DAYS)
        shown = []
        for item in self.items:
            if site and (item.site or "") != site:
                continue
            tags = self.tags.get(item.id, [])
            haystack = (
                f"{item.title or ''} {item.site or ''} {' '.join(tags)}".casefold()
            )
            when = item.finished_at or item.created_at
            if (
                needle in haystack
                and (wanted is None or wanted in tags)
                and (not recent or when >= since)
            ):
                shown.append(item)
        if order == "long":
            shown.sort(key=lambda d: d.duration_s or -1.0, reverse=True)
        elif order == "short":
            shown.sort(
                key=lambda d: d.duration_s if d.duration_s is not None else float("inf")
            )
        elif order == "big":
            shown.sort(key=lambda d: d.size_bytes or -1, reverse=True)
        return shown

    def _rebuild(self) -> None:
        shown = self._visible()
        self.model.clear()
        for item in shown:
            cell = QStandardItem(item.title or item.url)
            cell.setData(item.id, ID)
            cell.setData(item.thumbnail_url, THUMB_URL)
            cell.setData(self._meta(item), META)
            cell.setData(
                formatting.clock(item.duration_s) if item.duration_s else "", DURATION
            )
            cell.setData(self.tags.get(item.id, []), TAGS)
            missing = not (item.path and Path(item.path).is_file())
            cell.setData(missing, MISSING)
            cell.setData(
                strings.UI_LIB_SUB_BADGE
                if (not missing and self._has_subtitles(item.path))
                else "",
                BADGE,
            )
            cell.setToolTip(item.title or item.url)
            self.model.appendRow(cell)
        self.count.setText(
            strings.UI_LIB_COUNT.format(shown=len(shown), total=len(self.items))
        )
        self.body.setCurrentIndex(GRID if shown else EMPTY)

    def refresh_badges(self) -> None:
        """Refresca las insignias (p. ej. tras generar subtítulos)."""
        self._rebuild()

    @staticmethod
    def _has_subtitles(path: str | None) -> bool:
        if not path:
            return False
        video = Path(path)
        return (
            video.with_suffix(".es.srt").is_file()
            or video.with_suffix(".srt").is_file()
        )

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
        if not bool(index.data(MISSING)):
            sub_label = (
                strings.UI_LIB_SUBTITLES_REDO
                if index.data(BADGE)
                else strings.UI_LIB_SUBTITLES
            )
            menu.addAction(sub_label, lambda: self.subtitles.emit(id))
        menu.addAction(strings.UI_LIB_EDIT_TAGS, lambda: self.edit_tags.emit(id))
        menu.addAction(strings.UI_LIB_OPEN_LINK, lambda: self.open_link.emit(id))
        menu.addAction(strings.UI_LIB_COPY_LINK, lambda: self.copy_link.emit(id))
        menu.addAction(strings.UI_MENU_HOT, lambda: self.react.emit(id, "hot"))
        menu.addAction(strings.UI_MENU_COLD, lambda: self.react.emit(id, "cold"))
        if self.can_recommend:
            menu.addAction(strings.UI_RECO_MENU, lambda: self.recommend.emit(id))
        menu.addSeparator()
        menu.addAction(strings.UI_LIB_DELETE, lambda: self.delete.emit(id))
        menu.exec(self.list.viewport().mapToGlobal(point))
