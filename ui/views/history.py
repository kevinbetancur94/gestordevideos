"""Vista Historial: archivo completo con búsqueda, filtros y detalle (anexo §11).

Solo muestra y avisa: qué filas hay lo decide la API según `query()`, y qué hace
cada acción lo decide quien escuche las señales.
"""

from dataclasses import dataclass

from PySide6.QtCore import QPoint, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Download
from core.contracts import ErrorCode, JobState
from ui.fonts import mono, text
from ui.history_model import COLUMNS, NUMERIC, SORTABLE, HistoryModel
from ui.metrics import Metrics
from ui.thumbs import loader
from ui.widgets.empty_state import EmptyState
from ui.widgets.error_actions import ErrorActions
from ui.widgets.thumb_delegate import ThumbDelegate

DEBOUNCE_MS = 300
ROW_H = 48
WIDTHS = (84, 300, 120, 100, 90, 80, 140, 110)  # la ruta ocupa lo que sobra
STATES = (JobState.COMPLETED, JobState.FAILED, JobState.CANCELED)
PLAYABLE_STATE = JobState.COMPLETED
REMOTE_MARK = ":"  # el id de una descarga de otro PC lleva «PC:id»


@dataclass(frozen=True)
class Query:
    """Lo que se pide a la API."""

    q: str = ""
    state: JobState | None = None
    site: str | None = None
    sort: str = "-created_at"
    device: str | None = None


