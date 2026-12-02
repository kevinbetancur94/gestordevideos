"""Mapa de errores a acciones (anexo §8), para la tarjeta y el Historial."""

from enum import StrEnum

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

import strings
from core.contracts import ErrorCode
from ui import icons, theme
from ui.fonts import text
from ui.metrics import Metrics

LOG_ICON_PX = 14


class Action(StrEnum):
    """Todo lo que se puede pedir desde una tarjeta."""

    PAUSE = "pause"
    RESUME = "resume"
    CANCEL = "cancel"
    OPEN_FOLDER = "open_folder"
    PLAY = "play"
    STOP = "stop"
    RETRY = "retry"
    DISMISS = "dismiss"
    IMPORT_COOKIES = "import_cookies"
    LOGIN_IN_CAPTURE = "login_in_capture"
    EDIT_HEADERS = "edit_headers"
    RERESOLVE = "reresolve"
    SHOW_INSTRUCTIONS = "show_instructions"
    CHANGE_FOLDER = "change_folder"
    UPDATE_YTDLP = "update_ytdlp"
    KEEP_PARTIAL = "keep_partial"
    LOG = "log"


LABELS = {
    Action.RETRY: strings.UI_ACTION_RETRY,
    Action.DISMISS: strings.UI_ACTION_DISMISS,
    Action.IMPORT_COOKIES: strings.UI_ACTION_IMPORT_COOKIES,
    Action.LOGIN_IN_CAPTURE: strings.UI_ACTION_LOGIN_IN_CAPTURE,
    Action.EDIT_HEADERS: strings.UI_ACTION_EDIT_HEADERS,
    Action.RERESOLVE: strings.UI_ACTION_RERESOLVE,
    Action.SHOW_INSTRUCTIONS: strings.UI_ACTION_SHOW_INSTRUCTIONS,
    Action.CHANGE_FOLDER: strings.UI_ACTION_CHANGE_FOLDER,
    Action.UPDATE_YTDLP: strings.UI_ACTION_UPDATE_YTDLP,
    Action.KEEP_PARTIAL: strings.UI_ACTION_KEEP_PARTIAL,
    Action.LOG: strings.UI_ACTION_LOG,
}

_BY_CODE: dict[ErrorCode, tuple[Action, ...]] = {
    ErrorCode.LOGIN_REQUIRED: (Action.IMPORT_COOKIES, Action.LOGIN_IN_CAPTURE),
    ErrorCode.FORBIDDEN_REFERER: (Action.EDIT_HEADERS,),
    ErrorCode.TOKEN_EXPIRED: (Action.RERESOLVE,),
    ErrorCode.DRM: (),
    ErrorCode.FFMPEG_MISSING: (Action.SHOW_INSTRUCTIONS,),
    ErrorCode.DISK_FULL: (Action.CHANGE_FOLDER,),
    ErrorCode.EXTRACTOR_OUTDATED: (Action.UPDATE_YTDLP,),
    ErrorCode.INTEGRITY_FAILED: (Action.RETRY, Action.KEEP_PARTIAL),
    # El anexo no fija los siguientes.
    ErrorCode.YTDLP_MISSING: (Action.SHOW_INSTRUCTIONS,),
    ErrorCode.JS_RUNTIME_MISSING: (Action.SHOW_INSTRUCTIONS,),
    ErrorCode.NETWORK: (Action.RETRY,),
    ErrorCode.TIMEOUT: (Action.RETRY,),
    ErrorCode.UNKNOWN: (Action.RETRY,),
    ErrorCode.GEO_BLOCKED: (),
    ErrorCode.UNSUPPORTED_URL: (),
    ErrorCode.BLOCKED_ADDRESS: (),
}


def actions_for(code: ErrorCode) -> tuple[Action, ...]:
    """Toda descarga fallida enseña además su registro y se puede descartar."""
    return (*_BY_CODE[code], Action.LOG, Action.DISMISS)


class ErrorActions(QWidget):
    """Fila de botones para un código de error."""

    triggered = Signal(str)  # valor de `Action`

    def __init__(
        self, parent: QWidget | None = None, compact_log: bool = False
    ) -> None:
        """Con `compact_log` el registro es solo un icono: la tarjeta, a su ancho
        mínimo, no tiene sitio para otro botón con texto."""
        super().__init__(parent)
        self.compact_log = compact_log
        self.code: ErrorCode | None = None
        self.buttons: dict[Action, QPushButton] = {}
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(Metrics.S)
        self._layout.addStretch()
        theme.bus.changed.connect(self._paint_icons)

    def _paint_icons(self) -> None:
        button = self.buttons.get(Action.LOG)
        if button is not None and self.compact_log:
            ratio = self.devicePixelRatioF()
            image = icons.pixmap(
                "file-text", theme.active.text_primary, LOG_ICON_PX, ratio
            )
            button.setIcon(QIcon(image))

    def set_code(self, code: ErrorCode | None) -> None:
        if code is self.code:
            return
        self.code = code
        for button in self.buttons.values():
            button.hide()
            button.deleteLater()
        self.buttons = {}
        for index, action in enumerate(actions_for(code) if code else ()):
            iconic = self.compact_log and action is Action.LOG
            button = QPushButton("" if iconic else LABELS[action])
            if iconic:
                button.setToolTip(LABELS[action])
                button.setAccessibleName(LABELS[action])
                button.setIconSize(QSize(LOG_ICON_PX, LOG_ICON_PX))
                button.setFixedWidth(Metrics.ROW_FOOT + Metrics.S)
            button.setProperty("role", "action")
            button.setFont(text(Metrics.FONT_CAPTION))
            button.setFixedHeight(Metrics.ROW_FOOT)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda _=False, value=action.value: self.triggered.emit(value)
            )
            self._layout.insertWidget(index, button)
            self.buttons[action] = button
        self._paint_icons()
