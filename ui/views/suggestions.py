"""Vista Sugerencias: parecidos a lo último descargado y atajos del historial.

Solo muestra y avisa: qué hay lo decide la API, y qué hace «Descargar» lo decide
quien escuche `download`.
"""

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtGui import QFont, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Suggestion
from ui import formatting
from ui.fonts import mono, text
from ui.metrics import Metrics
from ui.thumbs import loader
from ui.widgets.empty_state import EmptyState
from ui.widgets.for_you import ForYouPanel
from ui.widgets.thumb_delegate import ThumbDelegate

ROW_H = 56
WIDTHS = (84, 520, 110)  # el botón ocupa lo que sobra
ID_ROLE = Qt.ItemDataRole.UserRole + 1
TABLE, EMPTY = 0, 1


class SuggestionsView(QWidget):
    """Lista de sugerencias con un botón de descarga por fila."""

    refresh = Signal()
    download = Signal(str)  # id de la sugerencia
    recommend = Signal(str)  # enlace a recomendar a los otros PCs

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = QStandardItemModel(0, 3, self)
        self.buttons: dict[str, QPushButton] = {}

        title = QLabel(strings.UI_SUGGEST_TITLE)
        title.setFont(text(Metrics.FONT_H2, QFont.Weight.DemiBold))
        hint = QLabel(strings.UI_SUGGEST_HINT)
        hint.setProperty("role", "secondary")
        self.button = QPushButton(strings.UI_SUGGEST_REFRESH)
        self.button.setProperty("role", "primary")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self.refresh)
        self.home = ForYouPanel()
        self.tastes_button = QPushButton(strings.UI_TASTE_BUTTON)
        self.tastes_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.others = QLabel()
        self.others.setWordWrap(True)
        self.others.setProperty("role", "secondary")
        self.others.setVisible(False)  # solo en el PC principal con sincronización
        self.status = QLabel()
        self.status.setProperty("role", "secondary")
        self.status.setFont(mono(Metrics.FONT_CAPTION))
        self.status.setWordWrap(True)
        privacy = QLabel(strings.UI_SUGGEST_PRIVACY)
        privacy.setProperty("role", "secondary")
        privacy.setFont(text(Metrics.FONT_CAPTION))

        self.reco_field = QLineEdit()
        self.reco_field.setPlaceholderText(strings.UI_RECO_FIELD)
        self.reco_field.setAccessibleName(strings.UI_RECO_FIELD)
        self.reco_button = QPushButton(strings.UI_RECO_BUTTON)
        self.reco_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reco_bar = QWidget()
        bar = QHBoxLayout(self.reco_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.reco_field, 1)
        bar.addWidget(self.reco_button)
        self.reco_bar.setVisible(False)  # solo en el PC principal con sincronización
        self.reco_field.returnPressed.connect(self._send_reco)
        self.reco_button.clicked.connect(self._send_reco)

        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAccessibleName(strings.UI_SUGGEST_TABLE_NAME)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(True)
        self.table.horizontalHeader().hide()
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(ROW_H)
        self.table.setItemDelegateForColumn(0, ThumbDelegate(self.table))
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive
        )
        for column, width in enumerate(WIDTHS):
            self.table.setColumnWidth(column, width)
        loader.ready.connect(lambda _: self.table.viewport().update())
        loader.cleared.connect(self.table.viewport().update)

        self.empty = EmptyState(
            "lightbulb", strings.UI_EMPTY_SUGGEST, strings.UI_EMPTY_SUGGEST_HINT
        )
        self.body = QStackedWidget()
        self.body.addWidget(self.table)
        self.body.addWidget(self.empty)
        self.body.setCurrentIndex(EMPTY)

        head = QHBoxLayout()
        names = QVBoxLayout()
        names.setSpacing(Metrics.XS)
        names.addWidget(title)
        names.addWidget(hint)
        head.addLayout(names, 1)
        head.addWidget(self.tastes_button, 0, Qt.AlignmentFlag.AlignTop)
        head.addWidget(self.button, 0, Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.L, Metrics.L, Metrics.L, Metrics.M)
        layout.setSpacing(Metrics.M)
        layout.addLayout(head)
        layout.addWidget(self.home)
        layout.addWidget(self.reco_bar)
        layout.addWidget(self.others)
        layout.addWidget(self.status)
        layout.addWidget(self.body, 1)
        layout.addWidget(privacy)

    def _send_reco(self) -> None:
        link = self.reco_field.text().strip()
        if link:
            self.recommend.emit(link)

    def set_busy(self, busy: bool) -> None:
        """Mientras busca no se puede pedir otra búsqueda."""
        self.button.setEnabled(not busy)
        if busy:
            self.status.setText(strings.UI_SUGGEST_BUSY)

    def show_list(self, items: list[Suggestion], status: str) -> None:
        """Reemplaza la lista; `status` es la línea de última búsqueda o de error."""
        self.model.removeRows(0, self.model.rowCount())
        self.buttons.clear()
        self.status.setText(status)
        for row, item in enumerate(items):
            thumb = QStandardItem()
            thumb.setData(item.thumbnail_url, Qt.ItemDataRole.UserRole)
            second = item.reason
            if item.duration_s:
                second = f"{second} · {formatting.clock(item.duration_s)}"
            label = QStandardItem(f"{item.title}\n{second}")
            label.setToolTip(item.url)
            label.setData(item.id, ID_ROLE)
            self.model.appendRow([thumb, label, QStandardItem()])
            self._add_button(row, item)
        self.body.setCurrentIndex(TABLE if items else EMPTY)

    def _add_button(self, row: int, item: Suggestion) -> None:
        button = QPushButton(strings.UI_SUGGEST_DOWNLOAD)
        button.setProperty("role", "action")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(
            strings.UI_SUGGEST_BUTTON_NAME.format(title=item.title)
        )
        button.clicked.connect(lambda _=False, id=item.id: self.download.emit(id))
        self.table.setIndexWidget(self.model.index(row, 2), button)
        self.buttons[item.id] = button

    def mark_queued(self, id: str) -> None:
        button = self.buttons.get(id)
        if button is not None:
            button.setText(strings.UI_SUGGEST_QUEUED)
            button.setEnabled(False)

    def row_of(self, id: str) -> QModelIndex:
        for row in range(self.model.rowCount()):
            if self.model.item(row, 1).data(ID_ROLE) == id:
                return self.model.index(row, 1)
        return QModelIndex()
