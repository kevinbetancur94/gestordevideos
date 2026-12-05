"""Contrato y seguridad de la API, contra el backend falso."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from starlette.websockets import WebSocketDisconnect

from api.__main__ import openapi_text
from api.events import EventHub
from api.security import load_credentials
from api.server import create_app
from core.api_schema import (
    CLIENT_ORIGIN,
    ApiError,
    Candidate,
    CookieDomain,
    CreateResult,
    Download,
    DownloadList,
    Event,
    Health,
    ProgressEvent,
    Settings,
    ToolUpdate,
)
from core.contracts import ErrorCode, JobState, MediaInfo, Progress
from tools.fake_backend import FakeBackend
from tools.fake_scenarios import SCRIPTS

TOKEN = "token-de-prueba"
HEADERS = {"X-Auth-Token": TOKEN, "Origin": CLIENT_ORIGIN}
V1 = "/api/v1"
# El cliente de pruebas abre los WebSocket contra `testserver`.
WS_HEADERS = HEADERS | {"Host": "127.0.0.1"}
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def fake() -> FakeBackend:
    return FakeBackend(SCRIPTS, auto=False)


@pytest.fixture
def client(fake: FakeBackend) -> Iterator[TestClient]:
    app = create_app(fake, TOKEN)
    with TestClient(app, base_url="http://127.0.0.1", headers=HEADERS) as client:
        yield client


def run(fake: FakeBackend, seconds: float) -> None:
    for _ in range(int(seconds * 4)):
        fake.step(0.25)


def by_scenario(fake: FakeBackend, name: str) -> Download:
    return next(j.download for j in fake.jobs.values() if j.scenario == name)


def listed(client: TestClient) -> DownloadList:
    return DownloadList.model_validate(client.get(f"{V1}/downloads").json())


def test_openapi_snapshot_is_current() -> None:
    saved = (ROOT / "docs" / "openapi.json").read_text(encoding="utf-8")
    assert saved == openapi_text(), "ejecuta: python -m api --openapi docs/openapi.json"


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"X-Auth-Token": "otro"}, 401),
        ({"X-Auth-Token": ""}, 401),
        ({"Origin": "https://malo.example"}, 403),
        ({"Origin": "null"}, 403),
        ({"Host": "malo.example"}, 403),
    ],
)
def test_requests_are_refused(
    client: TestClient, headers: dict[str, str], status: int
) -> None:
    response = client.get(f"{V1}/health", headers=HEADERS | headers)
    assert response.status_code == status
    ApiError.model_validate(response.json())
    url = f"{V1}/events"
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(url, headers=WS_HEADERS | headers),
    ):
        pass


def test_without_origin_or_token_nothing_is_created(fake: FakeBackend) -> None:
    before = len(fake.jobs)
    with TestClient(create_app(fake, TOKEN), base_url="http://127.0.0.1") as bare:
        body = {"items": [{"url": "https://a.test/v"}]}
        assert bare.post(f"{V1}/downloads", json=body).status_code == 403
    assert len(fake.jobs) == before


def test_every_response_matches_the_contract(client: TestClient) -> None:
    def get(path: str) -> Any:
        response = client.get(f"{V1}{path}")
        assert response.status_code == 200, response.text
        return response.json()

    Health.model_validate(get("/health"))
    assert listed(client).total == len(SCRIPTS)
    DownloadList.model_validate(get("/history?sort=title&q=clip"))
    Settings.model_validate(get("/settings"))
    for verb in ("update", "restore"):
        done = client.post(f"{V1}/tools/ytdlp/{verb}")
        assert ToolUpdate.model_validate(done.json()).changed
    TypeAdapter(list[CookieDomain]).validate_python(get("/cookies"))
    found = TypeAdapter(list[Candidate]).validate_python(get("/candidates"))
    assert {c.status for c in found} == {
        "valid", "drm", "forbidden", "expired", "probing",
    }  # fmt: skip
    info = client.post(f"{V1}/analyze", json={"url": "https://fake.test/playlist"})
    assert MediaInfo.model_validate(info.json()).entries
    body = {"items": [{"url": "https://a.test/v"}, {"url": "https://a.test/v"}]}
    created = CreateResult.model_validate(
        client.post(f"{V1}/downloads", json=body).json()
    )
    assert len(created.created) == 1 and len(created.skipped_urls) == 1
    job = created.created[0].id
    assert client.get(f"{V1}/downloads/{job}/log").text.startswith("analizando")
    paused = client.post(f"{V1}/downloads/{job}/pause").json()
    assert Download.model_validate(paused).paused
    client.post(f"{V1}/downloads/{job}/resume")
    canceled = client.post(f"{V1}/downloads/{job}/cancel").json()
    assert canceled["state"] == "canceled"
    assert client.post(f"{V1}/downloads/{job}/retry").json()["state"] == "queued"
    assert client.delete(f"{V1}/history/{job}").status_code == 204
    valid = next(c for c in found if c.status == "valid")
    Download.model_validate(client.post(f"{V1}/candidates/{valid.id}/download").json())
    assert client.delete(f"{V1}/candidates").status_code == 204


def test_errors_have_one_shape_and_never_echo_secrets(client: TestClient) -> None:
    cases = [
        client.post(f"{V1}/downloads/no-existe/pause"),
        client.get(f"{V1}/nada"),
        client.get(f"{V1}/history?sort=nada"),
        client.post(f"{V1}/cookies/import", json={"content": "SECRETO", "x": 1}),
        client.put(f"{V1}/settings", json={"proxy": "http://u:SECRETO@p"}),
    ]
    assert [r.status_code for r in cases] == [404, 404, 422, 422, 422]
    for response in cases:
        ApiError.model_validate(response.json())
        assert "SECRETO" not in response.text


def test_scripted_scenarios(client: TestClient, fake: FakeBackend) -> None:
    run(fake, 25)
    for name, script in SCRIPTS.items():
        job = by_scenario(fake, name)
        if script.fail:
            assert job.error and job.error.code is script.fail, name
        elif name == "directo":
            assert job.state is JobState.DOWNLOADING and job.progress
        elif name == "pausa":
            assert job.paused
        elif name == "lenta":
            assert job.state is JobState.DOWNLOADING
        else:
            assert job.state is JobState.COMPLETED, name
    login = by_scenario(fake, "login")
    client.post(f"{V1}/downloads/{login.id}/retry")
    live = by_scenario(fake, "directo")
    stopped = client.post(f"{V1}/downloads/{live.id}/stop").json()
    assert stopped["state"] == "completed"
    drm = by_scenario(fake, "drm")
    client.post(f"{V1}/downloads/{drm.id}/dismiss")
    assert listed(client).total == len(SCRIPTS) - 1
    run(fake, 12)
    assert by_scenario(fake, "login").state is JobState.COMPLETED


def test_events_reach_the_socket(client: TestClient, fake: FakeBackend) -> None:
    events: TypeAdapter[Event] = TypeAdapter(Event)
    with client.websocket_connect(f"{V1}/events", headers=WS_HEADERS) as socket:
        run(fake, 1)
        seen = {events.validate_python(socket.receive_json()).type for _ in range(30)}
    assert {"download", "progress"} <= seen


def test_progress_is_throttled(monkeypatch: pytest.MonkeyPatch) -> None:

    now = [100.0]
    monkeypatch.setattr("api.events.time.monotonic", lambda: now[0])

    async def scenario() -> int:
        hub = EventHub()
        subscriber = hub.subscribe()
        for _ in range(40):  # 20 Hz durante dos segundos
            hub.publish(ProgressEvent(id="a", progress=Progress(downloaded_bytes=1)))
            now[0] += 0.05
        await asyncio.sleep(0)
        return subscriber.queue.qsize()

    assert 6 <= asyncio.run(scenario()) <= 9


def test_credentials_are_created_once_and_private(tmp_path: Path) -> None:
    path = tmp_path / "api.json"
    token, port = load_credentials(path)
    assert len(token) > 30 and load_credentials(path) == (token, port)
    assert json.loads(path.read_text())["token"] == token
    assert path.stat().st_mode & 0o077 == 0 or path.drive  # en Windows rigen las ACL


def test_error_codes_all_have_a_script_or_a_reason() -> None:
    mapped = {s.fail for s in SCRIPTS.values() if s.fail}
    required = {
        ErrorCode.LOGIN_REQUIRED, ErrorCode.FORBIDDEN_REFERER,
        ErrorCode.TOKEN_EXPIRED, ErrorCode.DRM, ErrorCode.FFMPEG_MISSING,
        ErrorCode.DISK_FULL, ErrorCode.EXTRACTOR_OUTDATED,
        ErrorCode.INTEGRITY_FAILED,
    }  # fmt: skip
    assert mapped == required


def test_new_download_sorts_first(client: TestClient) -> None:
    body = {"items": [{"url": "https://fake.test/normal/nueva"}]}
    new = client.post(f"{V1}/downloads", json=body).json()["created"][0]
    first = client.get(f"{V1}/history", params={"limit": 1}).json()["items"][0]
    assert first["id"] == new["id"]
