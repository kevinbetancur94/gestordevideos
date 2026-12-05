"""Avisos abajo a la derecha: máximo tres, se cierran solos."""

from collections.abc import Callable

import shiboken6
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QWidget,
)

import strings
from ui import icons, theme
from ui.metrics import Metrics


class Toast(QFrame):
    """Un aviso con su botón de cierre, alcanzable con el teclado."""

    def __init__(
        self,
        message: str,
        parent: QWidget,
        action: tuple[str, Callable[[], None]] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        self.setFixedWidth(Metrics.TOAST_W)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(Metrics.M, Metrics.S, Metrics.S, Metrics.S)
        self.label = QLabel()
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setText(message)
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        self.action: QPushButton | None = None
        if action is not None:
            text, callback = action
            self.action = QPushButton(text)
            self.action.setProperty("role", "primary")
            self.action.setCursor(Qt.CursorShape.PointingHandCursor)
            self.action.clicked.connect(callback)
            self.action.clicked.connect(self.close)
            layout.addWidget(self.action, 0, Qt.AlignmentFlag.AlignTop)
        close = QToolButton()
        close.setProperty("role", "action")
        close.setAccessibleName(strings.UI_TOAST_CLOSE)
        close.setIcon(icons.pixmap("x", theme.active.text_primary, Metrics.L))
        close.clicked.connect(self.close)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)


class Toasts(QObject):
    """Apila los avisos sobre la esquina inferior derecha de `host`."""

    def __init__(self, host: QWidget) -> None:
        super().__init__(host)
        self.host = host
        self.shown: list[Toast] = []
        host.installEventFilter(self)

    def show(
        self, message: str, action: tuple[str, Callable[[], None]] | None = None
    ) -> None:
        """Un aviso; con `action` lleva un botón y dura más tiempo."""
        if any(t.label.text() == message for t in self.shown):
            return
        toast = Toast(message, self.host, action)
        toast.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        toast.destroyed.connect(lambda *_: self._drop(toast))
        QTimer.singleShot(
            Metrics.TOAST_ACTION_MS if action else Metrics.TOAST_MS, toast, toast.close
        )
        self.shown.append(toast)
        while len(self.shown) > Metrics.TOAST_MAX:
            self.shown.pop(0).close()
        toast.show()
        self._place()

    def _drop(self, toast: Toast) -> None:
        # Al cerrar la ventana, los avisos se destruyen con ella ya a medias.
        alive = shiboken6.isValid(self) and shiboken6.isValid(self.host)
        if alive and toast in self.shown:
            self.shown.remove(toast)
            self._place()

    def _place(self) -> None:
        bottom = self.host.height() - Metrics.STATUS_H - Metrics.M
        for toast in reversed(self.shown):
            toast.adjustSize()
            bottom -= toast.height()
            toast.move(self.host.width() - toast.width() - Metrics.L, bottom)
            toast.raise_()
            bottom -= Metrics.S

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._place()
        return False
