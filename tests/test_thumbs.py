"""Descarga de miniaturas: redirecciones, cabeceras, reintentos y repintado."""

import httpx
import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QListView
from pytestqt.qtbot import QtBot

from ui import thumbs
from ui.widgets.library_delegate import LibraryDelegate


def png() -> bytes:
    image = QImage(4, 4, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")  # type: ignore[call-overload]
    return bytes(data.data())


REAL_CLIENT = httpx.Client


def serve(monkeypatch: pytest.MonkeyPatch, handler: httpx.MockTransport) -> None:
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: REAL_CLIENT(transport=handler, **kw)
    )


def test_follows_redirects_and_sends_browser_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/a.jpg":
            return httpx.Response(302, headers={"location": "https://cdn.test/b.jpg"})
        return httpx.Response(200, content=b"imagen")

    serve(monkeypatch, httpx.MockTransport(handler))
    assert thumbs.download("http://site.test/a.jpg") == b"imagen"
    assert [r.url.host for r in seen] == ["site.test", "cdn.test"]
    assert seen[0].headers["referer"] == "http://site.test/"
    assert "Mozilla" in seen[0].headers["user-agent"]


def test_redirect_to_a_private_address_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reached: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        reached.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://192.168.1.5/x.jpg"})

    serve(monkeypatch, httpx.MockTransport(handler))
    assert thumbs.download("http://site.test/a.jpg") is None
    assert all("192.168" not in url for url in reached)


def test_redirect_loops_give_up_and_one_failure_is_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"n": 0}

    def loop(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": str(request.url)})

    serve(monkeypatch, httpx.MockTransport(loop))
    assert thumbs.download("http://site.test/a.jpg") is None

    def flaky(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503 if calls["n"] == 1 else 200, content=b"ok")

    serve(monkeypatch, httpx.MockTransport(flaky))
    assert thumbs.download("http://site.test/b.jpg") == b"ok"
    assert calls["n"] == 2


def test_failed_url_is_asked_again_later_but_not_forever(
    qapp: QApplication, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    good = png()

    def fetch(url: str) -> bytes | None:
        asked.append(url)
        return good if len(asked) > 2 else None

    loader = thumbs.ThumbLoader(fetch)
    clock = [100.0]
    monkeypatch.setattr("ui.thumbs.time.monotonic", lambda: clock[0])
    assert loader.get("http://a.test/x.jpg") is None
    qtbot.waitUntil(lambda: "http://a.test/x.jpg" in loader._failed)
    assert loader.get("http://a.test/x.jpg") is None  # aún no toca
    assert len(asked) == 1
    for _ in range(2):
        clock[0] += thumbs.RETRY_AFTER_S + 1
        target = len(asked) + 1
        loader.get("http://a.test/x.jpg")
        qtbot.waitUntil(lambda t=target: len(asked) >= t)  # type: ignore[misc]
        qtbot.wait(50)
    qtbot.waitUntil(lambda: loader.images.get("http://a.test/x.jpg") is not None)
    assert len(asked) == 3
    dead = thumbs.ThumbLoader(lambda url: None)
    for _ in range(6):
        clock[0] += thumbs.RETRY_AFTER_S + 1
        dead.get("http://a.test/dead.jpg")
        qtbot.wait(60)
    assert dead._tries["http://a.test/dead.jpg"] == thumbs.MAX_TRIES


def test_card_lists_repaint_when_an_image_arrives(
    qapp: QApplication, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    view = QListView()
    qtbot.addWidget(view)
    view.setItemDelegate(LibraryDelegate(view))
    updates: list[int] = []
    monkeypatch.setattr(view.viewport(), "update", lambda: updates.append(1))
    thumbs.loader.ready.emit("http://a.test/x.jpg")
    assert updates == [1]
