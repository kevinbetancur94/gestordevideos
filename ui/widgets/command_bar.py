"""Barra de comando de la vista Descargas (anexo §8).

Campo grande y botón «Analizar». Acepta una o varias URLs pegadas, arrastradas
o leídas de un .txt. Con una sola URL avisa con `analyze`; con varias, con
`bulk`, para que la vista abra el diálogo de pegado masivo. Marca en ámbar lo
que no parece una URL.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
)
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QWidget

import strings
from ui.fonts import text
from ui.metrics import Metrics
from ui.urls import extract_urls, looks_valid, read_urls_file


class CommandField(QLineEdit):
    """Campo que reparte varias URLs en vez de insertarlas juntas."""

    many = Signal(list)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.matches(QKeySequence.StandardKey.Paste):
            raw = QGuiApplication.clipboard().text()
            urls = extract_urls(raw)
            if len(urls) > 1:
                self.many.emit(urls)
                return
            if len(urls) == 1 and raw.strip() != urls[0]:
                self.setText(urls[0])
                return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime = event.mimeData()
        if mime.hasText() or mime.hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        urls: list[str] = []
        for url in mime.urls():
            if url.isLocalFile():
                urls += read_urls_file(url.toLocalFile())
            else:
                urls += extract_urls(url.toString())
        urls += extract_urls(mime.text()) if not urls else []
        urls = list(dict.fromkeys(urls))
        event.acceptProposedAction()
        if len(urls) > 1:
            self.many.emit(urls)
        elif urls:
            self.setText(urls[0])
            self.setFocus()
        elif mime.hasText():
            self.setText(" ".join(mime.text().split()))  # se verá marcado en ámbar


class CommandBar(QWidget):
    """Campo, validación en línea y botón de analizar."""

    analyze = Signal(str)  # una URL
    bulk = Signal(list)  # varias URLs

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.field = CommandField()
        self.field.setPlaceholderText(strings.UI_COMMAND_PLACEHOLDER)
        self.field.setFont(text(Metrics.FONT_BODY))
        self.field.setFixedHeight(Metrics.COMMAND_H)
        self.field.setAccessibleName(strings.UI_COMMAND_NAME)
        self.button = QPushButton(strings.UI_ANALYZE)
        self.button.setProperty("role", "primary")
        self.button.setFont(text(Metrics.FONT_STRONG, QFont.Weight.DemiBold))
        self.button.setFixedSize(Metrics.COMMAND_BUTTON_W, Metrics.COMMAND_H)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setAccessibleName(strings.UI_ANALYZE)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Metrics.S)
        layout.addWidget(self.field, 1)
        layout.addWidget(self.button)
        self.field.textChanged.connect(self._validate)
        self.field.returnPressed.connect(self.submit)
        self.button.clicked.connect(self.submit)
        self.field.many.connect(self.bulk)

    def focus_field(self) -> None:
        """Ctrl+L: foco y todo seleccionado."""
        self.field.setFocus()
        self.field.selectAll()

    def submit(self) -> None:
        """Una URL se analiza; varias van al pegado masivo; lo demás se marca."""
        urls = extract_urls(self.field.text())
        if not urls or not looks_valid(self.field.text()):
            self._mark(bool(self.field.text().strip()))
            return
        self.field.clear()
        if len(urls) == 1:
            self.analyze.emit(urls[0])
        else:
            self.bulk.emit(urls)

    def _validate(self, value: str) -> None:
        self._mark(not looks_valid(value))

    def _mark(self, invalid: bool) -> None:
        if self.field.property("invalid") == invalid:
            return
        self.field.setProperty("invalid", invalid)
        style = self.field.style()
        style.unpolish(self.field)
        style.polish(self.field)
