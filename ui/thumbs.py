"""Descarga y caché de miniaturas, siempre fuera del hilo de la interfaz."""

import ipaddress
from collections import OrderedDict
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtGui import QImage

MAX_BYTES = 5_000_000
TIMEOUT_S = 8.0
KEEP = 300  # miniaturas en memoria; nada se guarda en disco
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


def download(url: str) -> bytes | None:
    """Descarga la imagen o `None` si no se puede."""
    if not allowed(url):
        return None
    try:
        with httpx.Client(
            trust_env=False, timeout=TIMEOUT_S, follow_redirects=False
        ) as http:
            response = http.get(url)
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
        self._asked: set[str] = set()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self.fetched.connect(self._store)

    def get(self, url: str) -> QImage | None:
        """Imagen ya cargada, o `None` (y la pide si es la primera vez)."""
        image = self.images.get(url)
        if image is not None:
            self.images.move_to_end(url)
            return image
        if url not in self._asked:
            self._asked.add(url)
            self._pool.start(_Job(self, url))
        return None

    def clear(self) -> None:
        """Olvida todo lo descargado; se volverá a pedir al mostrarlo."""
        self.images.clear()
        self._asked.clear()
        self.cleared.emit()

    @Slot(str, bytes)
    def _store(self, url: str, data: bytes) -> None:
        image = QImage.fromData(data) if data else QImage()
        if image.isNull():
            return
        self.images[url] = image
        while len(self.images) > KEEP:
            old, _ = self.images.popitem(last=False)
            self._asked.discard(old)
        self.ready.emit(url)


loader = ThumbLoader()
