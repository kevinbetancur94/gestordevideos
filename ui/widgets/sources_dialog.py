"""Diálogo visual de fuentes: activar/desactivar, marcar +18, añadir o editar texto."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Source
from core.suggest.sources import looks_adult, valid
from ui import home
from ui.metrics import Metrics
from ui.widgets.buttons import pill

VISUAL, TEXT = 0, 1


class SourcesDialog(QDialog):
    """Lista sencilla con casillas y modo texto opcional para pegar varias líneas."""

    def __init__(self, current: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(strings.UI_SRC_TITLE)
        self.setMinimumSize(620, 460)
        self._items: list[Source] = home.parse_sources(current)

        intro = QLabel(strings.UI_SRC_DIALOG_INTRO)
        intro.setWordWrap(True)
        intro.setProperty("role", "secondary")

        self.rows_widget = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_widget)
        self.rows_layout.setContentsMargins(0, 0, Metrics.S, 0)
        self.rows_layout.setSpacing(Metrics.XS)
        scroller = QScrollArea()
        scroller.setWidgetResizable(True)
        scroller.setWidget(self.rows_widget)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText(strings.UI_SRC_ADD_NAME)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText(strings.UI_SRC_ADD_URL)
        self.adult_input = QCheckBox(strings.UI_SRC_ADULT_FLAG)
        self.add_button = pill(strings.UI_SRC_ADD_BUTTON, primary=True)
        self.add_button.clicked.connect(self._add_one)
        self.error_label = QLabel()
        self.error_label.setProperty("tone", "warning")
        self.error_label.setVisible(False)
        add_row = QHBoxLayout()
        add_row.addWidget(self.name_input, 1)
        add_row.addWidget(self.url_input, 2)
        add_row.addWidget(self.adult_input)
        add_row.addWidget(self.add_button)

        visual_page = QWidget()
        visual_layout = QVBoxLayout(visual_page)
        visual_layout.setContentsMargins(0, 0, 0, 0)
        visual_layout.setSpacing(Metrics.S)
        visual_layout.addWidget(scroller, 1)
        visual_layout.addLayout(add_row)
        visual_layout.addWidget(self.error_label)

        self.editor = QPlainTextEdit()
        self.editor.setPlainText(current)

        self.stack = QStackedWidget()
        self.stack.addWidget(visual_page)
        self.stack.addWidget(self.editor)

        self.mode_button = pill(strings.UI_SRC_MODE_TEXT)
        self.mode_button.clicked.connect(self._toggle_mode)
        buttons = QDialogButtonBox()
        self.save_button = buttons.addButton(
            strings.UI_SRC_SAVE, QDialogButtonBox.ButtonRole.AcceptRole
        )
        buttons.addButton(strings.UI_CANCEL, QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        footer = QHBoxLayout()
        footer.addWidget(self.mode_button)
        footer.addStretch(1)
        footer.addWidget(buttons)

        layout = QVBoxLayout(self)
        layout.setSpacing(Metrics.M)
        layout.addWidget(intro)
        layout.addWidget(self.stack, 1)
        layout.addLayout(footer)
        self._rebuild_rows()

    def _rebuild_rows(self) -> None:
        while self.rows_layout.count():
            slot = self.rows_layout.takeAt(0)
            widget = slot.widget() if slot else None
            if widget is not None:
                widget.deleteLater()
        if not self._items:
            empty = QLabel(strings.UI_SRC_EMPTY)
            empty.setProperty("role", "secondary")
            empty.setWordWrap(True)
            self.rows_layout.addWidget(empty)
        for index, source in enumerate(self._items):
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(Metrics.XS, Metrics.XS, Metrics.XS, Metrics.XS)
            line.setSpacing(Metrics.S)
            enabled = QCheckBox(source.name or source.template)
            enabled.setChecked(source.enabled)
            enabled.setToolTip(source.template)
            enabled.toggled.connect(lambda on, i=index: self._set_enabled(i, on))
            adult = QCheckBox(strings.UI_SRC_ADULT_FLAG)
            adult.setChecked(source.adult or looks_adult(source.template))
            adult.toggled.connect(lambda on, i=index: self._set_adult(i, on))
            remove = QPushButton(strings.UI_SRC_REMOVE)
            remove.setProperty("role", "action")
            remove.setCursor(Qt.CursorShape.PointingHandCursor)
            remove.clicked.connect(lambda _=False, i=index: self._remove(i))
            line.addWidget(enabled, 1)
            line.addWidget(adult)
            line.addWidget(remove)
            self.rows_layout.addWidget(row)
        self.rows_layout.addStretch(1)

    def _set_enabled(self, index: int, on: bool) -> None:
        self._items[index] = self._items[index].model_copy(update={"enabled": on})

    def _set_adult(self, index: int, on: bool) -> None:
        self._items[index] = self._items[index].model_copy(update={"adult": on})

    def _remove(self, index: int) -> None:
        self._items.pop(index)
        self._rebuild_rows()

    def _add_one(self) -> None:
        template = self.url_input.text().strip()
        if not valid(template):
            self.error_label.setText(strings.UI_SRC_ADD_INVALID)
            self.error_label.setVisible(True)
            return
        self.error_label.setVisible(False)
        name = self.name_input.text().strip()
        adult = self.adult_input.isChecked() or looks_adult(template)
        self._items.append(
            Source(name=name, template=template, enabled=True, adult=adult)
        )
        self.name_input.clear()
        self.url_input.clear()
        self.adult_input.setChecked(False)
        self._rebuild_rows()

    def _toggle_mode(self) -> None:
        if self.stack.currentIndex() == VISUAL:
            self.editor.setPlainText(home.format_sources(self._items))
            self.stack.setCurrentIndex(TEXT)
            self.mode_button.setText(strings.UI_SRC_MODE_VISUAL)
        else:
            self._items = home.parse_sources(self.editor.toPlainText())
            self._rebuild_rows()
            self.stack.setCurrentIndex(VISUAL)
            self.mode_button.setText(strings.UI_SRC_MODE_TEXT)

    def result_text(self) -> str:
        """Devuelve las fuentes en el formato de líneas esperado por el controlador."""
        if self.stack.currentIndex() == TEXT:
            return self.editor.toPlainText()
        return home.format_sources(self._items)
