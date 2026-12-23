"""Descarga de piezas (segmentos HLS, DASH, rangos) en paralelo y reanudable.

Cada pieza se escribe en `.part` y se renombra al terminar, así que un archivo
final existe solo si está completo: reanudar es saltar las que ya están. El
nombre lleva un hash de la URL y el rango, de modo que si la lista cambia, las
piezas que siguen siendo las mismas se reutilizan y el resto se baja de nuevo.
"""

import hashlib
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from core.contracts import CancelToken, EngineError, ErrorCode, Progress
from core.engine.download import DownloadCanceled
from core.generic.http import Fetcher
from core.generic.playlist import ByteRange, Key, iv_for


@dataclass(frozen=True)
class Piece:
    """Una descarga: dónde está, cómo se llama en disco y si va cifrada."""

    index: int  # posición en el orden final
    sequence: int  # número de secuencia (IV por defecto)
    url: str
    span: ByteRange | None = None
    key: Key | None = None
    duration: float = 0.0

    @property
    def filename(self) -> str:
        # sin la query: los tokens rotan y la pieza sigue siendo la misma
        key = self.key.uri.split("?")[0] if self.key else None
        tag = f"{self.url.split('?')[0]}|{self.span}|{key}"
        return f"{self.index:08d}-{hashlib.sha1(tag.encode()).hexdigest()[:8]}.seg"


class KeyCache:
    """Claves por URI, pedidas una sola vez y con las mismas cabeceras."""

    def __init__(self, fetcher: Fetcher, cancel: CancelToken) -> None:
        self._fetcher, self._cancel = fetcher, cancel
        self._keys: dict[str, bytes] = {}
        self._lock = threading.Lock()

    def get(self, uri: str) -> bytes:
        with self._lock:
            if uri not in self._keys:
                body, _ = self._fetcher.get(uri, self._cancel, limit=4096)
                if len(body) != 16:
                    raise EngineError(ErrorCode.UNSUPPORTED_URL, "clave AES no válida")
                self._keys[uri] = body
            return self._keys[uri]


def decrypt(data: bytes, key: bytes, iv: bytes) -> bytes:
    """AES-128-CBC con relleno PKCS#7."""
    if not data or len(data) % 16:
        raise EngineError(ErrorCode.INTEGRITY_FAILED, "segmento cifrado truncado")
    plain = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    out = plain.update(data) + plain.finalize()
    pad = out[-1]
    if not 1 <= pad <= 16 or out[-pad:] != bytes([pad]) * pad:
        raise EngineError(ErrorCode.INTEGRITY_FAILED, "relleno de segmento inválido")
    return out[:-pad]


class Tracker:
    """Avance agregado entre hilos, con velocidad y ETA."""

    def __init__(
        self, total: int | None, report: Callable[[Progress], None], done: int = 0
    ):
        self.total, self.done, self.bytes = total, done, 0
        self._report, self._start = report, time.monotonic()
        self._recent: deque[tuple[float, int]] = deque(maxlen=20)
        self._lock = threading.Lock()

    def add(self, size: int, finished: bool = False) -> None:
        with self._lock:
            self.bytes += size
            self.done += finished
            now = time.monotonic()
            self._recent.append((now, self.bytes))
            speed = None
            if len(self._recent) > 1 and now > self._recent[0][0]:
                speed = (self.bytes - self._recent[0][1]) / (now - self._recent[0][0])
            elapsed = now - self._start
            eta = None
            if self.total is not None and self.done and self.total > self.done:
                eta = elapsed / self.done * (self.total - self.done)
            snapshot = Progress(
                downloaded_bytes=self.bytes,
                speed_bps=speed,
                eta_s=eta,
                segments_done=self.done,
                segments_total=self.total,
                elapsed_s=elapsed,
            )
        self._report(snapshot)


def fetch_piece(
    piece: Piece,
    folder: Path,
    fetcher: Fetcher,
    keys: KeyCache,
    cancel: CancelToken,
    tracker: Tracker,
) -> Path:
    """Baja una pieza (si falta), la descifra y la deja en su sitio."""
    target = folder / piece.filename
    if target.exists():
        return target
    data, _ = fetcher.get(piece.url, cancel, piece.span)
    if piece.key:
        iv = iv_for(piece.key, piece.sequence)
        data = decrypt(data, keys.get(piece.key.uri), iv)
    partial = target.with_suffix(".part")
    partial.write_bytes(data)
    partial.replace(target)
    tracker.add(len(data), finished=True)
    return target


def fetch_all(
    pieces: list[Piece],
    folder: Path,
    fetcher: Fetcher,
    cancel: CancelToken,
    concurrency: int,
    tracker: Tracker,
    guard: Callable[[Callable[[Piece], Path]], Callable[[Piece], Path]] | None = None,
) -> list[Path]:
    """Todas las piezas en orden; con `concurrency` conexiones a la vez."""
    folder.mkdir(parents=True, exist_ok=True)
    keys = KeyCache(fetcher, cancel)

    def plain(piece: Piece) -> Path:
        return fetch_piece(piece, folder, fetcher, keys, cancel, tracker)

    job = guard(plain) if guard else plain
    pending = deque(pieces)
    running: dict[Future[Path], Piece] = {}
    done: dict[int, Path] = {}
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        try:
            while pending or running:
                while pending and len(running) < concurrency:
                    piece = pending.popleft()
                    running[pool.submit(job, piece)] = piece
                finished, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in finished:
                    piece = running.pop(future)
                    done[piece.index] = future.result()  # propaga el primer fallo
                if cancel.is_set():
                    raise DownloadCanceled
        except BaseException:
            for future in running:
                future.cancel()
            raise
    return [done[p.index] for p in pieces]
