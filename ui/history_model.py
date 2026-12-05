"""Modelo de tabla del historial: las filas vienen ya filtradas y ordenadas.

El orden y los filtros los hace la API; el modelo solo muestra lo recibido.
"""

from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)
from PySide6.QtGui import QColor

import strings
from core.api_schema import Download
from core.contracts import JobState
from ui import formatting, theme
from ui.fonts import mono
from ui.metrics import Metrics
from ui.widgets.status_pill import label_of

COLUMNS = (
    ("thumbnail", ""),
    ("title", strings.UI_HISTORY_COL_TITLE),
    ("site", strings.UI_HISTORY_COL_SITE),
    ("state", strings.UI_HISTORY_COL_STATE),
    ("size_bytes", strings.UI_HISTORY_COL_SIZE),
    ("duration_s", strings.UI_HISTORY_COL_DURATION),
    ("created_at", strings.UI_HISTORY_COL_DATE),
    ("device", strings.UI_HISTORY_COL_PC),
    ("path", strings.UI_HISTORY_COL_PATH),
)
SORTABLE = {"title", "site", "size_bytes", "duration_s", "created_at"}
NUMERIC = {"size_bytes", "duration_s", "created_at"}
DASH = strings.UI_STATUS_UNKNOWN
_ROOT = QModelIndex()


def cell(download: Download, key: str) -> str:
    """Texto de una celda."""
    if key == "thumbnail":
        return ""
    if key == "title":
        return download.title or download.url
    if key == "state":
        return label_of(download.state, live=download.is_live)
    if key == "size_bytes":
        return formatting.size(download.size_bytes) if download.size_bytes else DASH
    if key == "duration_s":
        return formatting.clock(download.duration_s) if download.duration_s else DASH
    if key == "created_at":
        return download.created_at.astimezone().strftime(strings.UI_DATE_FORMAT)
    return str(getattr(download, key) or DASH)


class HistoryModel(QAbstractTableModel):
    """Filas del historial; se rellena por páginas."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.items: list[Download] = []
        self.total = 0

    def reset(self, items: list[Download], total: int) -> None:
        self.beginResetModel()
        self.items, self.total = list(items), total
        self.endResetModel()

    def append(self, items: list[Download], total: int) -> None:
        """Siguiente página."""
        self.total = total
        if not items:
            return
        first = len(self.items)
        self.beginInsertRows(QModelIndex(), first, first + len(items) - 1)
        self.items.extend(items)
        self.endInsertRows()

    def remove(self, id: str) -> None:
        for row, item in enumerate(self.items):
            if item.id == id:
                self.beginRemoveRows(QModelIndex(), row, row)
                del self.items[row]
                self.endRemoveRows()
                self.total = max(0, self.total - 1)
                return

    def download_at(self, row: int) -> Download | None:
        return self.items[row] if 0 <= row < len(self.items) else None

    def has_more(self) -> bool:
        return len(self.items) < self.total

    # --- interfaz de Qt

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = _ROOT) -> int:
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = _ROOT) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        horizontal = orientation == Qt.Orientation.Horizontal
        if horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section][1]
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if not index.isValid():
            return None
        download = self.items[index.row()]
        key = COLUMNS[index.column()][0]
        if role == Qt.ItemDataRole.DisplayRole:
            return cell(download, key)
        if role == Qt.ItemDataRole.UserRole and key == "thumbnail":
            return download.thumbnail_url
        if role == Qt.ItemDataRole.ToolTipRole:
            return download.path or download.url if key in ("title", "path") else None
        if role == Qt.ItemDataRole.FontRole and key in NUMERIC:
            return mono(Metrics.FONT_CAPTION)
        if role == Qt.ItemDataRole.TextAlignmentRole and key in NUMERIC:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ForegroundRole and key == "state":
            palette = theme.active
            if download.state is JobState.FAILED:
                return QColor(palette.warning)
            if download.state is JobState.COMPLETED:
                return QColor(palette.success)
        return None
