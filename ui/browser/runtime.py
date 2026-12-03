"""Navegador embebido montado: perfil, interceptor, página, vista y cookies.

Es lo único de `ui/` que importa QtWebEngine; `build` devuelve `None` si el
módulo no se puede cargar y la vista muestra el aviso.
"""

from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkCookie

from ui.browser.cookies import CookieMirror

HOME = "about:blank"


class BrowserRuntime(QObject):
    """Emite `media` por cada posible candidato, ya con su cabecera Cookie."""

    media = Signal(str, str, str, str, str)  # url, página, tipo, cookie, user agent
    cookies_changed = Signal(int)
    popups = Signal(int)
    location = Signal(str)
    history = Signal(bool, bool)

    def __init__(self, base: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        from PySide6.QtWebEngineWidgets import QWebEngineView

        from ui.browser.interceptor import Interceptor
        from ui.browser.page import CapturePage
        from ui.browser.profile import make_profile

        self.mirror = CookieMirror()
        self.profile = make_profile(base, self)
        self.interceptor = Interceptor()
        self.profile.setUrlRequestInterceptor(self.interceptor)
        self.page = CapturePage(self.profile, self)
        self.view = QWebEngineView()
        self.view.setPage(self.page)
        store = self.profile.cookieStore()
        store.cookieAdded.connect(self._added)
        store.cookieRemoved.connect(self._removed)
        store.loadAllCookies()
        self.interceptor.seen.connect(self._seen)
        self.page.popup_blocked.connect(self.popups)
        self.view.urlChanged.connect(lambda url: self.location.emit(url.toString()))
        self.view.urlChanged.connect(lambda _: self._history())
        self.view.loadFinished.connect(lambda _: self._history())

    def _history(self) -> None:
        h = self.page.history()
        self.history.emit(h.canGoBack(), h.canGoForward())

    def _added(self, cookie: QNetworkCookie) -> None:
        self.mirror.add(cookie)
        self.cookies_changed.emit(len(self.mirror))

    def _removed(self, cookie: QNetworkCookie) -> None:
        self.mirror.remove(cookie)
        self.cookies_changed.emit(len(self.mirror))

    def _seen(self, url: str, page_url: str, kind: str) -> None:
        cookie = self.mirror.header_for(url) or ""
        self.media.emit(url, page_url, kind, cookie, self.profile.httpUserAgent())

    def load(self, text: str) -> None:
        """Dirección escrita: sin esquema se asume https."""
        text = text.strip()
        if not text:
            return
        url = QUrl.fromUserInput(text)
        if url.scheme() in ("http", "https"):
            self.view.load(url)

    def back(self) -> None:
        self.view.back()

    def forward(self) -> None:
        self.view.forward()

    def reload(self) -> None:
        self.view.reload()


def build(base: Path, parent: QObject | None = None) -> BrowserRuntime | None:
    try:
        return BrowserRuntime(base, parent)
    except (ImportError, RuntimeError):
        return None
