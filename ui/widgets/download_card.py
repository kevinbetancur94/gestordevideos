"""Tarjeta de descarga: 112 px de alto y cuatro filas (anexo §8).

Solo muestra y avisa: qué hace cada acción lo decide la vista.
"""

from collections.abc import Sequence

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QEnterEvent, QFocusEvent, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import strings
from core.api_schema import Download
from core.contracts import ErrorCode, JobState, Progress
from ui import formatting
from ui.anim import AnimationClock
from ui.fonts import mono, text
from ui.metrics import Metrics
from ui.widgets.card_parts import Actions, ElidedLabel, RecDot
from ui.widgets.error_actions import Action, ErrorActions
from ui.widgets.progress_bar import ProgressBar
from ui.widgets.sparkline import Sparkline
from ui.widgets.status_pill import tone_of
from ui.widgets.thumbnail import Thumbnail

_TEXTS = {
    JobState.QUEUED: strings.UI_CARD_QUEUED,
    JobState.RESOLVING: strings.UI_CARD_RESOLVING,
    JobState.PROCESSING: strings.UI_CARD_PROCESSING,
    JobState.COMPLETED: strings.UI_CARD_COMPLETED,
    JobState.CANCELED: strings.UI_CARD_CANCELED,
}


def fraction(download: Download) -> float | None:
    """Avance de 0 a 1; `None` si no se puede saber."""
    if download.state is JobState.COMPLETED:
        return 1.0
    progress = download.progress
    if progress is None:
        return None if download.state is JobState.RESOLVING else 0.0
    if progress.total_bytes:
        return progress.downloaded_bytes / progress.total_bytes
    if progress.segments_total:
        return (progress.segments_done or 0) / progress.segments_total
    return None


def actions_of(download: Download) -> tuple[Action, ...]:
    """Acciones de la fila del título según el estado."""
    if download.state is JobState.COMPLETED:
        return (Action.OPEN_FOLDER, Action.PLAY)
    if download.state is JobState.CANCELED:
        return (Action.RETRY,)
    if download.state is JobState.FAILED:
        return ()  # van en la fila inferior
    if download.paused:
        return (Action.RESUME, Action.CANCEL)
    if download.is_live:
        return (Action.CANCEL,)
    return (Action.PAUSE, Action.CANCEL)


def _fixed_row(height: int) -> tuple[QWidget, QHBoxLayout]:
    row = QWidget()
    row.setFixedHeight(height)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(Metrics.S)
    return row, layout


def _label(font: QFont, role: str = "secondary") -> QLabel:
    label = QLabel()
    label.setFont(font)
    label.setProperty("role", role)
    return label


