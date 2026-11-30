"""Lo que necesita preguntar o abrir fuera de la ventana. Sustituible en pruebas."""

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

import strings


class Dialogs:
    """Diálogos nativos y apertura de archivos."""

    def __init__(self, parent: QWidget) -> None:
        self.parent = parent

    def confirm_cancel(self, title: str) -> bool:
        box = QMessageBox(self.parent)
        box.setTextFormat(box.textFormat().PlainText)
        box.setWindowTitle(strings.UI_CONFIRM_TITLE)
        box.setText(strings.UI_CONFIRM_CANCEL.format(title=title))
        yes = QMessageBox.StandardButton.Yes
        box.setStandardButtons(yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == yes

    def pick_cookies(self) -> str | None:
        """Contenido del cookies.txt elegido, o `None`."""
        name, _ = QFileDialog.getOpenFileName(self.parent, strings.UI_PICK_COOKIES)
        if not name:
            return None
        return Path(name).read_text(encoding="utf-8", errors="replace")

    def inform(self, message: str) -> None:
        QMessageBox.information(self.parent, strings.UI_INSTRUCTIONS_TITLE, message)

    def open_local(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
