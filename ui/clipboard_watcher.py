"""Portapapeles inteligente: al copiar un enlace fuera de la app, ofrece analizarlo.

Solo actúa con «Vigilar el portapapeles» activado y mientras la ventana no está en
primer plano (así no avisa de lo que se copia dentro de la propia app). Lee el texto
solo para buscar URLs http(s); no lo guarda ni lo envía a ningún sitio.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from PySide6.QtCore import QObject
from PySide6.QtGui import QGuiApplication

import strings
from core.api_schema import Settings
from ui.urls import extract_urls
from ui.widgets.clip_popup import ClipPopup

if TYPE_CHECKING:
    from ui.controller import Controller

MAX_TEXT = 2000  # un artículo copiado no es un enlace


def _app_active() -> bool:
    state = QGuiApplication.applicationState()
    return state == state.__class__.ApplicationActive


class ClipboardWatcher(QObject):
    """Una oferta por cada cambio de portapapeles con enlaces nuevos."""

    def __init__(
        self, main: "Controller", is_active: Callable[[], bool] = _app_active
    ) -> None:
        super().__init__(main.window)
        self.main = main
        self.is_active = is_active
        self.enabled = bool(main.settings and main.settings.clipboard_monitor)
        self.popup = ClipPopup()
        self._last: tuple[str, ...] = ()
        QGuiApplication.clipboard().dataChanged.connect(self._changed)
        main.settings_changed.connect(self._settings)

    def _settings(self, settings: Settings) -> None:
        self.enabled = settings.clipboard_monitor

    def _changed(self) -> None:
        if not self.enabled or self.is_active():
            return
        text = QGuiApplication.clipboard().text()
        urls = tuple(extract_urls(text)) if 0 < len(text) <= MAX_TEXT else ()
        if not urls or urls == self._last:
            return
        self._last = urls
        self.offer(list(urls))

    def offer(self, urls: list[str]) -> None:
        if len(urls) == 1:
            host = urlsplit(urls[0]).hostname or ""
            message = strings.UI_CLIP_ONE.format(host=host.removeprefix("www."))
            self.popup.offer(
                message, strings.UI_CLIP_ANALYZE, lambda: self._analyze(urls[0])
            )
        else:
            message = strings.UI_CLIP_MANY.format(count=len(urls))
            self.popup.offer(message, strings.UI_CLIP_ADD, lambda: self._bulk(urls))

    def _analyze(self, url: str) -> None:
        window = self.main.window
        window.restore()
        window.sidebar.select(0)
        window.downloads.bar.field.setText(url)
        self.main.analyze(url)

    def _bulk(self, urls: list[str]) -> None:
        self.main.window.restore()
        self.main.window.sidebar.select(0)
        self.main.bulk(urls)
