"""Vista Capturar y su controlador, con un navegador doble (WebEngine no corre aquí)."""

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

import strings
from core.api_schema import Candidate, CandidateEvent
from ui import fonts, shell
from ui.anim import AnimationClock
from ui.browser.cookies import CookieMirror
from ui.browser.runtime import BrowserRuntime
from ui.capture_controller import CAPTURE_VIEW, CaptureController, origin_of
from ui.controller import Controller
from ui.views.capture import CaptureView


class FakeRuntime(QObject):
    media = Signal(str, str, str, str, str)
    cookies_changed = Signal(int)
    popups = Signal(int)
    location = Signal(str)
    history = Signal(bool, bool)

    def __init__(self) -> None:
        super().__init__()
        self.view = QWidget()
        self.mirror = CookieMirror()
        self.loaded: list[str] = []

    def load(self, text: str) -> None:
        self.loaded.append(text)

    def back(self) -> None: ...
    def forward(self) -> None: ...
    def reload(self) -> None: ...


def candidate(id: str = "c1") -> Candidate:
    return Candidate(
        id=id,
        url="https://cdn.test/v.m3u8",
        page_url="https://site.test/p",
        kind="hls",
        status="valid",
        max_height=720,
        bandwidth_bps=None,
        variant_count=1,
        captured_at=datetime(2026, 1, 1, tzinfo=UTC),
        expires_at=None,
    )


class Env:
    def __init__(self, qtbot: QtBot, runtime: FakeRuntime | None) -> None:
        self.view = CaptureView(AnimationClock())
        qtbot.addWidget(self.view)
        self.events = QObject()
        self.client = MagicMock()
        self.toasts = MagicMock()
        self.badges: list[int] = []
        self.page = 0
        buttons = [MagicMock() for _ in range(4)]
        buttons[CAPTURE_VIEW].set_badge.side_effect = self.badges.append
        main = SimpleNamespace(
            client=self.client,
            events=_Events(),
            _failed=lambda f: None,
            window=SimpleNamespace(
                sidebar=_Sidebar(buttons),
                views=SimpleNamespace(currentIndex=lambda: self.page),
                toasts=self.toasts,
            ),
        )
        self.main = main
        self.runtime = runtime
        self.controller = CaptureController(
            self.view,
            cast(Controller, main),
            Path("."),
            lambda base: cast(BrowserRuntime | None, runtime),
        )

    def enter(self) -> None:
        self.main.window.sidebar.selected.emit(CAPTURE_VIEW)


class _Events(QObject):
    received = Signal(object)
    connected = Signal()


class _Sidebar(QObject):
    selected = Signal(int)

    def __init__(self, buttons: list[MagicMock]) -> None:
        super().__init__()
        self.buttons = buttons


@pytest.fixture
def env(qapp: QApplication, qtbot: QtBot) -> Env:
    fonts.load()
    shell.setup(qapp)
    return Env(qtbot, FakeRuntime())


def test_origin_of() -> None:
    assert origin_of("https://a.test/x?y") == "https://a.test"
    assert origin_of("nada") is None


def test_browser_attached_on_first_entry(env: Env) -> None:
    assert env.view.web is None
    env.enter()
    assert env.view.web is env.runtime.view  # type: ignore[union-attr]
    assert env.view.unavailable.isHidden()


def test_without_webengine_shows_notice(qapp: QApplication, qtbot: QtBot) -> None:
    fonts.load()
    shell.setup(qapp)
    env = Env(qtbot, None)
    env.enter()
    assert env.view.web is None
    assert not env.view.unavailable.isHidden()
    assert strings.UI_BROWSER_UNAVAILABLE


def test_media_is_registered_with_context(env: Env) -> None:
    env.enter()
    env.runtime.media.emit(  # type: ignore[union-attr]
        "https://cdn.test/v.m3u8", "https://site.test/p", "xhr", "a=1", "UA/1"
    )
    sent = env.client.add_candidate.call_args.args[0]
    assert sent.url == "https://cdn.test/v.m3u8"
    assert sent.context.origin == "https://site.test"
    assert sent.context.referer == "https://site.test/p"
    assert sent.context.cookie.get_secret_value() == "a=1"
    assert "a=1" not in repr(sent)


def test_event_fills_panel_and_badges_when_elsewhere(env: Env) -> None:
    env.enter()
    env.page = 0
    env.main.events.received.emit(CandidateEvent(candidate=candidate()))
    assert "c1" in env.view.panel.items
    assert env.badges[-1] >= 1
    env.enter()
    assert env.badges[-1] == 0


def test_actions_call_api(env: Env) -> None:
    env.view.panel.download.emit("c1")
    assert env.client.download_candidate.call_args.args[0] == "c1"
    env.view.panel.clear.emit()
    assert env.client.clear_candidates.called


def test_cookies_are_sent_after_debounce(env: Env, qtbot: QtBot) -> None:
    env.enter()
    env.runtime.mirror.add(  # type: ignore[union-attr]
        _cookie("sid", "x", ".site.test")
    )
    env.runtime.cookies_changed.emit(1)  # type: ignore[union-attr]
    assert not env.client.import_cookies.called
    qtbot.waitUntil(lambda: env.client.import_cookies.called, timeout=4000)
    assert "sid" in env.client.import_cookies.call_args.args[0]


def test_popup_toast(env: Env) -> None:
    env.enter()
    env.runtime.popups.emit(3)  # type: ignore[union-attr]
    env.toasts.show.assert_called_with(strings.UI_BROWSER_POPUPS.format(count=3))


def test_toggle_panel(env: Env) -> None:
    env.view.show()
    assert env.view.panel.isVisible()
    env.view.toggle_panel()
    assert env.view.panel.isHidden()


def _cookie(name: str, value: str, domain: str):  # type: ignore[no-untyped-def]
    from PySide6.QtNetwork import QNetworkCookie

    c = QNetworkCookie(name.encode(), value.encode())
    c.setDomain(domain)
    c.setPath("/")
    return c
