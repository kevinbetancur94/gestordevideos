"""Descarga de un archivo directo (mp4, webm...) con reanudación por rango.

Escribe en `media.part` y renombra al terminar. `direct.json` guarda el ETag y el
tamaño para saber si el servidor cambió el archivo entre una vez y otra.
"""

import json
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.contracts import CancelToken, EngineError, ErrorCode, Progress
from core.engine.download import DownloadCanceled
from core.generic.http import CHUNK, Fetcher
from core.generic.playlist import ByteRange

MULTI_MIN_BYTES = 8 * 1024 * 1024  # por debajo, una conexión basta
SLICE_BYTES = 4 * 1024 * 1024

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
    connections: int = 1,
    ranges: bool = False,
) -> Path:
    """Devuelve `media<ext>`; ante un corte, reanuda desde donde quedó.

    Si el servidor admite rangos y el archivo es grande, lo baja con varias
    conexiones a la vez (muchos servidores limitan cada conexión, no la cuenta).
    Si el servidor ignora el rango, vuelve a una sola conexión.
    """
    folder.mkdir(parents=True, exist_ok=True)
    if ranges and size and size >= MULTI_MIN_BYTES and connections > 1:
        try:
            return _download_multi(
                fetcher, url, folder, cancel, report, extension, etag, size, connections
            )
        except _NoRanges:
            pass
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


class _NoRanges(Exception):
    """El servidor respondió con el archivo entero a una petición de rango."""


def _download_multi(
    fetcher: Fetcher,
    url: str,
    folder: Path,
    cancel: CancelToken,
    report: Callable[[Progress], None],
    extension: str,
    etag: str | None,
    size: int,
    connections: int,
) -> Path:
    part, meta = folder / "media.multi", folder / "multi.json"
    slices = [
        ByteRange(min(SLICE_BYTES, size - at), at) for at in range(0, size, SLICE_BYTES)
    ]
    previous = _read(meta)
    raw = previous.get("done")
    listed = raw if isinstance(raw, list) else []
    same = (
        previous.get("etag") == etag
        and previous.get("size") == size
        and part.exists()
        and part.stat().st_size == size
        and isinstance(raw, list)
    )
    done: set[int] = {i for i in listed if isinstance(i, int)} if same else set()
    if not same:
        with part.open("wb") as handle:
            handle.truncate(size)  # hueco final
    lock = threading.Lock()
    recent: deque[tuple[float, int]] = deque(maxlen=20)
    state = {"bytes": sum(slices[i].length for i in done)}
    started = time.monotonic()

    def save() -> None:
        meta.write_text(json.dumps({"etag": etag, "size": size, "done": sorted(done)}))

    def advance(count: int) -> None:
        with lock:
            state["bytes"] += count
            now = time.monotonic()
            recent.append((now, state["bytes"]))
            speed = None
            if len(recent) > 1 and now > recent[0][0]:
                speed = (state["bytes"] - recent[0][1]) / (now - recent[0][0])
            eta = (size - state["bytes"]) / speed if speed else None
            snapshot = Progress(
                downloaded_bytes=state["bytes"],
                total_bytes=size,
                speed_bps=speed,
                eta_s=eta,
                elapsed_s=now - started,
            )
        report(snapshot)

    def fetch(index: int) -> None:
        span = slices[index]

        def once() -> None:
            with fetcher.open(url, span) as response:
                if response.status_code != 206:
                    raise _NoRanges
                at = span.offset
                with part.open("r+b") as out:
                    out.seek(at)
                    for chunk in response.iter_bytes(CHUNK):
                        if cancel.is_set():
                            raise DownloadCanceled
                        fetcher.throttle.wait(len(chunk))
                        out.write(chunk)
                        at += len(chunk)
                        advance(len(chunk))
            if at - span.offset != span.length:
                raise EngineError(ErrorCode.INTEGRITY_FAILED, f"trozo {index} corto")

        fetcher.retrying(once, cancel)
        with lock:
            done.add(index)
            save()

    save()
    todo = [i for i in range(len(slices)) if i not in done]
    with ThreadPoolExecutor(max_workers=connections) as pool:
        futures = [pool.submit(fetch, i) for i in todo]
        try:
            for future in futures:
                future.result()
        except BaseException:
            for future in futures:
                future.cancel()
            raise
    target = folder / f"media{extension}"
    part.replace(target)
    meta.unlink(missing_ok=True)
    return target
