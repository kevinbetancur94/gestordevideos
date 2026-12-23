"""Historial compartido entre PCs por una carpeta sincronizada (sin servidor).

Cada PC escribe solo su archivo `historial-<PC>.jsonl` (un escritor por archivo, así
Syncthing, OneDrive o Drive no tienen conflictos). Solo el PC principal lee los de
las demás. Se comparten metadatos: nunca cabeceras, cookies, rutas ni registros, y
la URL sale sin credenciales ni parámetros secretos.
"""

import json
import os
import re
import socket
from datetime import datetime
from pathlib import Path

from core.api_schema import ApiError, Download
from core.contracts import ErrorCode, JobState
from core.metadata.files import public_url

PREFIX, SUFFIX = "historial-", ".jsonl"
FINAL = (JobState.COMPLETED, JobState.FAILED, JobState.CANCELED)
VERSION = 1


def device_name(configured: str) -> str:
    """El nombre pedido o, si está vacío, el del equipo."""
    return configured.strip() or socket.gethostname()


def file_stem(device: str) -> str:
    return re.sub(r"[^\w.-]+", "-", device).strip("-") or "pc"


def remote_id(device: str, job_id: str) -> str:
    """Id propio de una descarga ajena: no choca con los locales."""
    return f"{device}:{job_id}"


def is_remote_id(job_id: str) -> bool:
    return ":" in job_id


def _line(download: Download, device: str) -> dict[str, object]:
    return {
        "v": VERSION,
        "id": download.id,
        "device": device,
        "url": public_url(download.url),
        "title": download.title,
        "site": download.site,
        "state": download.state.value,
        "quality": download.quality,
        "size_bytes": download.size_bytes,
        "duration_s": download.duration_s,
        "error_code": download.error.code.value if download.error else None,
        "file": Path(download.path).name if download.path else None,
        "created_at": download.created_at.isoformat(),
        "finished_at": download.finished_at.isoformat()
        if download.finished_at
        else None,
    }


class ShareWriter:
    """Añade líneas al archivo de este PC."""

    def __init__(self, folder: Path, device: str) -> None:
        self.folder, self.device = folder, device
        self.path = folder / f"{PREFIX}{file_stem(device)}{SUFFIX}"
        self._written: dict[str, tuple[str, str | None]] = {}

    def _append(self, row: dict[str, object]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")

    def record(self, download: Download) -> bool:
        """Una línea por descarga que llega a un estado final (o lo cambia)."""
        if download.state not in FINAL:
            return False
        signature = (download.state.value, str(download.finished_at))
        if self._written.get(download.id) == signature:
            return False
        self._append(_line(download, self.device))
        self._written[download.id] = signature
        return True

    def forget(self, job_id: str) -> None:
        """Lápida: borrada del historial de este PC."""
        self._written.pop(job_id, None)
        self._append(
            {"v": VERSION, "id": job_id, "device": self.device, "deleted": True}
        )


class ShareReader:
    """Lee los archivos de los demás PCs (con caché por fecha y tamaño)."""

    def __init__(self, folder: Path, own_device: str) -> None:
        self.folder, self.own = folder, file_stem(own_device)
        self._cache: dict[Path, tuple[tuple[int, int], list[Download]]] = {}

    def items(self) -> list[Download]:
        """Descargas ajenas, la última línea por id; sin lápidas."""
        if not self.folder.is_dir():
            return []
        found: dict[str, Download] = {}
        for path in sorted(self.folder.glob(f"{PREFIX}*{SUFFIX}")):
            if path.name == f"{PREFIX}{self.own}{SUFFIX}":
                continue
            for download in self._read(path):
                found[download.id] = download
        return list(found.values())

    def _read(self, path: Path) -> list[Download]:
        try:
            stat = path.stat()
        except OSError:
            return []
        stamp = (stat.st_mtime_ns, stat.st_size)
        cached = self._cache.get(path)
        if cached and cached[0] == stamp:
            return cached[1]
        last: dict[str, Download | None] = {}
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return []
        for raw in text.splitlines():
            try:
                row = json.loads(raw)
                last[remote_id(row["device"], row["id"])] = (
                    None if row.get("deleted") else _download(row)
                )
            except (ValueError, KeyError, TypeError, AttributeError):
                continue  # una línea rota no tumba el resto
        items = [d for d in last.values() if d is not None]
        self._cache[path] = (stamp, items)
        return items


def _download(row: dict[str, object]) -> Download:
    code = row.get("error_code")
    finished = row.get("finished_at")
    return Download(
        id=remote_id(str(row["device"]), str(row["id"])),
        url=str(row["url"]),
        title=_text(row.get("title")),
        site=_text(row.get("site")),
        state=JobState(str(row["state"])),
        paused=False,
        dismissed=False,
        is_live=False,
        quality=_text(row.get("quality")),
        path=None,
        size_bytes=_number(row.get("size_bytes"), int),
        duration_s=_number(row.get("duration_s"), float),
        thumbnail_url=None,
        error=ApiError(code=ErrorCode(str(code))) if code else None,
        progress=None,
        created_at=datetime.fromisoformat(str(row["created_at"])),
        finished_at=datetime.fromisoformat(str(finished)) if finished else None,
        device=str(row["device"]),
    )


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _number(value: object, kind: type[int] | type[float]) -> int | float | None:
    return kind(value) if isinstance(value, int | float) else None


class Hidden:
    """Descargas ajenas que el usuario quitó de su vista (no se borran de su PC)."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def ids(self) -> set[str]:
        try:
            return {str(i) for i in json.loads(self.path.read_text(encoding="utf-8"))}
        except (OSError, ValueError, TypeError):
            return set()

    def add(self, job_id: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(sorted(self.ids() | {job_id})), encoding="utf-8")
        os.replace(temp, self.path)
