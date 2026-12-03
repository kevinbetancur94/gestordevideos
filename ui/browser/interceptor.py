"""Interceptor de peticiones: bloquea anuncios y avisa de lo que parece media.

`interceptRequest` corre en el hilo de red de Chromium: no toca widgets, solo
decide y emite una señal (Qt la entrega en cola al hilo de la UI).
"""

from urllib.parse import urlsplit

from PySide6.QtCore import Signal
from PySide6.QtWebEngineCore import (
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)

from core.sniffer.classify import Verdict, classify
from ui.browser.adblock import is_ad_host

Type = QWebEngineUrlRequestInfo.ResourceType
NAMES = {
    Type.ResourceTypeMedia: "media",
    Type.ResourceTypeXhr: "xhr",
    Type.ResourceTypeJson: "xhr",
    Type.ResourceTypeSubResource: "other",
    Type.ResourceTypeMainFrame: "document",
    Type.ResourceTypeSubFrame: "document",
}


def type_name(kind: Type) -> str:
    return NAMES.get(kind, "other")


class Interceptor(QWebEngineUrlRequestInterceptor):
    """Emite `seen(url, page_url, tipo)` por cada posible candidato."""

    seen = Signal(str, str, str)
    blocked = Signal(int)  # anuncios bloqueados hasta ahora

    def __init__(self) -> None:
        super().__init__()
        self._blocked = 0

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        url = info.requestUrl().toString()
        if is_ad_host(urlsplit(url).hostname or ""):
            info.block(True)
            self._blocked += 1
            self.blocked.emit(self._blocked)
            return
        kind = type_name(info.resourceType())
        if classify(url, kind).verdict in (Verdict.CANDIDATE, Verdict.PROBE):
            self.seen.emit(url, info.firstPartyUrl().toString(), kind)
