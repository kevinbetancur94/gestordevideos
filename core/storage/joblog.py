"""Registro de cada descarga, exportable y siempre redactado."""

import re
from datetime import UTC, datetime
from pathlib import Path

from core.auth.redact import redact

_JOB_ID = re.compile(r"[0-9a-f]{32}")


class JobLog:
    """Un archivo de texto por descarga."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def path(self, job_id: str) -> Path:
        """Ruta del registro."""
        if not _JOB_ID.fullmatch(job_id):
            raise ValueError("identificador de descarga no válido")
        return self.folder / f"{job_id}.log"

    def write(self, job_id: str, message: str) -> None:
        """Añade una entrada con hora UTC. Todo pasa por `redact`."""
        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        self.folder.mkdir(parents=True, exist_ok=True)
        with self.path(job_id).open("a", encoding="utf-8") as file:
            file.write(f"{stamp} {redact(message)}\n")

    def read(self, job_id: str) -> str:
        """Contenido completo, para mostrar o exportar."""
        try:
            return self.path(job_id).read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def delete(self, job_id: str) -> None:
        """Borra el registro."""
        self.path(job_id).unlink(missing_ok=True)
