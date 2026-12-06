"""Aviso flotante «¿descargar este enlace?», visible aunque la app esté detrás.

Es una ventana propia, sin marco y por encima de las demás, en la esquina inferior
derecha del escritorio; no roba el foco, así que no interrumpe lo que se esté
haciendo. Se cierra sola a los pocos segundos.
"""

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton

import strings
from ui import icons, theme
from ui.metrics import Metrics

MARGIN = 20
SHOW_MS = 15000


class ClipPopup(QFrame):
    """Un mensaje con un botón de acción y otro para descartar."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setObjectName("toast")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(Metrics.TOAST_W + 80)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.action = QPushButton()
        self.action.setProperty("role", "primary")
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button = QToolButton()
        self.close_button.setAutoRaise(True)
        self.close_button.setIcon(
            icons.pixmap("x", theme.active.text_primary, Metrics.L)
        )
        self.close_button.setAccessibleName(strings.UI_CLIP_DISMISS)
        self.close_button.clicked.connect(self.hide)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(Metrics.M, Metrics.S, Metrics.S, Metrics.S)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.action)
        layout.addWidget(self.close_button)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._callback: Callable[[], None] = lambda: None
        self.action.clicked.connect(self._clicked)

    def offer(self, message: str, action: str, callback: Callable[[], None]) -> None:
        """Muestra (o reemplaza) el aviso."""
        self.label.setText(message)
        self.action.setText(action)
        self._callback = callback
        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(
                area.right() - self.width() - MARGIN,
                area.bottom() - self.height() - MARGIN,
            )
        self.show()
        self.raise_()
        self._timer.start(SHOW_MS)

    def _clicked(self) -> None:
        self.hide()
        self._callback()
