"""Vista Estadísticas: totales, descargado por semana y sitios más usados."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Stats
from ui import formatting
from ui.fonts import text
from ui.metrics import Metrics
from ui.widgets.bar_chart import Bar, BarChart

CARD_MIN_W = 150


class Card(QFrame):
    """Un número grande con su nombre."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName("statCard")
        self.name = QLabel(name)
        self.name.setProperty("role", "secondary")
        self.value = QLabel(strings.UI_STATS_NONE)
        self.value.setProperty("role", "stat")
        self.value.setFont(text(Metrics.FONT_H1, QFont.Weight.DemiBold))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.M, Metrics.M, Metrics.M, Metrics.M)
        layout.setSpacing(Metrics.XS)
        layout.addWidget(self.name)
        layout.addWidget(self.value)


class StatsView(QWidget):
    """Solo muestra; los datos los carga `StatsController`."""

    refresh = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        title = QLabel(strings.UI_STATS_TITLE)
        title.setProperty("role", "page-title")
        title.setFont(text(Metrics.FONT_H2, QFont.Weight.DemiBold))
        self.button = QPushButton(strings.UI_STATS_REFRESH)
        self.button.setProperty("role", "action")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self.refresh)

        self.cards = {
            "completed": Card(strings.UI_STATS_COMPLETED),
            "failed": Card(strings.UI_STATS_FAILED),
            "bytes": Card(strings.UI_STATS_BYTES),
            "hours": Card(strings.UI_STATS_HOURS),
            "free": Card(strings.UI_STATS_FREE),
        }
        self.grid = QGridLayout()
        self.grid.setSpacing(Metrics.M)
        self._columns = 0
        self._place(len(self.cards))

        self.weeks = BarChart()
        self.sites = BarChart()
        self.note = QLabel(strings.UI_STATS_NOTE)
        self.note.setProperty("role", "secondary")
        self.note.setWordWrap(True)

        head = QHBoxLayout()
        head.addWidget(title, 1)
        head.addWidget(self.button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.L, Metrics.L, Metrics.L, Metrics.M)
        layout.setSpacing(Metrics.M)
        layout.addLayout(head)
        layout.addLayout(self.grid)
        layout.addWidget(self._heading(strings.UI_STATS_WEEKS))
        layout.addWidget(self.weeks, 1)
        layout.addWidget(self._heading(strings.UI_STATS_SITES))
        layout.addWidget(self.sites, 1)
        layout.addWidget(self.note)

    def _place(self, columns: int) -> None:
        """Reparte las tarjetas en `columns` columnas, todas del mismo ancho."""
        if columns == self._columns:
            return
        self._columns = columns
        for card in self.cards.values():
            self.grid.removeWidget(card)
        for index, card in enumerate(self.cards.values()):
            self.grid.addWidget(card, index // columns, index % columns)
        for column in range(len(self.cards)):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Con la ventana angosta las tarjetas bajan a otra fila en vez de apretarse."""
        super().resizeEvent(event)
        step = CARD_MIN_W + Metrics.M
        fit = (event.size().width() - 2 * Metrics.L + Metrics.M) // step
        self._place(max(2, min(len(self.cards), fit)))

    @staticmethod
    def _heading(name: str) -> QLabel:
        label = QLabel(name)
        label.setFont(text(Metrics.FONT_STRONG, QFont.Weight.DemiBold))
        return label

    def show_stats(self, stats: Stats) -> None:
        self.cards["completed"].value.setText(str(stats.completed))
        self.cards["failed"].value.setText(str(stats.failed))
        self.cards["bytes"].value.setText(formatting.size(stats.total_bytes))
        hours = stats.media_seconds / 3600
        self.cards["hours"].value.setText(
            strings.UI_STATS_HOURS_VALUE.format(hours=hours)
        )
        self.cards["free"].value.setText(
            formatting.size(stats.free_bytes)
            if stats.free_bytes is not None
            else strings.UI_STATS_NONE
        )
        self.weeks.set_bars(
            [
                Bar(
                    label=week.start.strftime("%d/%m"),
                    value=week.bytes,
                    caption=formatting.size(week.bytes),
                    tip=strings.UI_STATS_TIP.format(
                        name=strings.UI_STATS_WEEK_OF.format(
                            day=week.start.strftime("%d/%m")
                        ),
                        count=week.count,
                        size=formatting.size(week.bytes),
                    ),
                )
                for week in stats.weeks
            ],
            strings.UI_STATS_WEEKS,
        )
        self.sites.set_bars(
            [
                Bar(
                    label=site.site,
                    value=site.bytes,
                    caption=formatting.size(site.bytes),
                    tip=strings.UI_STATS_TIP.format(
                        name=site.site,
                        count=site.count,
                        size=formatting.size(site.bytes),
                    ),
                )
                for site in stats.sites
            ],
            strings.UI_STATS_SITES,
        )
