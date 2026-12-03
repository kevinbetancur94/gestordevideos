"""Conecta la vista Capturar con la API: candidatos, cookies y descargas."""

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import SecretStr
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication

import strings
from core.api_schema import Candidate, CandidateEvent, CandidateIn
from core.contracts import RequestContext
from ui.browser.runtime import BrowserRuntime
from ui.controller import Controller
from ui.views.capture import CaptureView

CAPTURE_VIEW = 1
SYNC_MS = 2000  # las cookies cambian a ráfagas: se envían de una vez
Factory = Callable[[Path], BrowserRuntime | None]


def origin_of(url: str) -> str | None:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else None


class CaptureController:
    """El navegador se crea al entrar por primera vez en la vista."""

    def __init__(
        self,
        view: CaptureView,
        main: Controller,
        base: Path,
        factory: Factory | None = None,
    ) -> None:
        self.view, self.main, self.base = view, main, base
        self.factory = factory or _default_factory
        self.runtime: BrowserRuntime | None = None
        self._tried = False
        self._unseen = 0
        self._sync = QTimer(view)
        self._sync.setSingleShot(True)
        self._sync.setInterval(SYNC_MS)
        self._sync.timeout.connect(self._send_cookies)
        panel = view.panel
        panel.download.connect(self._download)
        panel.copy.connect(self._copy)
        panel.clear.connect(self._clear)
        panel.new_valid.connect(self._unseen_one)
        main.events.received.connect(self._received)
        main.events.connected.connect(self._load)
        main.window.sidebar.selected.connect(self._entered)

    def _entered(self, index: int) -> None:
        if index != CAPTURE_VIEW:
            return
        self._unseen = 0
        self.main.window.sidebar.buttons[CAPTURE_VIEW].set_badge(0)
        if not self._tried:
            self._tried = True
            self._start()

    def _start(self) -> None:
        runtime = self.factory(self.base)
        if runtime is None:
            return
        self.runtime = runtime
        bar = self.view.bar
        bar.back.connect(runtime.back)
        bar.forward.connect(runtime.forward)
        bar.reload.connect(runtime.reload)
        bar.go.connect(runtime.load)
        runtime.location.connect(bar.set_address)
        runtime.history.connect(bar.set_history)
        runtime.cookies_changed.connect(self._cookies_changed)
        runtime.popups.connect(self._popups)
        runtime.media.connect(self._media)
        self.view.attach(runtime.view)

    # --- candidatos

    def _load(self) -> None:
        self.main.client.candidates(self.view.panel.set_all, self.main._failed)

    def _received(self, event: object) -> None:
        if isinstance(event, CandidateEvent):
            self.view.panel.show_candidate(event.candidate)

    def _media(self, url: str, page: str, kind: str, cookie: str, agent: str) -> None:
        context = RequestContext(
            referer=page or None,
            origin=origin_of(page),
            user_agent=agent or None,
            cookie=SecretStr(cookie) if cookie else None,
        )
        found = CandidateIn(url=url, page_url=page, context=context)
        # los rechazos (422: no es media) son lo normal; no se avisa de ellos
        self.main.client.add_candidate(found, lambda _: None, lambda _: None)

    def _unseen_one(self) -> None:
        if self.main.window.views.currentIndex() != CAPTURE_VIEW:
            self._unseen += 1
            self.main.window.sidebar.buttons[CAPTURE_VIEW].set_badge(self._unseen)

    def _download(self, id: str) -> None:
        self.main.client.download_candidate(
            id,
            lambda _: self.main.window.toasts.show(strings.UI_TOAST_REDOWNLOAD),
            self.main._failed,
        )

    def _copy(self, id: str) -> None:
        found: Candidate | None = self.view.panel.items.get(id)
        if found is not None:
            QGuiApplication.clipboard().setText(found.url)
            self.main.window.toasts.show(strings.UI_TOAST_CAND_COPIED)

    def _clear(self) -> None:
        self.main.client.clear_candidates(
            lambda _: self.view.panel.clear_all(), self.main._failed
        )

    # --- navegador

    def _popups(self, count: int) -> None:
        self.main.window.toasts.show(strings.UI_BROWSER_POPUPS.format(count=count))

    def _cookies_changed(self, count: int) -> None:
        self.view.bar.set_cookies(count)
        self._sync.start()

    def _send_cookies(self) -> None:
        if self.runtime is not None and len(self.runtime.mirror):
            self.main.client.import_cookies(
                self.runtime.mirror.netscape(), lambda _: None, lambda _: None
            )


def _default_factory(base: Path) -> BrowserRuntime | None:
    from ui.browser.runtime import build

    return build(base)
