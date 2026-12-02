"""Primer arranque en tres pasos: aviso legal, ffmpeg y carpeta (anexo §12).

La vista no habla con la API: quien la use le da el estado de las herramientas
con `show_tools` y la carpeta con `set_folder`, y escucha `recheck` y
`finished`. Así se prueba sin servidor.
"""

import sys
from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import strings
from ui import first_run
from ui.fonts import mono, text
from ui.metrics import Metrics

LEGAL, TOOLS, FOLDER = 0, 1, 2
STEPS = 3
COLUMN_W = 520


def ask_folder(parent: QWidget | None, start: str) -> str:
    """Selector de carpeta por defecto; devuelve «» si se cancela."""
    return QFileDialog.getExistingDirectory(parent, strings.UI_OB_FOLDER_PICK, start)


def _label(content: str, size: int = Metrics.FONT_BODY, bold: bool = False) -> QLabel:
    label = QLabel(content)
    label.setWordWrap(True)
    weight = QFont.Weight.DemiBold if bold else QFont.Weight.Normal
    label.setFont(text(size, weight))
    return label


def _warn(label: QLabel, on: bool) -> None:
    """Marca el texto en ámbar (lo decide el QSS) o lo deja normal."""
    if (label.property("tone") == "warning") == on:
        return
    label.setProperty("tone", "warning" if on else "")
    label.style().unpolish(label)
    label.style().polish(label)


