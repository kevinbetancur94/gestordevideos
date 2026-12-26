"""Vista Descargas: barra de comando, filtros y lista de tarjetas (anexo §8).

Solo muestra y avisa. Lo que hay en la lista lo decide `DownloadListModel`; qué
hace cada acción lo decide quien escuche `action`. Las tarjetas se reutilizan:
solo se crean las que faltan y se quitan las que sobran.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Download
from ui.anim import AnimationClock
from ui.fonts import text
from ui.metrics import Metrics
from ui.state import DownloadListModel, Filter
from ui.views.analysis_panel import AnalysisPanel
from ui.widgets.buttons import pill
from ui.widgets.command_bar import CommandBar
from ui.widgets.download_card import DownloadCard, actions_of
from ui.widgets.empty_state import EmptyState
from ui.widgets.error_actions import Action
from ui.widgets.filter_chips import FilterChips
from ui.widgets.side_panel import SidePanel


def _button(label: str) -> QPushButton:
    button = QPushButton(label)
    button.setProperty("role", "action")
    button.setFont(text(Metrics.FONT_CAPTION))
    button.setFixedHeight(Metrics.ROW_FOOT + Metrics.XS)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class DownloadsView(QWidget):
    """Lista viva de descargas."""

    analyze = Signal(str)
    bulk = Signal(list)
    batch = Signal(str)  # valor de `batch_actions.Batch`
    clear_completed = Signal()
    clear_failed = Signal()
    retry_failed = Signal()
    action = Signal(str, str)  # id de la descarga y valor de `Action`
    open_suggestions = Signal()  # desde el estado vacío

    def __init__(
        self,
        model: DownloadListModel,
        clock: AnimationClock,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.model, self.clock = model, clock
        self.cards: dict[str, DownloadCard] = {}
        self.limit = Metrics.LIST_PAGE

        self.bar = CommandBar()
        self.chips = FilterChips()
        self.clear = _button(strings.UI_CLEAR_COMPLETED)
        self.clear_failed_btn = _button(strings.UI_CLEAR_FAILED)
        self.retry_failed_btn = _button(strings.UI_RETRY_FAILED)
        self.more = _button("")
        self.batch_button = _button(strings.UI_BATCH)
        self.batch_menu = QMenu(self.batch_button)
        for value, label in (
            ("pause", strings.UI_BATCH_PAUSE),
            ("resume", strings.UI_BATCH_RESUME),
            ("stop", strings.UI_BATCH_STOP),
            ("cancel", strings.UI_BATCH_CANCEL),
        ):
            self.batch_menu.addAction(label).triggered.connect(
                lambda _=False, v=value: self.batch.emit(v)
            )
        self.batch_button.setMenu(self.batch_menu)
        self.batch_button.setVisible(False)
        self.empty = EmptyState(
            "download", strings.UI_EMPTY_DOWNLOADS, strings.UI_EMPTY_DOWNLOADS_HINT
        )
        suggest = pill(strings.UI_EMPTY_GO_SUGGESTIONS, primary=True)
        suggest.clicked.connect(self.open_suggestions)
        self.empty.add_action(suggest)
        self.holder = QWidget()
        self.rows = QVBoxLayout(self.holder)
        self.rows.setContentsMargins(0, 0, Metrics.S, 0)
        self.rows.setSpacing(Metrics.S)
        self.rows.addWidget(self.more, 0, Qt.AlignmentFlag.AlignHCenter)
        self.rows.addStretch()
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroller.setWidget(self.holder)
        self.scroller.setAccessibleName(strings.UI_LIST_NAME)
        self.holder.setObjectName("cardList")
        self.scroller.viewport().setAutoFillBackground(False)

        filters = QHBoxLayout()
        filters.setSpacing(Metrics.M)
        filters.addWidget(self.chips, 1)
        filters.addWidget(self.batch_button)
        filters.addWidget(self.retry_failed_btn)
        filters.addWidget(self.clear_failed_btn)
        filters.addWidget(self.clear)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.XL, Metrics.L, Metrics.XL, Metrics.L)
        layout.setSpacing(Metrics.M)
        layout.addWidget(self.bar)
        layout.addLayout(filters)
        layout.addWidget(self.scroller, 1)
        layout.addWidget(self.empty, 1)

        self.panel = AnalysisPanel(self)
        self.side = SidePanel(self, self.panel)
        self.bar.analyze.connect(self.analyze)
        self.bar.bulk.connect(self.bulk)
        self.chips.selected.connect(self._select)
        self.clear.clicked.connect(self._clear_completed)
        self.clear_failed_btn.clicked.connect(self.clear_failed)
        self.retry_failed_btn.clicked.connect(self.retry_failed)
        self.more.clicked.connect(self._show_more)
        model.listed.connect(self.sync)
        model.changed.connect(self._changed)
        QShortcut(QKeySequence("Ctrl+L"), self, self.bar.focus_field)
        self.sync()

    @property
    def filter(self) -> Filter:
        """Chip elegido."""
        return self.chips.current

    def sync(self) -> None:
        """Pone las tarjetas, los contadores y los botones al día con el modelo."""
        items = self.model.visible(self.filter)
        shown = items[: self.limit]
        keep = {d.id for d in shown}
        for id in [i for i in self.cards if i not in keep]:
            card = self.cards.pop(id)
            self.rows.removeWidget(card)
            card.hide()
            card.deleteLater()
        for index, item in enumerate(shown):
            card = self.cards.get(item.id) or self._new_card(item)
            if self.rows.indexOf(card) != index:
                self.rows.removeWidget(card)
                self.rows.insertWidget(index, card)
            card.update_from(item, self.model.samples(item.id))
        hidden = len(items) - len(shown)
        self.more.setVisible(hidden > 0)
        self.more.setText(strings.UI_SHOW_MORE.format(count=hidden))
        self._counters()
        empty = not shown
        self.scroller.setVisible(not empty)
        self.empty.setVisible(empty)

    def _new_card(self, item: Download) -> DownloadCard:
        card = DownloadCard(self.clock)
        card.triggered.connect(self.action)
        self.cards[item.id] = card
        return card

    def _changed(self, id: str) -> None:
        card, item = self.cards.get(id), self.model.get(id)
        if card is not None and item is not None:
            card.update_from(item, self.model.samples(id))
        self._counters()

    def _counters(self) -> None:
        counts = self.model.counts()
        self.chips.set_counts(counts)
        self.clear.setVisible(counts[Filter.COMPLETED] > 0)
        self.retry_failed_btn.setVisible(counts[Filter.FAILED] > 0)
        self.clear_failed_btn.setVisible(counts[Filter.FAILED] > 0)
        self.batch_button.setVisible(bool(self.model.busy()))

    def _clear_completed(self) -> None:
        self.clear_completed.emit()
        self.model.clear_completed()

    def _select(self, _wanted: object) -> None:
        self.limit = Metrics.LIST_PAGE
        self.sync()

    def _show_more(self) -> None:
        self.limit += Metrics.LIST_PAGE
        self.sync()

    def _focused(self) -> DownloadCard | None:
        widget = QApplication.focusWidget()
        while widget is not None:
            if isinstance(widget, DownloadCard):
                return widget
            widget = widget.parentWidget()
        return None

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Espacio pausa o reanuda la tarjeta enfocada; Supr la cancela."""
        card = self._focused()
        item = self.model.get(card.id) if card else None
        if card is None or item is None:
            super().keyPressEvent(event)
            return
        wanted = actions_of(item)
        pick = {
            Qt.Key.Key_Space: (Action.PAUSE, Action.RESUME),
            Qt.Key.Key_Delete: (Action.CANCEL,),
        }
        for candidate in pick.get(Qt.Key(event.key()), ()):
            if candidate in wanted:
                self.action.emit(card.id, candidate.value)
                event.accept()
                return
        super().keyPressEvent(event)
