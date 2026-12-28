"""Descarga y caché de miniaturas, siempre fuera del hilo de la interfaz."""

import hashlib
import ipaddress
import socket
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtGui import QImage

from core.tools import locate

MAX_BYTES = 5_000_000
TIMEOUT_S = 5.0
KEEP = 300  # miniaturas en memoria; nada se guarda en disco
THREADS = 10
PER_HOST = 6  # descargas simultáneas a un mismo servidor
BACKOFF_S = 0.25
LOG_MAX = 200_000  # bytes del registro de fallos antes de empezar de nuevo
ATTEMPTS = 2  # intentos por descarga
MAX_REDIRECTS = 3
RETRY_AFTER_S = 45.0  # una URL que falló se vuelve a pedir pasado este tiempo
MAX_TRIES = 3  # y no más veces que estas, para no insistir con una imagen muerta
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
Fetch = Callable[[str], bytes | None]
_REAL_CLIENT = httpx.Client
_shared_client: httpx.Client | None = None
_client_lock = threading.Lock()


def _ip_allowed(raw: str) -> bool:
    address = ipaddress.ip_address(raw.split("%")[0])
    address = getattr(address, "ipv4_mapped", None) or address
    return bool(address.is_global and not address.is_multicast)


def allowed(url: str) -> bool:
    """Solo http/https y sin apuntar a la propia máquina ni a redes privadas."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host or host == "localhost":
        return False
    try:
        return _ip_allowed(host)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return True
    return all(_ip_allowed(str(info[4][0])) for info in infos)


def _headers(url: str, referer: bool = True) -> dict[str, str]:
    """Como un navegador; sin `image/avif` porque Qt no decodifica AVIF."""
    parts = urlsplit(url)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "image/jpeg,image/png,image/webp;q=0.9,*/*;q=0.5",
    }
    if referer:
        headers["Referer"] = f"{parts.scheme}://{parts.netloc}/"
    return headers


def _http_client() -> tuple[httpx.Client, bool]:
    """Cliente compartido con keep-alive (en pruebas usa el cliente sustituido)."""
    global _shared_client
    if httpx.Client is not _REAL_CLIENT:
        return httpx.Client(
            trust_env=False, timeout=TIMEOUT_S, follow_redirects=False
        ), True
    with _client_lock:
        if _shared_client is None or _shared_client.is_closed:
            _shared_client = _REAL_CLIENT(
                trust_env=False,
                timeout=TIMEOUT_S,
                follow_redirects=False,
                limits=httpx.Limits(max_connections=24, max_keepalive_connections=12),
            )
        return _shared_client, False


def _decode_avif(data: bytes) -> bytes:
    """Convierte AVIF/HEIF a JPEG con ffmpeg (archivo temporal para soportar seek)."""
    ffmpeg = locate("ffmpeg")
    if not ffmpeg:
        return data
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".avif", delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        done = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(tmp_path),
                "-frames:v",
                "1",
                "-f",
                "image2pipe",
                "-vcodec",
                "mjpeg",
                "pipe:1",
            ],
            capture_output=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return data
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return done.stdout if done.returncode == 0 and done.stdout else data


FAILURES: dict[
    str, str
] = {}  # url -> por qué no se pudo; lo lee el cargador para el registro
_FAILURES_MAX = 600
_failures_lock = threading.Lock()
_host_slots: dict[str, threading.Semaphore] = {}
_slots_lock = threading.Lock()


def _record_failure(url: str, reason: str) -> None:
    with _failures_lock:
        FAILURES[url] = reason
        while len(FAILURES) > _FAILURES_MAX:
            FAILURES.pop(next(iter(FAILURES)))


def _clear_failure(url: str) -> None:
    with _failures_lock:
        FAILURES.pop(url, None)


def _get_failure(url: str) -> str | None:
    with _failures_lock:
        return FAILURES.get(url)


def _slot(url: str) -> threading.Semaphore:
    """Como mucho `PER_HOST` descargas a la vez por servidor: más suele dar 429."""
    host = (urlsplit(url).hostname or "").lower()
    with _slots_lock:
        return _host_slots.setdefault(host, threading.Semaphore(PER_HOST))


def download(url: str) -> bytes | None:
    """Descarga la imagen o `None` si no se puede (el motivo queda en `FAILURES`).

    Sigue hasta `MAX_REDIRECTS` redirecciones, comprobando cada destino con `allowed`
    (un servidor no puede mandarnos a la red local). Reintenta una vez, y el segundo
    intento va sin `Referer`: algunos servidores rechazan el de otro sitio.
    """
    if not allowed(url):
        _record_failure(url, "dirección no permitida")
        return None
    reason = ""
    with _slot(url):
        for attempt in range(ATTEMPTS):
            if attempt:
                time.sleep(BACKOFF_S)
            target = (
                url.split("?", 1)[0]
                if attempt and reason == "HTTP 403" and "x-oss-process=" in url
                else url
            )
            data, reason = _once(target, referer=attempt == 0)
            if data is not None:
                _clear_failure(url)
                return data
    _record_failure(url, reason)
    return None


def _once(url: str, referer: bool) -> tuple[bytes | None, str]:
    http, own = _http_client()
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            if not allowed(current):
                return None, "dirección no permitida"
            response = http.get(current, headers=_headers(current, referer))
            if response.is_redirect and (where := response.headers.get("location")):
                current = str(response.url.join(where))
                continue
            break
        else:
            return None, "demasiadas redirecciones"
    except httpx.HTTPError as error:
        return None, f"red: {type(error).__name__}"
    finally:
        if own:
            http.close()
    if response.status_code != 200:
        return None, f"HTTP {response.status_code}"
    if len(response.content) > MAX_BYTES:
        return None, "imagen demasiado grande"
    data = response.content
    if sniff(data) == "avif/heif":
        data = _decode_avif(data)
    return data, ""


def sniff(data: bytes) -> str:
    """Tipo de archivo según sus primeros bytes, para el registro de fallos."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"GIF8":
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp":
        return (
            "avif/heif" if data[8:12] in (b"avif", b"avis", b"heic", b"mif1") else "mp4"
        )
    if data.lstrip()[:1] == b"<":
        return "html/svg"
    return "desconocido"


