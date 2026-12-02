"""Icono de bandeja neutro (anexo §7 y §13): Mostrar / Pausar todo / Salir.

El texto del icono nunca lleva sitios ni títulos de video.
"""

from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

import strings

NOTIFY_MS = 5000


class Tray(QObject):
    """Envuelve `QSystemTrayIcon`; solo avisa de lo que pide el usuario."""

    show_requested = Signal()
    pause_all = Signal()
    quit_requested = Signal()

    def __init__(self, icon: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.available = QSystemTrayIcon.isSystemTrayAvailable()
        self.icon = QSystemTrayIcon(QIcon(str(icon)), self)
        self.icon.setToolTip(strings.UI_WINDOW_TITLE)
        self.menu = QMenu()
        for label, signal in (
            (strings.UI_TRAY_SHOW, self.show_requested),
            (strings.UI_TRAY_PAUSE, self.pause_all),
            (strings.UI_TRAY_QUIT, self.quit_requested),
        ):
            self.menu.addAction(label).triggered.connect(signal)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)

    def set_visible(self, visible: bool) -> None:
        """Muestra el icono solo cuando hay bandeja en este escritorio."""
        if self.available:
            self.icon.setVisible(visible)

    def notify(self, message: str) -> None:
        """Aviso del sistema; el título es siempre el nombre neutro de la app."""
        if self.available and self.icon.isVisible():
            self.icon.showMessage(
                strings.UI_WINDOW_TITLE,
                message,
                QSystemTrayIcon.MessageIcon.NoIcon,
                NOTIFY_MS,
            )

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_requested.emit()
