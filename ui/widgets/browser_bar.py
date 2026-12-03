"""Barra del navegador: atrás, adelante, recargar, dirección y estado de cookies."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QToolButton, QWidget

import strings
from ui import icons, theme
from ui.metrics import Metrics
from ui.widgets.status_pill import StatusPill, Tone

BUTTONS = (
    ("back", "arrow-left", strings.UI_BROWSER_BACK),
    ("forward", "arrow-right", strings.UI_BROWSER_FORWARD),
    ("reload", "rotate-cw", strings.UI_BROWSER_RELOAD),
)


class BrowserBar(QWidget):
    """Solo emite lo que el usuario pide; el navegador lo ejecuta otro."""

    back = Signal()
    forward = Signal()
    reload = Signal()
    go = Signal(str)
    toggle_panel = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.buttons: dict[str, QToolButton] = {}
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Metrics.S)
        for key, _, name in BUTTONS:
            row.addWidget(self._button(key, name))
        self.address = QLineEdit()
        self.address.setPlaceholderText(strings.UI_BROWSER_ADDRESS_HINT)
        self.address.setAccessibleName(strings.UI_BROWSER_ADDRESS)
        self.address.setFixedHeight(Metrics.COMMAND_H)
        row.addWidget(self.address, 1)
        self.cookies = StatusPill()
        self.cookies.set_text(strings.UI_BROWSER_COOKIES, Tone.MUTED)
        row.addWidget(self.cookies)
        row.addWidget(self._button("panel", strings.UI_CAND_TOGGLE))
        self.buttons["back"].clicked.connect(self.back)
        self.buttons["forward"].clicked.connect(self.forward)
        self.buttons["reload"].clicked.connect(self.reload)
        self.buttons["panel"].clicked.connect(self.toggle_panel)
        self.address.returnPressed.connect(lambda: self.go.emit(self.address.text()))
        theme.bus.changed.connect(self._paint)
        self._paint()

    def _button(self, key: str, name: str) -> QToolButton:
        button = QToolButton()
        button.setProperty("role", "action")
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedSize(Metrics.COMMAND_H, Metrics.COMMAND_H)
        self.buttons[key] = button
        return button

    def _paint(self) -> None:
        names = {key: icon for key, icon, _ in BUTTONS} | {"panel": "panel-right"}
        ratio = self.devicePixelRatioF()
        for key, button in self.buttons.items():
            image = icons.pixmap(
                names[key], theme.active.text_primary, Metrics.ICON, ratio
            )
            button.setIcon(QIcon(image))

    def set_address(self, url: str) -> None:
        if not self.address.hasFocus():
            self.address.setText(url)
            self.address.setCursorPosition(0)

    def set_history(self, can_back: bool, can_forward: bool) -> None:
        self.buttons["back"].setEnabled(can_back)
        self.buttons["forward"].setEnabled(can_forward)

    def set_cookies(self, count: int) -> None:
        tone = Tone.DONE if count else Tone.MUTED
        self.cookies.set_text(strings.UI_BROWSER_COOKIES, tone)