class OnboardingView(QWidget):
    """Asistente de primer arranque."""

    recheck = Signal()
    finished = Signal(str)  # carpeta de descargas elegida

    def __init__(
        self,
        parent: QWidget | None = None,
        choose_folder: Callable[[str], str] | None = None,
        platform: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._choose = choose_folder or (lambda start: ask_folder(self, start))
        self._platform = platform
        self.tools: first_run.Tools | None = None
        self.folder = ""

        self.step_label = _label("", Metrics.FONT_CAPTION)
        self.step_label.setFont(mono(Metrics.FONT_CAPTION))
        self.pages = QStackedWidget()
        self.pages.addWidget(self._legal_page())
        self.pages.addWidget(self._tools_page())
        self.pages.addWidget(self._folder_page())
        self.back = QPushButton(strings.UI_OB_BACK)
        self.back.setProperty("role", "action")
        self.next = QPushButton(strings.UI_OB_NEXT)
        self.next.setProperty("role", "primary")
        self.next.setFont(text(Metrics.FONT_STRONG, QFont.Weight.DemiBold))
        self.next.setFixedSize(Metrics.COMMAND_BUTTON_W, Metrics.COMMAND_H)
        self.back.setFixedHeight(Metrics.COMMAND_H)
        self.back.clicked.connect(self._previous)
        self.next.clicked.connect(self._advance)

        buttons = QHBoxLayout()
        buttons.addWidget(self.back)
        buttons.addStretch()
        buttons.addWidget(self.next)
        column = QVBoxLayout()
        column.setSpacing(Metrics.L)
        column.addWidget(self.step_label)
        column.addWidget(self.pages, 1)
        column.addLayout(buttons)
        holder = QWidget()
        holder.setFixedWidth(COLUMN_W)
        holder.setLayout(column)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(Metrics.XL, Metrics.XL, Metrics.XL, Metrics.XL)
        outer.addStretch()
        outer.addWidget(holder)
        outer.addStretch()
        self._go(LEGAL)

    # Páginas
    def _legal_page(self) -> QWidget:
        self.legal_text = _label(strings.LEGAL, Metrics.FONT_STRONG)
        self.accept = QCheckBox(strings.UI_OB_LEGAL_ACCEPT)
        self.accept.setFont(text(Metrics.FONT_BODY))
        self.accept.setAccessibleName(strings.UI_OB_LEGAL_NAME)
        self.accept.toggled.connect(self._refresh)
        return self._page(strings.UI_OB_LEGAL_TITLE, self.legal_text, self.accept)

    def _tools_page(self) -> QWidget:
        self.rows: dict[str, QLabel] = {}
        box = QVBoxLayout()
        for name in ("ffmpeg", "ffprobe"):
            row = QHBoxLayout()
            row.addWidget(_label(name, Metrics.FONT_STRONG, bold=True), 1)
            status = QLabel(strings.UI_OB_CHECKING)
            status.setFont(mono(Metrics.FONT_BODY))
            self.rows[name] = status
            row.addWidget(status)
            box.addLayout(row)
        holder = QWidget()
        holder.setLayout(box)
        self.hint = _label("", Metrics.FONT_BODY)
        self.hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.restart = _label(strings.UI_OB_RESTART, Metrics.FONT_CAPTION)
        self.recheck_button = QPushButton(strings.UI_OB_RECHECK)
        self.recheck_button.setProperty("role", "action")
        self.recheck_button.setFixedHeight(Metrics.COMMAND_H)
        self.recheck_button.clicked.connect(self._ask_recheck)
        intro = _label(strings.UI_OB_TOOLS_INTRO)
        return self._page(
            strings.UI_OB_TOOLS_TITLE,
            intro,
            holder,
            self.hint,
            self.restart,
            self.recheck_button,
        )

    def _folder_page(self) -> QWidget:
        self.folder_label = _label("", Metrics.FONT_BODY)
        self.folder_label.setFont(mono(Metrics.FONT_BODY))
        self.folder_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.change = QPushButton(strings.UI_OB_FOLDER_CHANGE)
        self.change.setProperty("role", "action")
        self.change.setFixedHeight(Metrics.COMMAND_H)
        self.change.clicked.connect(self._pick)
        return self._page(strings.UI_OB_FOLDER_TITLE, self.folder_label, self.change)

    def _page(self, title: str, *parts: QWidget) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Metrics.M)
        layout.addWidget(_label(title, Metrics.FONT_H2, bold=True))
        for part in parts:
            if isinstance(part, QPushButton):
                layout.addWidget(part, 0, Qt.AlignmentFlag.AlignLeft)
            else:
                layout.addWidget(part)
        layout.addStretch()
        return page

    # Estado que llega de fuera
    def show_tools(self, health_tools: first_run.Tools | None) -> None:
        """Muestra el resultado de la comprobación; `None` es «comprobando»."""
        self.tools = health_tools
        found = {
            "ffmpeg": health_tools.ffmpeg if health_tools else None,
            "ffprobe": health_tools.ffprobe if health_tools else None,
        }
        for name, label in self.rows.items():
            if health_tools is None:
                label.setText(strings.UI_OB_CHECKING)
            else:
                label.setText(found[name] or strings.UI_OB_TOOL_MISSING)
            _warn(label, health_tools is not None and found[name] is None)
        missing = health_tools is not None and not health_tools.ok
        self.hint.setText(
            first_run.install_hint(self._platform or sys.platform) if missing else ""
        )
        self.hint.setVisible(missing)
        self.restart.setVisible(missing)
        self.recheck_button.setVisible(missing)
        self._refresh()

    def set_folder(self, path: str) -> None:
        """Carpeta de descargas que se mostrará."""
        self.folder = path
        self.folder_label.setText(path)

    # Navegación
    @property
    def step(self) -> int:
        """Paso actual, desde 0."""
        return self.pages.currentIndex()

    def _go(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        self.step_label.setText(strings.UI_OB_STEP.format(n=index + 1, total=STEPS))
        self.back.setVisible(index > 0)
        self.next.setText(
            strings.UI_OB_FINISH if index == FOLDER else strings.UI_OB_NEXT
        )
        if index == TOOLS:
            self._ask_recheck()
        self._refresh()

    def _refresh(self) -> None:
        if self.step == LEGAL:
            allowed = self.accept.isChecked()
        elif self.step == TOOLS:
            allowed = self.tools is not None and self.tools.ok
        else:
            allowed = bool(self.folder)
        self.next.setEnabled(allowed)

    def _ask_recheck(self) -> None:
        self.show_tools(None)
        self.recheck.emit()

    def _previous(self) -> None:
        self._go(max(self.step - 1, 0))

    def _advance(self) -> None:
        if not self.next.isEnabled():
            return
        if self.step == FOLDER:
            self.finished.emit(self.folder)
        else:
            self._go(self.step + 1)

    def _pick(self) -> None:
        chosen = self._choose(self.folder)
        if chosen:
            self.set_folder(chosen)
            self._refresh()
