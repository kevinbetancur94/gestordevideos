"""Descargas de muestra para las pruebas y las capturas de la tarjeta."""

from datetime import UTC, datetime
from typing import Any

from core.api_schema import ApiError, Download
from core.contracts import ErrorCode, JobState, Progress

PROGRESS = Progress(
    downloaded_bytes=260_000_000,
    total_bytes=412_000_000,
    speed_bps=12_400_000,
    eta_s=192,
    elapsed_s=3725,
)
LONG = "Un título larguísimo que no cabe en la tarjeta ni de broma " * 3


def download(id: str = "a", **changes: Any) -> Download:
    base: dict[str, Any] = {
        "id": id,
        "url": f"https://fake.test/{id}",
        "title": "Paseo por la montaña",
        "site": "fake.test",
        "state": JobState.DOWNLOADING,
        "paused": False,
        "dismissed": False,
        "is_live": False,
        "quality": "1080p",
        "path": None,
        "size_bytes": 412_000_000,
        "duration_s": None,
        "thumbnail_url": None,
        "error": None,
        "progress": PROGRESS,
        "created_at": datetime(2026, 11, 29, 12, tzinfo=UTC),
        "finished_at": None,
    }
    return Download(**(base | changes))


def failed(code: ErrorCode, id: str = "f") -> Download:
    return download(id, state=JobState.FAILED, progress=None, error=ApiError(code=code))


STATES: dict[str, Download] = {
    "descargando": download(title=LONG),
    "resolviendo": download(state=JobState.RESOLVING, progress=None),
    "en-cola": download(state=JobState.QUEUED, progress=None),
    "pausada": download(state=JobState.QUEUED, paused=True),
    "procesando": download(state=JobState.PROCESSING),
    "completada": download(state=JobState.COMPLETED, progress=None),
    "cancelada": download(state=JobState.CANCELED, progress=None),
    "en-vivo": download(is_live=True, size_bytes=None),
}
