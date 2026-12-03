"""Panel de candidatos de la vista Capturar (anexo §10): lista, mejor y descartar."""

from datetime import UTC, datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Candidate
from ui.anim import AnimationClock
from ui.metrics import Metrics
from ui.widgets.candidate_row import CandidateRow
from ui.widgets.empty_state import EmptyState
from ui.widgets.pulse_title import PulseTitle

TICK_MS = 1000


def best_of(candidates: list[Candidate]) -> Candidate | None:
    """El maestro con más variantes y, a igualdad, mayor BANDWIDTH."""
    valid = [c for c in candidates if c.status == "valid"]
    masters = [c for c in valid if c.variant_count > 1]
    if masters:
        return max(masters, key=lambda c: (c.variant_count, c.bandwidth_bps or 0))
    return valid[0] if valid else None


class CandidatePanel(QFrame):
    """Una fila por candidato; solo avisa de lo que pide el usuario."""

    download = Signal(str)
    copy = Signal(str)
    clear = Signal()
    new_valid = Signal()

    def __init__(self, clock: AnimationClock, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("candidatePanel")
        self.setAccessibleName(strings.UI_CAND_PANEL_NAME)
        self.setFixedWidth(Metrics.CANDIDATES_W)
        self.rows: dict[str, CandidateRow] = {}
        self.items: dict[str, Candidate] = {}
        self.title = PulseTitle(strings.UI_CAND_TITLE, clock)
        self.empty = EmptyState(
            "radar", strings.UI_EMPTY_CAPTURE, strings.UI_EMPTY_CAPTURE_HINT
        )
        body = QWidget()
        body.setObjectName("candidateBody")
        self.column = QVBoxLayout(body)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(Metrics.S)
        self.column.addStretch()
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QFrame.Shape.NoFrame)
        self.scroller.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroller.setWidget(body)
        self.best = QPushButton(strings.UI_CAND_BEST)
        self.best.setProperty("role", "primary")
        self.wipe = QPushButton(strings.UI_CAND_CLEAR)
        self.wipe.setProperty("role", "action")
        for button in (self.best, self.wipe):
            button.setFixedHeight(Metrics.COMMAND_H)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        footer = QHBoxLayout()
        footer.setSpacing(Metrics.S)
        footer.addWidget(self.wipe)
        footer.addWidget(self.best, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Metrics.M, Metrics.M, Metrics.M, Metrics.M)
        layout.setSpacing(Metrics.M)
        layout.addWidget(self.title)
        layout.addWidget(self.empty, 1)
        layout.addWidget(self.scroller, 1)
        layout.addLayout(footer)
        self.best.clicked.connect(self._capture_best)
        self.wipe.clicked.connect(self.clear)
        self._timer = QTimer(self)  # un solo reloj para todas las cuentas atrás
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._refresh()

    def set_all(self, items: list[Candidate]) -> None:
        """Sustituye la lista entera (al conectar)."""
        for id in list(self.rows):
            self._drop(id)
        for item in items:
            self.show_candidate(item, announce=False)

    def show_candidate(self, candidate: Candidate, announce: bool = True) -> None:
        """Añade o actualiza una fila; avisa cuando pasa a válido."""
        before = self.items.get(candidate.id)
        self.items[candidate.id] = candidate
        row = self.rows.get(candidate.id)
        if row is None:
            row = CandidateRow(candidate)
            row.download.connect(self.download)
            row.copy.connect(self.copy)
            self.rows[candidate.id] = row
            self.column.insertWidget(0, row)
        else:
            row.update_from(candidate)
        became_valid = candidate.status == "valid" and (
            before is None or before.status != "valid"
        )
        self._refresh()
        if announce and became_valid:
            self.title.pulse()
            self.new_valid.emit()

    def clear_all(self) -> None:
        for id in list(self.rows):
            self._drop(id)
        self._refresh()

    def valid_count(self) -> int:
        return sum(1 for c in self.items.values() if c.status == "valid")

    def showEvent(self, event: object) -> None:
        super().showEvent(event)  # type: ignore[arg-type]
        self._timer.start()

    def hideEvent(self, event: object) -> None:
        super().hideEvent(event)  # type: ignore[arg-type]
        self._timer.stop()

    def _drop(self, id: str) -> None:
        row = self.rows.pop(id)
        self.items.pop(id, None)
        self.column.removeWidget(row)
        row.deleteLater()

    def _capture_best(self) -> None:
        found = best_of(list(self.items.values()))
        if found is not None:
            self.download.emit(found.id)

    def _tick(self) -> None:
        now = datetime.now(UTC)
        for row in self.rows.values():
            row.tick(now)

    def _refresh(self) -> None:
        has = bool(self.rows)
        self.empty.setVisible(not has)
        self.scroller.setVisible(has)
        self.best.setEnabled(best_of(list(self.items.values())) is not None)
        self.wipe.setEnabled(has)
