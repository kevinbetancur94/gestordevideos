"""Descargas que muestra la interfaz, alimentadas por la API.

El progreso se agrupa: cada descarga avisa como mucho cuatro veces por segundo,
aunque lleguen más eventos. Los cambios de estado avisan al momento.
"""

import time
from collections.abc import Callable, Iterable
from enum import Enum, auto

from PySide6.QtCore import QObject, QTimer, Signal

from core.api_schema import Download, DownloadEvent, ProgressEvent, RemovedEvent
from core.contracts import JobState
from ui.metrics import Metrics

FLUSH_MS = 250
RECENT_COMPLETED = 20
ACTIVE = (JobState.RESOLVING, JobState.DOWNLOADING, JobState.PROCESSING)


class Filter(Enum):
    """Chips de la vista Descargas."""

    ALL = auto()
    ACTIVE = auto()
    QUEUED = auto()
    COMPLETED = auto()
    FAILED = auto()


def matches(download: Download, wanted: Filter) -> bool:
    """Las pausadas cuentan como en cola."""
    if wanted is Filter.ACTIVE:
        return download.state in ACTIVE
    states = {
        Filter.QUEUED: JobState.QUEUED,
        Filter.COMPLETED: JobState.COMPLETED,
        Filter.FAILED: JobState.FAILED,
    }
    return wanted is Filter.ALL or download.state is states[wanted]


class DownloadListModel(QObject):
    """Estado de las descargas y muestras de velocidad."""

    changed = Signal(str)  # una descarga cambió y sigue en el modelo
    listed = Signal()  # cambió qué descargas hay o a qué filtro pertenecen

    def __init__(
        self,
        parent: QObject | None = None,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__(parent)
        self._now = now
        self._items: dict[str, Download] = {}
        self.loaded = False  # ya llegó la primera lista desde la API
        self._samples: dict[str, list[float]] = {}
        self._sampled: dict[str, float] = {}
        self._cleared: set[str] = set()
        self._pending: set[str] = set()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(FLUSH_MS)
        self._timer.timeout.connect(self.flush)

    def get(self, id: str) -> Download | None:
        return self._items.get(id)

    def samples(self, id: str) -> list[float]:
        return list(self._samples.get(id, ()))

    def load(self, downloads: Iterable[Download]) -> None:
        """Sustituye todo, al arrancar o al reconectar."""
        self.loaded = True
        self._items = {d.id: d for d in downloads}
        for id in [i for i in self._samples if i not in self._items]:
            self._forget(id)
        self._pending.clear()
        self.listed.emit()

    def insert(self, download: Download) -> None:
        """Alta o cambio conocido por una respuesta, sin esperar al evento."""
        self._download(download)

    def apply(self, event: object) -> None:
        """Aplica un evento del WebSocket; otros tipos se ignoran."""
        if isinstance(event, ProgressEvent):
            self._progress(event)
        elif isinstance(event, DownloadEvent):
            self._download(event.download)
        elif isinstance(event, RemovedEvent) and event.id in self._items:
            del self._items[event.id]
            self._forget(event.id)
            self.listed.emit()

    def visible(self, wanted: Filter = Filter.ALL) -> list[Download]:
        """Lo que va en Descargas, de lo más reciente a lo más antiguo."""
        ordered = sorted(self._items.values(), key=lambda d: d.created_at, reverse=True)
        completed = [
            d
            for d in ordered
            if d.state is JobState.COMPLETED and d.id not in self._cleared
        ]
        completed.sort(key=lambda d: d.finished_at or d.created_at, reverse=True)
        recent = {d.id for d in completed[:RECENT_COMPLETED]}
        return [
            d
            for d in ordered
            if not d.dismissed
            and d.state is not JobState.CANCELED
            and (d.state is not JobState.COMPLETED or d.id in recent)
            and matches(d, wanted)
        ]

    def counts(self) -> dict[Filter, int]:
        shown = self.visible()
        return {f: sum(matches(d, f) for d in shown) for f in Filter}

    def clear_completed(self) -> None:
        """Solo en pantalla: siguen en el historial."""
        self._cleared.update(
            d.id for d in self._items.values() if d.state is JobState.COMPLETED
        )
        self.listed.emit()

    def total_speed(self) -> float:
        return sum(
            d.progress.speed_bps or 0
            for d in self._items.values()
            if d.state is JobState.DOWNLOADING and d.progress
        )

    def busy(self) -> list[Download]:
        """Descargas en curso o esperando turno (pausadas incluidas)."""
        return [
            d
            for d in self._items.values()
            if d.state in ACTIVE or d.state is JobState.QUEUED
        ]

    def busy_count(self) -> int:
        """Descargas en curso o esperando turno."""
        return sum(
            d.state in ACTIVE or d.state is JobState.QUEUED
            for d in self._items.values()
        )

    def active_count(self) -> int:
        return sum(d.state in ACTIVE for d in self._items.values())

    def flush(self) -> None:
        """Entrega los avisos de progreso acumulados."""
        pending, self._pending = self._pending, set()
        for id in pending:
            if id in self._items:
                self.changed.emit(id)

    def _progress(self, event: ProgressEvent) -> None:
        download = self._items.get(event.id)
        if download is None:
            return
        self._items[event.id] = download.model_copy(update={"progress": event.progress})
        if event.progress.speed_bps is not None:
            self._sample(event.id, event.progress.speed_bps)
        self._pending.add(event.id)
        if not self._timer.isActive():
            self._timer.start()

    def _sample(self, id: str, speed: float) -> None:
        now = self._now()
        if now - self._sampled.get(id, float("-inf")) < 1:
            return
        self._sampled[id] = now
        samples = self._samples.setdefault(id, [])
        samples.append(speed)
        del samples[: -Metrics.SPARK_SAMPLES]

    def _download(self, download: Download) -> None:
        old = self._items.get(download.id)
        if old and download.progress is None and download.state in ACTIVE:
            download = download.model_copy(update={"progress": old.progress})
        if download.state is not JobState.COMPLETED:
            self._cleared.discard(download.id)
        self._items[download.id] = download
        self._pending.discard(download.id)
        moved = old is None or (old.state, old.dismissed) != (
            download.state,
            download.dismissed,
        )
        if moved:
            self.listed.emit()
        self.changed.emit(download.id)

    def _forget(self, id: str) -> None:
        self._samples.pop(id, None)
        self._sampled.pop(id, None)
        self._cleared.discard(id)
