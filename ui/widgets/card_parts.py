"""Piezas de la tarjeta: texto con elipsis, miniatura, punto REC y acciones."""

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget

import strings
from ui import icons, theme
from ui.anim import AnimatedWidget, AnimationClock
from ui.metrics import Metrics
from ui.widgets.error_actions import Action

ICONS = {
    Action.PAUSE: ("pause", strings.UI_ACTION_PAUSE),
    Action.RESUME: ("play", strings.UI_ACTION_RESUME),
    Action.CANCEL: ("x", strings.UI_ACTION_CANCEL),
    Action.OPEN_FOLDER: ("folder-open", strings.UI_ACTION_OPEN_FOLDER),
    Action.PLAY: ("circle-play", strings.UI_ACTION_PLAY),
    Action.RETRY: ("rotate-ccw", strings.UI_ACTION_RETRY),
}
ICON_PX = 16


class ElidedLabel(QLabel):
    """Una sola línea; lo que no cabe acaba en puntos y sale en el tooltip."""

    def __init__(self) -> None:
        super().__init__()
        self.full = ""

    def set_full(self, value: str) -> None:
        self.full = " ".join(value.split())
        self._fit()

    def _fit(self) -> None:
        shown = self.fontMetrics().elidedText(
            self.full, Qt.TextElideMode.ElideRight, self.width()
        )
        self.setTextFormat(Qt.TextFormat.PlainText)  # los títulos no son HTML
        self.setText(shown)
        self.setToolTip(self.full if shown != self.full else "")

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def sizeHint(self) -> QSize:
        return self.minimumSizeHint()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()


class Thumbnail(QWidget):
    """Hueco de la miniatura; la imagen y el modo discreto llegan en la 2d."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(Metrics.THUMB_W, Metrics.THUMB_H)
        theme.bus.changed.connect(self.update)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.active.bg_elevated))
        radius = Metrics.RADIUS_CONTROL
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
        image = icons.pixmap(
            "film", theme.active.text_muted, Metrics.ICON, self.devicePixelRatioF()
        )
        left = (self.width() - Metrics.ICON) // 2
        painter.drawPixmap(left, (self.height() - Metrics.ICON) // 2, image)


class RecDot(AnimatedWidget):
    """Punto de grabación que parpadea con el reloj compartido."""

    def __init__(self, clock: AnimationClock) -> None:
        super().__init__(clock)
        self.lit = True
        self.setFixedSize(Metrics.REC_DOT, Metrics.REC_DOT)

    def tick(self, elapsed_ms: int) -> None:
        lit = elapsed_ms % Metrics.REC_MS < Metrics.REC_MS / 2
        if lit != self.lit:
            self.lit = lit
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(theme.active.accent)
        color.setAlpha(255 if self.lit else 70)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(self.rect())


class Actions(QWidget):
    """Botones a la derecha del título; su hueco está siempre reservado."""

    triggered = Signal(str)
    focus_moved = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(Metrics.ACTIONS_W, Metrics.ROW_TITLE)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(Metrics.XS)
        layout.addStretch()
        self.buttons: dict[Action, QToolButton] = {}
        self.wanted: tuple[Action, ...] = ()
        self.revealed = False
        for action, (_, name) in ICONS.items():
            button = QToolButton()
            button.setProperty("role", "action")
            button.setFixedSize(Metrics.ACTION_BTN, Metrics.ACTION_BTN)
            button.setIconSize(QSize(ICON_PX, ICON_PX))
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(
                lambda _=False, value=action.value: self.triggered.emit(value)
            )
            button.installEventFilter(self)
            layout.addWidget(button)
            self.buttons[action] = button
        theme.bus.changed.connect(self._paint_icons)
        self._paint_icons()
        self._sync()

    def set_actions(self, wanted: tuple[Action, ...]) -> None:
        self.wanted = wanted
        self._sync()

    def reveal(self, revealed: bool) -> None:
        self.revealed = revealed
        self._sync()

    def has_focus(self) -> bool:
        return any(button.hasFocus() for button in self.buttons.values())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.focus_moved.emit()
        return False

    def _sync(self) -> None:
        for action, button in self.buttons.items():
            button.setVisible(self.revealed and action in self.wanted)

    def _paint_icons(self) -> None:
        for action, button in self.buttons.items():
            name = ICONS[action][0]
            image = icons.pixmap(
                name, theme.active.text_primary, ICON_PX, self.devicePixelRatioF()
            )
            button.setIcon(image)