class HistoryView(QWidget):
    """Tabla del historial con panel de detalle."""

    query_changed = Signal()
    more = Signal()  # hace falta la siguiente página
    action = Signal(str, str)  # id y valor de `Action`
    open_folder = Signal(str)
    play = Signal(str)
    redownload = Signal(str)
    copy_url = Signal(str)
    delete = Signal(str, bool)  # id y si se borra también el archivo
    clear = Signal(bool)  # True: solo fallidas; False: todo el historial

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = HistoryModel(self)
        self.sort = "-created_at"
        self.search = QLineEdit()
        self.search.setPlaceholderText(strings.UI_HISTORY_SEARCH)
        self.search.setAccessibleName(strings.UI_HISTORY_SEARCH_NAME)
        self.search.setClearButtonEnabled(True)
        self.states = QComboBox()
        self.states.setAccessibleName(strings.UI_HISTORY_STATE_NAME)
        self.states.addItem(strings.UI_HISTORY_ALL_STATES, None)
        for state in STATES:
            self.states.addItem(_state_label(state), state)
        self.sites = QComboBox()
        self.sites.setAccessibleName(strings.UI_HISTORY_SITE_NAME)
        self.sites.addItem(strings.UI_HISTORY_ALL_SITES, None)
        self.devices = QComboBox()
        self.devices.setAccessibleName(strings.UI_HISTORY_PC_NAME)
        self.devices.addItem(strings.UI_HISTORY_ALL_PCS, None)
        self.devices.hide()  # solo en el PC principal con historial compartido
        self.clear_failed = QPushButton(strings.UI_HISTORY_CLEAR_FAILED)
        self.clear_all = QPushButton(strings.UI_HISTORY_CLEAR_ALL)
        for button in (self.clear_failed, self.clear_all):
            button.setProperty("role", "action")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_failed.clicked.connect(lambda: self.clear.emit(True))
        self.clear_all.clicked.connect(lambda: self.clear.emit(False))
        self.count = QLabel()
        self.count.setProperty("role", "secondary")
        self.count.setFont(mono(Metrics.FONT_CAPTION))

        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAccessibleName(strings.UI_HISTORY_TABLE_NAME)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(ROW_H)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.setItemDelegateForColumn(0, ThumbDelegate(self.table))
        self.table.setMouseTracking(True)
        loader.ready.connect(self._thumb_arrived)
        loader.cleared.connect(self.table.viewport().update)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(_column("created_at"), Qt.SortOrder.DescendingOrder)
        header.setSectionsClickable(True)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for column, width in enumerate(WIDTHS):
            self.table.setColumnWidth(column, width)

        self.detail = QWidget()
        self.detail.setObjectName("historyDetail")
        self.detail_title = QLabel()
        self.detail_title.setFont(text(Metrics.FONT_STRONG))
        self.detail_error = QLabel()
        self.detail_error.setWordWrap(True)
        self.detail_error.setProperty("role", "secondary")
        self.errors = ErrorActions()
        box = QVBoxLayout(self.detail)
        box.setContentsMargins(Metrics.L, Metrics.M, Metrics.L, Metrics.M)
        box.setSpacing(Metrics.S)
        for widget in (self.detail_title, self.detail_error, self.errors):
            box.addWidget(widget)
        self.detail.hide()

        self.empty = EmptyState(
            "history", strings.UI_EMPTY_HISTORY, strings.UI_EMPTY_HISTORY_HINT
        )
        self.no_match = EmptyState(
            "history", strings.UI_HISTORY_NO_MATCH, strings.UI_HISTORY_NO_MATCH_HINT
        )

        tools = QHBoxLayout()
        tools.setSpacing(Metrics.M)
        tools.addWidget(self.search, 1)
        tools.addWidget(self.states)
        tools.addWidget(self.sites)
        tools.addWidget(self.devices)
        tools.addWidget(self.count)
        tools.addWidget(self.clear_failed)
        tools.addWidget(self.clear_all)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.XL, Metrics.L, Metrics.XL, Metrics.L)
        layout.setSpacing(Metrics.M)
        layout.addLayout(tools)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.detail)
        layout.addWidget(self.empty, 1)
        layout.addWidget(self.no_match, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DEBOUNCE_MS)
        self._timer.timeout.connect(self.query_changed)
        self.search.textChanged.connect(lambda _: self._timer.start())
        self.states.currentIndexChanged.connect(lambda _: self.query_changed.emit())
        self.sites.currentIndexChanged.connect(lambda _: self.query_changed.emit())
        self.devices.currentIndexChanged.connect(lambda _: self.query_changed.emit())
        self.table.setColumnHidden(_column("device"), True)
        header.sectionClicked.connect(self._sort_by)
        self.table.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.table.selectionModel().selectionChanged.connect(self._selected)
        self.table.customContextMenuRequested.connect(self._menu)
        self.errors.triggered.connect(self._error_action)
        self.refresh()

    @Slot(str)
    def _thumb_arrived(self, _url: str) -> None:
        """Método y no lambda: se desconecta solo al destruirse la vista."""
        self.table.viewport().update()

    def query(self) -> Query:
        wanted, site = self.states.currentData(), self.sites.currentData()
        state = JobState(wanted) if wanted else None  # Qt guarda el valor como str
        device = self.devices.currentData()
        return Query(self.search.text().strip(), state, site, self.sort, device)

    def set_multi_pc(self, on: bool) -> None:
        """Columna y filtro de PC: solo cuando este PC junta los historiales."""
        self.table.setColumnHidden(_column("device"), not on)
        self.devices.setVisible(on)
        if not on and self.devices.currentIndex() != 0:
            self.devices.setCurrentIndex(0)

    # --- datos

    def show_page(self, items: list[Download], total: int, first: bool) -> None:
        """Primera página (sustituye) o siguientes (añaden)."""
        if first:
            self.model.reset(items, total)
        else:
            self.model.append(items, total)
        self._learn_sites(items)
        self._learn_devices(items)
        self.refresh()

    def remove(self, id: str) -> None:
        self.model.remove(id)
        self.refresh()

    def refresh(self) -> None:
        """Contador, estado vacío y detalle al día."""
        rows, total = self.model.rowCount(), self.model.total
        self.count.setText(strings.UI_HISTORY_COUNT.format(shown=rows, total=total))
        filtered = self.query() != Query(sort=self.sort)
        self.table.setVisible(rows > 0)
        self.empty.setVisible(rows == 0 and not filtered)
        self.no_match.setVisible(rows == 0 and filtered)
        if rows == 0:
            self.detail.hide()

    def _learn_sites(self, items: list[Download]) -> None:
        known = {self.sites.itemText(i) for i in range(self.sites.count())}
        for name in sorted({d.site for d in items if d.site} - known):
            self.sites.blockSignals(True)  # añadir una opción no cambia la consulta
            self.sites.addItem(name, name)
            self.sites.blockSignals(False)

    def _learn_devices(self, items: list[Download]) -> None:
        known = {self.devices.itemText(i) for i in range(self.devices.count())}
        for name in sorted({d.device for d in items if d.device} - known):
            self.devices.blockSignals(True)
            self.devices.addItem(name, name)
            self.devices.blockSignals(False)

    # --- interacción

    def _sort_by(self, column: int) -> None:
        key = COLUMNS[column][0]
        if key not in SORTABLE:
            return
        if self.sort.removeprefix("-") == key:  # misma columna: invierte
            descending = not self.sort.startswith("-")
        else:  # primera vez: lo reciente y lo grande primero
            descending = key in NUMERIC
        self.sort = f"-{key}" if descending else key
        order = (
            Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        )
        self.table.horizontalHeader().setSortIndicator(column, order)
        self.query_changed.emit()

    def _scrolled(self, value: int) -> None:
        bar = self.table.verticalScrollBar()
        if self.model.has_more() and value >= bar.maximum() - 5 * Metrics.ROW_TITLE:
            self.more.emit()

    def current(self) -> Download | None:
        index = self.table.currentIndex()
        return self.model.download_at(index.row()) if index.isValid() else None

    def _selected(self) -> None:
        download = self.current()
        self.detail.setVisible(download is not None)
        if download is None:
            return
        self.detail_title.setText(download.title or download.url)
        failed = download.state is JobState.FAILED
        code = download.error.code if download.error else ErrorCode.UNKNOWN
        message = strings.UI_ERRORS[code] if failed else strings.UI_HISTORY_NO_ERROR
        self.detail_error.setText(message)
        local = REMOTE_MARK not in download.id
        self.errors.setVisible(failed and local)
        self.errors.set_code(code if failed and local else None)

    def _error_action(self, value: str) -> None:
        download = self.current()
        if download is not None:
            self.action.emit(download.id, value)

    def _menu(self, point: QPoint) -> None:
        index = self.table.indexAt(point)
        download = self.model.download_at(index.row()) if index.isValid() else None
        if download is None:
            return
        self.table.selectRow(index.row())
        menu = QMenu(self)
        id = download.id
        done = download.state is PLAYABLE_STATE and REMOTE_MARK not in id
        entries = [
            (strings.UI_MENU_OPEN_FOLDER, done, lambda: self.open_folder.emit(id)),
            (strings.UI_MENU_PLAY, done, lambda: self.play.emit(id)),
            (strings.UI_MENU_REDOWNLOAD, True, lambda: self.redownload.emit(id)),
            (strings.UI_MENU_COPY_URL, True, lambda: self.copy_url.emit(id)),
            (strings.UI_MENU_DELETE, True, lambda: self.delete.emit(id, False)),
            (strings.UI_MENU_DELETE_FILE, done, lambda: self.delete.emit(id, True)),
        ]
        for label, enabled, call in entries:
            item = menu.addAction(label)
            item.setEnabled(enabled)
            item.triggered.connect(call)
        menu.popup(self.table.viewport().mapToGlobal(point))
        self.menu = menu  # la prueba lo inspecciona


def _column(key: str) -> int:
    return [name for name, _ in COLUMNS].index(key)


def _state_label(state: JobState) -> str:
    return {
        JobState.COMPLETED: strings.UI_STATE_COMPLETED,
        JobState.FAILED: strings.UI_STATE_FAILED,
        JobState.CANCELED: strings.UI_STATE_CANCELED,
    }[state]