class DownloadCard(QFrame):
    """Una descarga en la vista Descargas."""

    triggered = Signal(str, str)  # id de la descarga y valor de `Action`

    def __init__(self, clock: AnimationClock, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.id = ""
        self.setObjectName("downloadCard")
        self.setFixedHeight(Metrics.CARD_H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.thumbnail = Thumbnail()
        self.title = ElidedLabel()
        self.title.setFont(text(Metrics.FONT_STRONG, QFont.Weight.DemiBold))
        self.toolbar = Actions()
        self.site = _label(text(Metrics.FONT_CAPTION), "chip")
        self.details = _label(mono(Metrics.FONT_CAPTION))
        self.message = ElidedLabel()
        self.message.setFont(text(Metrics.FONT_CAPTION))
        self.message.setProperty("level", "warning")
        self.bar = ProgressBar(clock)
        self.percent = _label(mono(Metrics.FONT_CAPTION))
        self.percent.setFixedWidth(36)
        self.percent.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.rec = RecDot(clock)
        self.status = _label(mono(Metrics.FONT_CAPTION))
        self.spark = Sparkline()
        self.stop = QPushButton(strings.UI_STOP)
        self.stop.setProperty("role", "action")
        self.stop.setFont(text(Metrics.FONT_CAPTION))
        self.stop.setFixedHeight(Metrics.ROW_FOOT)
        self.errors = ErrorActions(compact_log=True)
        self._build()

        self.toolbar.triggered.connect(self._emit)
        self.errors.triggered.connect(self._emit)
        self.stop.clicked.connect(lambda: self._emit(Action.STOP.value))
        # En diferido: al perder el foco, Qt aún no sabe quién lo recibe.
        self.toolbar.focus_moved.connect(
            lambda: QTimer.singleShot(0, self._sync_reveal)
        )

    def _build(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(Metrics.M, Metrics.M, Metrics.M, Metrics.M)
        outer.setSpacing(Metrics.M)
        outer.addWidget(self.thumbnail, 0, Qt.AlignmentFlag.AlignVCenter)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        outer.addLayout(column, 1)

        title_row, layout = _fixed_row(Metrics.ROW_TITLE)
        layout.addWidget(self.title, 1)
        layout.addWidget(self.toolbar)
        meta_row, layout = _fixed_row(Metrics.ROW_META)
        layout.addWidget(self.site)
        layout.addWidget(self.details)
        layout.addWidget(self.message, 1)
        layout.addStretch()
        bar_row, layout = _fixed_row(Metrics.ROW_BAR)
        layout.addWidget(self.bar, 1)
        layout.addWidget(self.percent)
        foot_row, layout = _fixed_row(Metrics.ROW_FOOT)
        layout.addWidget(self.rec)
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addWidget(self.spark)
        layout.addWidget(self.stop)
        layout.addWidget(self.errors, 1)
        for row in (title_row, meta_row, bar_row, foot_row):
            column.addWidget(row)

    def sizeHint(self) -> QSize:
        return QSize(588, Metrics.CARD_H)

    def update_from(self, download: Download, samples: Sequence[float] = ()) -> None:
        """Refleja el estado vigente."""
        self.id = download.id
        state = download.state
        failed = state is JobState.FAILED
        live = download.is_live and state is JobState.DOWNLOADING
        downloading = state is JobState.DOWNLOADING and not download.paused
        title = download.title or download.url
        self.title.set_full(title)
        self.thumbnail.set_url(download.thumbnail_url)
        self.toolbar.set_actions(actions_of(download))

        code = None
        if failed:
            code = download.error.code if download.error else ErrorCode.UNKNOWN
        self.site.setText(download.site or "")
        self.site.setVisible(bool(download.site) and not failed)
        self.details.setText(self._details(download))
        self.details.setVisible(not failed)
        self.message.setVisible(failed)
        self.message.set_full(strings.UI_ERRORS[code] if code else "")

        value = fraction(download)
        measurable = not failed and not live
        self.bar.setVisible(measurable)
        self.bar.set_progress(value, tone_of(state, download.paused))
        shown = measurable and value is not None
        percent = strings.UI_PERCENT.format(value=min(value or 0, 1) * 100)
        self.percent.setText(percent if shown else "")
        self.percent.setVisible(measurable)

        self.rec.setVisible(live)
        self.stop.setVisible(live)
        self.status.setVisible(not failed)
        status = self._status(download)
        self.status.setText(status)
        self.spark.setVisible(downloading and not live)
        self.spark.set_samples(samples)
        self.errors.setVisible(failed)
        self.errors.set_code(code)
        self.setAccessibleName(
            strings.UI_CARD_NAME.format(
                title=title, state=strings.UI_ERRORS[code] if code else status
            )
        )

    def _details(self, download: Download) -> str:
        progress = download.progress
        size = download.size_bytes or (progress.total_bytes if progress else None)
        if download.is_live:  # lo grabado ya sale en la fila inferior
            size = None
        parts = [download.quality, formatting.size(size) if size else None]
        return " · ".join(p for p in parts if p)

    def _status(self, download: Download) -> str:
        if download.paused:
            return strings.UI_CARD_PAUSED
        if download.state is not JobState.DOWNLOADING:
            return _TEXTS.get(download.state, "")
        progress = download.progress or Progress(downloaded_bytes=0)
        if download.is_live:
            parts = [
                formatting.clock(progress.elapsed_s),
                formatting.size(progress.downloaded_bytes),
            ]
        else:
            parts = [formatting.speed(progress.speed_bps or 0)]
            if progress.eta_s is not None:
                eta = formatting.clock(progress.eta_s)
                parts.append(strings.UI_ETA.format(time=eta))
        return " · ".join(parts)

    def _emit(self, action: str) -> None:
        self.triggered.emit(self.id, action)

    def _sync_reveal(self) -> None:
        focused = self.hasFocus() or self.toolbar.has_focus()
        self._reveal(focused or self.underMouse())

    def _reveal(self, on: bool) -> None:
        """Acciones y miniatura nítida: cursor o foco."""
        self.toolbar.reveal(on)
        self.thumbnail.set_revealed(on)

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        self._reveal(True)

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self._reveal(self.hasFocus() or self.toolbar.has_focus())

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self._reveal(True)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        QTimer.singleShot(0, self, self._sync_reveal)
