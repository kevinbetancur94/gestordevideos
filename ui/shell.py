"""Ventana principal: barra lateral, cuatro vistas y barra de estado."""

from PySide6.QtCore import QByteArray, QEvent, QSettings
from PySide6.QtGui import QCloseEvent, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import strings
from ui import qss, theme
from ui.anim import AnimationClock
from ui.fonts import ASSETS, text
from ui.metrics import Metrics
from ui.state import DownloadListModel
from ui.urls import extract_urls
from ui.views.capture import CaptureView
from ui.views.downloads import DownloadsView
from ui.views.history import HistoryView
from ui.views.settings import SettingsView
from ui.widgets.sidebar import Sidebar
from ui.widgets.status_bar import StatusBar
from ui.widgets.toast import Toasts

GEOMETRY = "ventana/geometria"


def apply_theme() -> None:
    """Reaplica la hoja de estilos del tema activo a toda la aplicación."""
    app = QApplication.instance()
    if isinstance(app, QApplication):
        app.setStyleSheet(qss.build(theme.active))


def setup(app: QApplication) -> None:
    """Estilo base, fuente y tema; los cambios de tema se aplican solos."""
    app.setStyle("Fusion")
    app.setFont(text(Metrics.FONT_BODY))
    if not app.property("temaConectado"):  # una sola vez, aunque se repita
        theme.bus.changed.connect(apply_theme)
        app.setProperty("temaConectado", True)
    apply_theme()


class Shell(QMainWindow):
    """Marco nativo; recuerda tamaño y posición."""

    def __init__(self, store: QSettings) -> None:
        super().__init__()
        self.store = store
        self.clock = AnimationClock(self)
        self.setWindowTitle(strings.UI_WINDOW_TITLE)
        self.setWindowIcon(QIcon(str(ASSETS / "app-icon-neutral.svg")))
        self.setMinimumSize(Metrics.MIN_W, Metrics.MIN_H)

        self.model = DownloadListModel(self)
        self.sidebar = Sidebar()
        self.views = QStackedWidget()
        self.downloads = DownloadsView(self.model, self.clock)
        for view in (self.downloads, CaptureView(), HistoryView(), SettingsView()):
            self.views.addWidget(view)
        self.status = StatusBar()

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.sidebar)
        row.addWidget(self.views, 1)
        root = QWidget()
        column = QVBoxLayout(root)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(row, 1)
        column.addWidget(self.status)
        self.setCentralWidget(root)
        self.toasts = Toasts(self)

        self.sidebar.selected.connect(self.views.setCurrentIndex)
        keys = [(f"Ctrl+{n}", n - 1) for n in range(1, 5)] + [("Ctrl+,", 3)]
        for sequence, index in keys:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(lambda index=index: self.sidebar.select(index))

        paste = QShortcut(QKeySequence("Ctrl+V"), self)
        paste.activated.connect(self._paste)

        self.resize(Metrics.MIN_W, Metrics.MIN_H)
        saved = store.value(GEOMETRY)
        if isinstance(saved, QByteArray):
            self.restoreGeometry(saved)

    def _paste(self) -> None:
        """Fuera de un campo de texto, pega y analiza (anexo §8).

        Con varias URLs solo pega: enviarlas las descargaría sin preguntar.
        """
        self.sidebar.select(0)
        field = self.downloads.bar.field
        field.setFocus()
        field.clear()
        field.paste()
        if len(extract_urls(field.text())) == 1:
            self.downloads.bar.submit()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self.clock.set_paused(self.isMinimized())

    def closeEvent(self, event: QCloseEvent) -> None:
        self.store.setValue(GEOMETRY, self.saveGeometry())
        super().closeEvent(event)
