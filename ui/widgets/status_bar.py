"""Barra de estado en monoespaciada: velocidad, activas, espacio y yt-dlp."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

import strings
from ui.fonts import mono
from ui.metrics import Metrics

LOW_SPACE_BYTES = 5 * 10**9


def _scaled(value: float, units: tuple[str, ...]) -> tuple[float, str]:
    index = 0
    while value >= 1000 and index < len(units) - 1:
        value, index = value / 1000, index + 1
    return value, units[index]


class StatusBar(QWidget):
    """Resumen permanente al pie de la ventana."""

    def __init__(self, low_space_bytes: int = LOW_SPACE_BYTES) -> None:
        super().__init__()
        self.low_space_bytes = low_space_bytes
        self.setObjectName("statusBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedHeight(Metrics.STATUS_H)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(Metrics.L, 0, Metrics.L, 0)
        layout.setSpacing(Metrics.XL)
        self.speed, self.active, self.free, self.ytdlp = (QLabel() for _ in range(4))
        for label in (self.speed, self.active, self.free, self.ytdlp):
            label.setFont(mono(Metrics.FONT_CAPTION))
            label.setProperty("role", "secondary")
            layout.addWidget(label)
        layout.addStretch()
        self.update_values()

    def update_values(
        self,
        speed_bps: float = 0,
        active: int = 0,
        limit: int = 0,
        free_bytes: int | None = None,
        ytdlp_version: str | None = None,
    ) -> None:
        """Lo que aún no se conoce se muestra con un guion."""
        value, unit = _scaled(speed_bps, ("B", "KB", "MB", "GB"))
        speed = strings.UI_SPEED if unit != "B" else strings.UI_SPEED_BYTES
        self.speed.setText(speed.format(value=value, unit=unit))
        self.active.setText(strings.UI_STATUS_ACTIVE.format(active=active, limit=limit))
        size = strings.UI_STATUS_UNKNOWN
        if free_bytes is not None:
            value, unit = _scaled(free_bytes, ("B", "KB", "MB", "GB", "TB"))
            size = strings.UI_SIZE.format(value=value, unit=unit)
        self.free.setText(strings.UI_STATUS_FREE.format(size=size))
        low = free_bytes is not None and free_bytes < self.low_space_bytes
        self.free.setProperty("level", "warning" if low else "")
        self.free.style().unpolish(self.free)
        self.free.style().polish(self.free)
        version = ytdlp_version or strings.UI_STATUS_UNKNOWN
        self.ytdlp.setText(strings.UI_STATUS_YTDLP.format(version=version))
