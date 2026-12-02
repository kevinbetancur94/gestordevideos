"""Diálogos propios: registro de una descarga y pegado masivo."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import strings
from ui.fonts import text
from ui.metrics import Metrics


def button(label: str) -> QPushButton:
    made = QPushButton(label)
    made.setCursor(Qt.CursorShape.PointingHandCursor)
    made.setAutoDefault(False)
    return made


class LogDialog(QDialog):
    """Registro de solo lectura (la API ya lo entrega sin secretos)."""

    def __init__(self, content: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(strings.UI_LOG_TITLE)
        self.resize(Metrics.DIALOG_W, Metrics.DIALOG_H)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setPlainText(content or strings.UI_LOG_EMPTY)
        self.view.setFont(text(Metrics.FONT_CAPTION))
        self.view.moveCursor(QTextCursor.MoveOperation.End)  # el fallo va al final
        self.copy = button(strings.UI_COPY)
        self.export = button(strings.UI_EXPORT)
        self.close_button = button(strings.UI_CLOSE)
        row = QHBoxLayout()
        row.addWidget(self.copy)
        row.addWidget(self.export)
        row.addStretch()
        row.addWidget(self.close_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.view, 1)
        layout.addLayout(row)
        self.copy.clicked.connect(self._copy)
        self.export.clicked.connect(self._export)
        self.close_button.clicked.connect(self.reject)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.view.toPlainText())

    def _export(self) -> None:
        name, _ = QFileDialog.getSaveFileName(
            self, strings.UI_EXPORT, strings.UI_LOG_FILE
        )
        if name:
            self.save(Path(name))

    def save(self, path: Path) -> None:
        try:
            path.write_text(self.view.toPlainText(), encoding="utf-8")
        except OSError as error:
            self.setWindowTitle(strings.UI_TOAST_ERROR.format(reason=error.strerror))


class BulkDialog(QDialog):
    """URLs detectadas, con las repetidas marcadas, antes de encolarlas."""

    def __init__(
        self, links: list[str], known: set[str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(strings.UI_BULK_TITLE)
        self.resize(Metrics.DIALOG_W, Metrics.DIALOG_H)
        repeated = sum(link in known for link in links)
        self.summary = QLabel(
            strings.UI_BULK_SUMMARY.format(count=len(links), repeated=repeated)
        )
        self.items = QListWidget()
        self.items.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        for link in links:
            mark = strings.UI_BULK_KNOWN if link in known else "{url}"
            self.items.addItem(mark.format(url=link))
        self.cancel = button(strings.UI_CANCEL)
        self.accept_button = button(strings.UI_BULK_ACCEPT)
        self.accept_button.setProperty("role", "primary")
        self.accept_button.setDefault(True)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.cancel)
        row.addWidget(self.accept_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.items, 1)
        layout.addLayout(row)
        self.cancel.clicked.connect(self.reject)
        self.accept_button.clicked.connect(self.accept)
