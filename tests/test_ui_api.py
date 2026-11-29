"""Cliente REST y WebSocket de la interfaz, contra la API falsa por red real."""

import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
import uvicorn
from pytestqt.qtbot import QtBot

from api.server import create_app
from core.api_schema import (
    Download,
    DownloadEvent,
    DownloadList,
    Health,
    ProgressEvent,
    Settings,
)
from core.contracts import DownloadSpec, MediaInfo, RequestContext
from tools.fake_backend import FakeBackend
from tools.fake_scenarios import SCRIPTS
from ui.api_client import ApiClient, ApiConfig, ApiFailure
from ui.api_events import EventStream

TOKEN = "token-de-prueba-ui"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture(scope="module")
def config() -> Iterator[ApiConfig]:
    port = free_port()
    backend = FakeBackend(SCRIPTS, rate_hz=4)
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(backend, TOKEN),
            host="127.0.0.1",
            port=port,
            log_level="warning",
            timeout_graceful_shutdown=1,
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "el servidor no arrancó"
        time.sleep(0.02)
    yield ApiConfig(f"http://127.0.0.1:{port}", TOKEN)
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def client(config: ApiConfig, qtbot: QtBot) -> Iterator[ApiClient]:
    api = ApiClient(config)
    yield api
    api.close()


class Box:
    """Recoge el resultado de una llamada asíncrona."""

    def __init__(self) -> None:
        self.value: Any = None
        self.failure: ApiFailure | None = None
        self.thread: threading.Thread | None = None

    def ok(self, value: Any) -> None:
        self.thread = threading.current_thread()
        self.value = value

    def error(self, failure: ApiFailure) -> None:
        self.thread = threading.current_thread()
        self.failure = failure

    @property
    def done(self) -> bool:
        return self.value is not None or self.failure is not None


def call(qtbot: QtBot, start: Any) -> Box:
    box = Box()
    start(box.ok, box.error)
    qtbot.waitUntil(lambda: box.done, timeout=15000)
    return box


def test_health_returns_the_model_in_the_ui_thread(
    client: ApiClient, qtbot: QtBot
) -> None:
    box = call(qtbot, client.health)
    assert isinstance(box.value, Health)
    assert box.thread is threading.main_thread()


def test_wrong_token_is_a_401(config: ApiConfig, qtbot: QtBot) -> None:
    api = ApiClient(ApiConfig(config.base_url, "otro"))
    try:
        box = call(qtbot, api.health)
    finally:
        api.close()
    assert box.failure is not None
    assert box.failure.status == 401
    assert not box.failure.offline


def test_server_down_is_offline(qtbot: QtBot) -> None:
    api = ApiClient(ApiConfig(f"http://127.0.0.1:{free_port()}", TOKEN))
    try:
        box = call(qtbot, api.health)
    finally:
        api.close()
    assert box.failure is not None
    assert box.failure.offline


def test_list_pause_resume_and_error_body(client: ApiClient, qtbot: QtBot) -> None:
    listing = call(qtbot, lambda ok, err: client.downloads(ok, err)).value
    assert isinstance(listing, DownloadList)
    assert listing.total > 0
    active = next(d for d in listing.items if d.url.endswith("/lenta"))
    paused = call(qtbot, lambda ok, err: client.pause(active.id, ok, err)).value
    assert isinstance(paused, Download)
    assert paused.paused
    resumed = call(qtbot, lambda ok, err: client.resume(active.id, ok, err)).value
    assert not resumed.paused
    missing = call(qtbot, lambda ok, err: client.pause("no-existe", ok, err))
    assert missing.failure is not None
    assert missing.failure.status == 404


def test_analyze_create_and_cookie_in_the_body(client: ApiClient, qtbot: QtBot) -> None:
    context = RequestContext(referer="https://sitio.test/")
    media = call(
        qtbot,
        lambda ok, err: client.analyze("https://fake.test/normal", context, ok, err),
    ).value
    assert isinstance(media, MediaInfo)
    spec = DownloadSpec(url="https://fake.test/nueva-ui")
    created = call(qtbot, lambda ok, err: client.create([spec], ok, err)).value
    assert [d.url for d in created.created] == ["https://fake.test/nueva-ui"]
    again = call(qtbot, lambda ok, err: client.create([spec], ok, err)).value
    assert again.skipped_urls == ["https://fake.test/nueva-ui"]


def test_settings_round_trip(client: ApiClient, qtbot: QtBot) -> None:
    current = call(qtbot, client.settings).value
    assert isinstance(current, Settings)
    changed = current.model_copy(update={"max_concurrent": 2})
    saved = call(qtbot, lambda ok, err: client.save_settings(changed, ok, err)).value
    assert saved.max_concurrent == 2
    call(qtbot, lambda ok, err: client.save_settings(current, ok, err))


def test_stream_delivers_validated_events(config: ApiConfig, qtbot: QtBot) -> None:
    stream = EventStream(config)
    seen: list[object] = []
    stream.received.connect(seen.append)
    try:
        with qtbot.waitSignal(stream.connected, timeout=10000):
            stream.start()
        qtbot.waitUntil(
            lambda: any(isinstance(e, ProgressEvent) for e in seen), timeout=10000
        )
    finally:
        stream.stop()
    assert stream.invalid == 0
    assert all(isinstance(e, ProgressEvent | DownloadEvent) for e in seen)


def test_stream_with_wrong_token_never_connects_and_retries(
    config: ApiConfig, qtbot: QtBot
) -> None:
    stream = EventStream(ApiConfig(config.base_url, "otro"), retry_first_ms=50)
    opened: list[bool] = []
    stream.connected.connect(lambda: opened.append(True))
    try:
        stream.start()
        qtbot.waitUntil(lambda: stream.attempts >= 3, timeout=10000)
    finally:
        stream.stop()
    assert not opened
