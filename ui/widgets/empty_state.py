"""Estado vacío: icono, frase de tono y una explicación."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui import icons, theme
from ui.fonts import text
from ui.metrics import Metrics


class EmptyState(QWidget):
    """Contenido centrado de una vista sin elementos."""

    def __init__(self, icon: str, title: str, hint: str) -> None:
        super().__init__()
        self.icon_name = icon
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*[Metrics.XXL] * 4)
        layout.setSpacing(Metrics.M)
        self.image, self.title, self.hint = QLabel(), QLabel(title), QLabel(hint)
        self.title.setFont(text(Metrics.FONT_H2, QFont.Weight.DemiBold))
        self.hint.setFont(text(Metrics.FONT_BODY))
        self.hint.setProperty("role", "secondary")
        layout.addStretch()
        for label in (self.image, self.title, self.hint):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)  # en un panel estrecho el texto baja de línea
            layout.addWidget(label)
        self.button_row = QHBoxLayout()
        self.button_row.setSpacing(Metrics.M)
        self.button_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addLayout(self.button_row)
        layout.addStretch()
        theme.bus.changed.connect(self._paint_icon)
        self._paint_icon()

    def add_action(self, button: QPushButton) -> None:
        """Un botón bajo el texto: lleva a algo que hacer en vez de dejar un vacío."""
        self.button_row.addWidget(button)

    def _paint_icon(self) -> None:
        self.image.setPixmap(
            icons.pixmap(
                self.icon_name,
                theme.active.text_muted,
                Metrics.ICON_EMPTY,
                self.devicePixelRatioF(),
            )
        )

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            self._paint_icon()
