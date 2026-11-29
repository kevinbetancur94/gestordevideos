"""Base de datos que avisa de cada cambio, para los eventos de la API."""

from collections.abc import Callable
from pathlib import Path

from core.contracts import DownloadSpec, ErrorCode, JobState
from core.storage.database import Database, JobRecord


class ObservedDatabase(Database):
    """Mismas operaciones; los avisos salen después de guardar."""

    def __init__(
        self,
        path: Path,
        on_change: Callable[[JobRecord], None],
        on_remove: Callable[[str], None],
    ) -> None:
        super().__init__(path)
        self._on_change, self._on_remove = on_change, on_remove

    def add(self, spec: DownloadSpec, url_normalized: str, domain: str) -> JobRecord:
        """Encola y avisa."""
        job = super().add(spec, url_normalized, domain)
        self._on_change(job)
        return job

    def update(self, job_id: str, **fields: str | float | None) -> JobRecord:
        """Actualiza y avisa."""
        job = super().update(job_id, **fields)
        self._on_change(job)
        return job

    def set_state(
        self,
        job_id: str,
        target: JobState,
        error_code: ErrorCode | None = None,
        error_detail: str | None = None,
    ) -> JobRecord:
        """Cambia de estado y avisa."""
        job = super().set_state(job_id, target, error_code, error_detail)
        self._on_change(job)
        return job

    def delete(self, job_id: str) -> bool:
        """Borra y avisa."""
        deleted = super().delete(job_id)
        if deleted:
            self._on_remove(job_id)
        return deleted
