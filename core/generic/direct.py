"""Descarga de un archivo directo (mp4, webm...) con reanudación por rango.

Escribe en `media.part` y renombra al terminar. `direct.json` guarda el ETag y el
tamaño para saber si el servidor cambió el archivo entre una vez y otra.
"""

import json
import time
from collections.abc import Callable
from pathlib import Path

from core.contracts import CancelToken, EngineError, ErrorCode, Progress
from core.engine.download import DownloadCanceled
from core.generic.http import CHUNK, Fetcher

TYPES = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/x-matroska": ".mkv",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
    "audio/ogg": ".ogg",
    "audio/webm": ".weba",
    "video/quicktime": ".mov",
}
SUFFIXES = {".mp4", ".webm", ".mkv", ".mp3", ".m4a", ".aac", ".ogg", ".mov", ".flv"}


def extension_for(url_path: str, content_type: str | None, head: bytes) -> str:
    """Por tipo MIME, luego por la ruta y, si no, por los primeros bytes."""
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime in TYPES:
        return TYPES[mime]
    suffix = Path(url_path).suffix.lower()
    if suffix in SUFFIXES:
        return suffix
    if head[4:8] == b"ftyp":
        return ".mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return ".webm"
    return ".mp4"


def looks_like_media(content_type: str | None, head: bytes) -> bool:
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime.startswith(("video/", "audio/")) and "mpegurl" not in mime:
        return True
    return head[4:8] == b"ftyp" or head[:4] == b"\x1a\x45\xdf\xa3" or head[:3] == b"ID3"


def download_direct(
    fetcher: Fetcher,
    url: str,
    folder: Path,
    cancel: CancelToken,
    report: Callable[[Progress], None],
    extension: str,
    etag: str | None,
    size: int | None,
) -> Path:
    """Devuelve `media<ext>`; ante un corte, reanuda desde donde quedó."""
    folder.mkdir(parents=True, exist_ok=True)
    part, meta = folder / "media.part", folder / "direct.json"
    previous = _read(meta)
    if previous.get("etag") != etag or previous.get("size") != size:
        part.unlink(missing_ok=True)  # otro archivo: se empieza de cero
    meta.write_text(json.dumps({"etag": etag, "size": size}))
    started = time.monotonic()
    first = part.stat().st_size if part.exists() else 0

    def once() -> None:
        have = part.stat().st_size if part.exists() else 0
        with fetcher.open(url, start=have) as response:
            resumed = have > 0 and response.status_code == 206
            mode = "ab" if resumed else "wb"
            written = have if resumed else 0
            with part.open(mode) as out:
                for chunk in response.iter_bytes(CHUNK):
                    if cancel.is_set():
                        raise DownloadCanceled
                    fetcher.throttle.wait(len(chunk))
                    out.write(chunk)
                    written += len(chunk)
                    _tell(report, written, size, first, started)

    fetcher.retrying(once, cancel)
    final = part.stat().st_size
    if size and final != size:
        raise EngineError(ErrorCode.INTEGRITY_FAILED, f"{final} de {size} bytes")
    target = folder / f"media{extension}"
    part.replace(target)
    return target


def _read(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _tell(
    report: Callable[[Progress], None],
    done: int,
    total: int | None,
    first: int,
    started: float,
) -> None:
    elapsed = time.monotonic() - started
    speed = (done - first) / elapsed if elapsed > 0.2 else None
    eta = (total - done) / speed if speed and total else None
    report(
        Progress(
            downloaded_bytes=done,
            total_bytes=total,
            speed_bps=speed,
            eta_s=eta,
            elapsed_s=elapsed,
        )
    )
