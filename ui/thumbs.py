"""Descarga y caché de miniaturas, siempre fuera del hilo de la interfaz."""

import ipaddress
import time
from collections import OrderedDict
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtGui import QImage

MAX_BYTES = 5_000_000
TIMEOUT_S = 8.0
KEEP = 300  # miniaturas en memoria; nada se guarda en disco
THREADS = 6
ATTEMPTS = 2  # intentos por descarga
MAX_REDIRECTS = 3
RETRY_AFTER_S = 45.0  # una URL que falló se vuelve a pedir pasado este tiempo
MAX_TRIES = 3  # y no más veces que estas, para no insistir con una imagen muerta
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
Fetch = Callable[[str], bytes | None]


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
        address = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (address.is_private or address.is_loopback or address.is_link_local)


def _headers(url: str) -> dict[str, str]:
    """Con un navegador de verdad y desde la propia página: muchos CDN lo exigen."""
    parts = urlsplit(url)
    return {
        "User-Agent": USER_AGENT,
        "Accept": "image/avif,image/webp,image/jpeg,image/png,image/*;q=0.8",
        "Referer": f"{parts.scheme}://{parts.netloc}/",
    }


def download(url: str) -> bytes | None:
    """Descarga la imagen o `None` si no se puede.

    Sigue hasta `MAX_REDIRECTS` redirecciones, comprobando cada destino con `allowed`
    (un servidor no puede mandarnos a la red local), y reintenta una vez.
    """
    for _ in range(ATTEMPTS):
        data = _once(url)
        if data is not None:
            return data
    return None


def _once(url: str) -> bytes | None:
    try:
        with httpx.Client(
            trust_env=False, timeout=TIMEOUT_S, follow_redirects=False
        ) as http:
            current = url
            for _ in range(MAX_REDIRECTS + 1):
                if not allowed(current):
                    return None
                response = http.get(current, headers=_headers(current))
                if response.is_redirect and (where := response.headers.get("location")):
                    current = str(response.url.join(where))
                    continue
                break
            else:
                return None
    except httpx.HTTPError:
        return None
    if response.status_code != 200 or len(response.content) > MAX_BYTES:
        return None
    return response.content


class _Job(QRunnable):
    def __init__(self, loader: "ThumbLoader", url: str) -> None:
        super().__init__()
        self.loader, self.url = loader, url

    @Slot()
    def run(self) -> None:
        self.loader.fetched.emit(self.url, self.loader.fetch(self.url) or b"")


class ThumbLoader(QObject):
    """Pide cada URL una sola vez y avisa con `ready` cuando la imagen llega."""

    fetched = Signal(str, bytes)  # de los hilos al principal
    ready = Signal(str)
    cleared = Signal()

    def __init__(self, fetch: Fetch = download) -> None:
        super().__init__()
        self.fetch = fetch
        self.images: OrderedDict[str, QImage] = OrderedDict()
        self._asked: dict[str, float] = {}  # url -> cuándo se pidió
        self._failed: set[str] = set()
        self._tries: dict[str, int] = {}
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

    def clear(self) -> None:
        """Olvida todo lo descargado; se volverá a pedir al mostrarlo."""
        self.images.clear()
        self._asked.clear()
        self._failed.clear()
        self._tries.clear()
        self.cleared.emit()

    @Slot(str, bytes)
    def _store(self, url: str, data: bytes) -> None:
        image = QImage.fromData(data) if data else QImage()
        if image.isNull():
            self._failed.add(url)  # se reintenta más tarde, no se da por perdida
            return
        self.images[url] = image
        while len(self.images) > KEEP:
            old, _ = self.images.popitem(last=False)
            self._asked.pop(old, None)
        self.ready.emit(url)


loader = ThumbLoader()
