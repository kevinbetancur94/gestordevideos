"""Lo que necesita preguntar o abrir fuera de la ventana. Sustituible en pruebas."""

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Tastes
from ui.widgets.sources_dialog import SourcesDialog
from ui.widgets.taste_dialog import TasteDialog
from ui.widgets.text_dialogs import BulkDialog, LogDialog


class Dialogs:
    """Diálogos nativos y apertura de archivos."""

    def __init__(self, parent: QWidget) -> None:
        self.parent = parent

    def confirm_cancel(self, title: str) -> bool:
        box = QMessageBox(self.parent)
        box.setTextFormat(box.textFormat().PlainText)
        box.setWindowTitle(strings.UI_CONFIRM_TITLE)
        box.setText(strings.UI_CONFIRM_CANCEL.format(title=title))
        yes = box.addButton(strings.UI_CONFIRM_YES, QMessageBox.ButtonRole.YesRole)
        no = box.addButton(strings.UI_CONFIRM_NO, QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def confirm_cancel_all(self, count: int) -> bool:
        box = QMessageBox(self.parent)
        box.setTextFormat(box.textFormat().PlainText)
        box.setWindowTitle(strings.UI_CONFIRM_TITLE)
        box.setText(strings.UI_CONFIRM_CANCEL_ALL.format(count=count))
        yes = box.addButton(strings.UI_CONFIRM_YES, QMessageBox.ButtonRole.YesRole)
        no = box.addButton(strings.UI_CONFIRM_NO, QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def confirm_delete(self, title: str, with_file: bool) -> bool:
        box = QMessageBox(self.parent)
        box.setTextFormat(box.textFormat().PlainText)
        box.setWindowTitle(strings.UI_DELETE_TITLE)
        ask = strings.UI_DELETE_FILE if with_file else strings.UI_DELETE_ENTRY
        box.setText(ask.format(title=title))
        yes = box.addButton(strings.UI_DELETE_YES, QMessageBox.ButtonRole.YesRole)
        no = box.addButton(strings.UI_CONFIRM_NO, QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def ask_tags(self, current: list[str]) -> list[str] | None:
        """Etiquetas separadas por comas; `None` si se cancela."""
        answer, ok = QInputDialog.getText(
            self.parent,
            strings.UI_LIB_TAGS_TITLE,
            strings.UI_LIB_TAGS_PROMPT,
            text=", ".join(current),
        )
        return answer.split(",") if ok else None

    def ask_sources(self, current: str) -> str | None:
        """Diálogo visual de fuentes (con modo texto opcional); `None` si se cancela."""
        dialog = SourcesDialog(current, self.parent)
        if dialog.exec() == SourcesDialog.DialogCode.Accepted:
            return dialog.result_text()
        return None

    def show_text(self, title: str, text: str) -> None:
        """Informe largo en un cuadro con desplazamiento."""
        box = QMessageBox(self.parent)
        box.setWindowTitle(title)
        box.setTextFormat(box.textFormat().PlainText)
        box.setText(text)
        box.exec()

    def confirm_disable_sources(self, count: int) -> bool:
        box = QMessageBox(self.parent)
        box.setWindowTitle(strings.UI_SRC_REPORT_TITLE)
        box.setText(strings.UI_SRC_DISABLE_ASK.format(n=count))
        yes = box.addButton(QMessageBox.StandardButton.Yes)
        box.addButton(QMessageBox.StandardButton.No)
        box.exec()
        return box.clickedButton() is yes

    def ask_tastes(self, current: Tastes, can_share: bool) -> Tastes:
        """Siempre devuelve algo: omitir también cuenta como contestado."""
        dialog = TasteDialog(current, can_share, self.parent)
        saved = dialog.exec() == TasteDialog.DialogCode.Accepted
        return dialog.result_tastes(saved)

    def confirm_update(
        self, current: str, latest: str, notes: str, busy: int = 0
    ) -> bool:
        box = QMessageBox(self.parent)
        box.setWindowTitle(strings.UI_UPDATE_TITLE)
        box.setText(strings.UI_UPDATE_ASK.format(latest=latest, current=current))
        box.setTextFormat(box.textFormat().PlainText)
        extra = strings.UI_UPDATE_BUSY.format(n=busy) if busy else ""
        box.setInformativeText("\n\n".join(p for p in (extra, notes) if p))
        yes = box.addButton(strings.UI_UPDATE_YES, QMessageBox.ButtonRole.YesRole)
        later = box.addButton(strings.UI_UPDATE_LATER, QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(yes)
        box.setEscapeButton(later)
        box.exec()
        return box.clickedButton() is yes

    def confirm_clear(self, failed_only: bool) -> bool:
        box = QMessageBox(self.parent)
        box.setWindowTitle(strings.UI_DELETE_TITLE)
        ask = strings.UI_CLEAR_FAILED_ASK if failed_only else strings.UI_CLEAR_ALL_ASK
        box.setText(ask)
        box.setInformativeText(strings.UI_CLEAR_NOTE)
        yes = box.addButton(strings.UI_DELETE_YES, QMessageBox.ButtonRole.YesRole)
        no = box.addButton(strings.UI_CONFIRM_NO, QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def pick_folder(self, current: str) -> str | None:
        name = QFileDialog.getExistingDirectory(
            self.parent, strings.UI_PICK_FOLDER, current
        )
        return name or None

    def ask_text(self, title: str, label: str, current: str = "") -> str | None:
        """Una línea de texto, o `None` si se cancela o queda vacía."""
        text, accepted = QInputDialog.getText(self.parent, title, label, text=current)
        return text.strip() or None if accepted else None

    def pick_cookies(self) -> str | None:
        """Contenido del cookies.txt elegido, o `None`."""
        name, _ = QFileDialog.getOpenFileName(self.parent, strings.UI_PICK_COOKIES)
        if not name:
            return None
        return Path(name).read_text(encoding="utf-8", errors="replace")

    def inform(self, message: str) -> None:
        box = QMessageBox(self.parent)
        box.setTextFormat(box.textFormat().PlainText)
        box.setWindowTitle(strings.UI_INSTRUCTIONS_TITLE)
        box.setText(message)
        box.addButton(strings.UI_CLOSE, QMessageBox.ButtonRole.AcceptRole)
        box.exec()

    def show_log(self, content: str) -> None:
        LogDialog(content, self.parent).exec()

    def confirm_bulk(self, links: list[str], known: set[str]) -> bool:
        dialog = BulkDialog(links, known, self.parent)
        return dialog.exec() == BulkDialog.DialogCode.Accepted

    def open_local(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_link(self, url: str) -> bool:
        """Abre una dirección web en el navegador predeterminado; solo http/https."""
        link = QUrl(url)
        if link.scheme() not in ("http", "https"):
            return False
        return QDesktopServices.openUrl(link)

    def ask_recommend_target(
        self, title: str, devices: list[str], default_note: str = ""
    ) -> tuple[str, str] | None:
        """Pide a qué PC recomendar el video y una nota opcional. `None` si cancela."""
        dialog = QDialog(self.parent)
        dialog.setWindowTitle(strings.UI_RECO_PICK_TITLE)
        dialog.setMinimumWidth(420)
        head = QLabel(title)
        head.setWordWrap(True)
        who = QComboBox()
        who.addItem(strings.UI_RECO_TARGET_ALL, "")
        for name in devices:
            who.addItem(name, name)
        note = QLineEdit(default_note)
        note.setPlaceholderText(strings.UI_RECO_NOTE)
        note.setMaxLength(140)
        form = QFormLayout()
        form.addRow(strings.UI_RECO_PICK_WHO, who)
        form.addRow(strings.UI_RECO_NOTE, note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setText(strings.UI_ACT_RECOMMEND)
            ok.setProperty("role", "primary")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.addWidget(head)
        layout.addLayout(form)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return str(who.currentData() or ""), note.text().strip()

    def copy_text(self, value: str) -> None:
        QGuiApplication.clipboard().setText(value)