class _Job(QRunnable):
    def __init__(self, loader: "ThumbLoader", url: str) -> None:
        super().__init__()
        self.loader, self.url = loader, url

    @Slot()
    def run(self) -> None:
        cached = self.loader._read_disk(self.url)
        if cached is not None:
            self.loader.fetched.emit(self.url, cached)
            return
        fetch = self.loader.fetch or download
        data = fetch(self.url) or b""
        if data:
            self.loader._write_disk(self.url, data)
        self.loader.fetched.emit(self.url, data)


class ThumbLoader(QObject):
    """Pide cada URL una sola vez y avisa con `ready` cuando la imagen llega."""

    fetched = Signal(str, bytes)  # de los hilos al principal
    ready = Signal(str)
    cleared = Signal()

    def __init__(self, fetch: Fetch | None = None) -> None:
        super().__init__()
        self.fetch = fetch
        self.images: OrderedDict[str, QImage] = OrderedDict()
        self._asked: dict[str, float] = {}  # url -> cuándo se pidió
        self._failed: set[str] = set()
        self._tries: dict[str, int] = {}
        self.log_path: Path | None = None  # registro de fallos; lo fija la aplicación
        self.cache_dir: Path | None = None  # caché en disco opcional
        self.disk_cache_enabled: bool = True
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(THREADS)
        self.fetched.connect(self._store)

    def get(self, url: str) -> QImage | None:
        """Imagen ya cargada, o `None` (y la pide si es la primera vez)."""
        image = self.images.get(url)
        if image is not None:
            self.images.move_to_end(url)
            return image
        asked = self._asked.get(url)
        again = (
            url in self._failed
            and self._tries.get(url, 0) < MAX_TRIES
            and asked is not None
            and time.monotonic() - asked > RETRY_AFTER_S
        )
        if asked is None or again:
            self._failed.discard(url)
            self._asked[url] = time.monotonic()
            self._tries[url] = self._tries.get(url, 0) + 1
            self._pool.start(_Job(self, url))
        return None

    def _log(self, url: str, reason: str) -> None:
        """Una línea por fallo en `miniaturas-fallos.log`: qué falla y por qué."""
        if self.log_path is None:
            return
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {reason}  {url}\n"
        try:
            if self.log_path.exists() and self.log_path.stat().st_size > LOG_MAX:
                self.log_path.unlink()
            with self.log_path.open("a", encoding="utf-8") as out:
                out.write(line)
        except OSError:
            pass  # el registro es una ayuda: sin él todo sigue igual

    def _disk_path(self, url: str) -> Path | None:
        if self.cache_dir is None or not self.disk_cache_enabled:
            return None
        digest = hashlib.sha1(url.encode("utf-8", "ignore")).hexdigest()
        return self.cache_dir / f"{digest}.img"

    def set_disk_cache(self, enabled: bool) -> None:
        """Activa o desactiva la caché en disco; al apagarla borra los archivos."""
        self.disk_cache_enabled = enabled
        if not enabled and self.cache_dir is not None and self.cache_dir.is_dir():
            for file in self.cache_dir.glob("*.img"):
                file.unlink(missing_ok=True)

    def _read_disk(self, url: str) -> bytes | None:
        path = self._disk_path(url)
        if path is None or not path.is_file():
            return None
        try:
            return path.read_bytes()
        except OSError:
            return None

    def _write_disk(self, url: str, data: bytes) -> None:
        path = self._disk_path(url)
        if path is None or len(data) > MAX_BYTES:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            files = sorted(path.parent.glob("*.img"), key=lambda p: p.stat().st_mtime)
            for old in files[:-250]:
                old.unlink(missing_ok=True)
        except OSError:
            pass

    def clear(self) -> None:
        """Olvida todo lo descargado; se volverá a pedir al mostrarlo."""
        self.images.clear()
        self._asked.clear()
        self._failed.clear()
        self._tries.clear()
        if self.cache_dir is not None and self.cache_dir.is_dir():
            for file in self.cache_dir.glob("*.img"):
                file.unlink(missing_ok=True)
        self.cleared.emit()

    @Slot(str, bytes)
    def _store(self, url: str, data: bytes) -> None:
        image = QImage.fromData(data) if data else QImage()
        if image.isNull():
            self._failed.add(url)  # se reintenta más tarde, no se da por perdida
            reason = _get_failure(url) or (
                f"no se pudo decodificar ({sniff(data)}, {len(data)} bytes)"
                if data
                else "sin datos"
            )
            self._log(url, reason)
            return
        self.images[url] = image
        while len(self.images) > KEEP:
            old, _ = self.images.popitem(last=False)
            self._asked.pop(old, None)
        self.ready.emit(url)


loader = ThumbLoader()
