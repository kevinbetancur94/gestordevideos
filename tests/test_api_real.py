"""API real sobre el núcleo, con motor simulado."""

import shutil
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import HEADERS, TOKEN, V1, WS_HEADERS
from test_queue import FakeEngine, clip  # noqa: F401  (clip es un fixture)

from api.real import RealBackend
from api.server import create_app
from core.api_schema import ApiError, CreateResult, Download, DownloadList, Health
from core.contracts import DownloadSpec, JobState
from core.storage import config
from core.storage.database import Database
from core.storage.paths import Paths, try_lock

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    paths = Paths(tmp_path)
    settings = config.default_settings()
    settings.download_dir = str(tmp_path / "salida")
    config.save(settings, paths.settings)
    return paths


@pytest.fixture
def client(paths: Paths, clip: Path) -> Iterator[TestClient]:  # noqa: F811
    backend = RealBackend(
        paths,
        lambda s, j: FakeEngine(clip),
        resolver=lambda host: ["93.184.216.34"],
        tick_s=0.02,
    )
    app = create_app(backend, TOKEN)
    with TestClient(app, base_url="http://127.0.0.1", headers=HEADERS) as client:
        yield client


def wait(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 20
    while not check():
        assert time.monotonic() < deadline, "tiempo agotado"
        time.sleep(0.02)


def add(client: TestClient, url: str, **extra: object) -> CreateResult:
    body = {"items": [{"url": url} | extra]}
    response = client.post(f"{V1}/downloads", json=body)
    assert response.status_code == 200, response.text
    return CreateResult.model_validate(response.json())


def state(client: TestClient, job: str) -> Download:
    items = client.get(f"{V1}/history").json()
    found = DownloadList.model_validate(items).items
    return next(d for d in found if d.id == job)


def test_download_events_history_and_delete(client: TestClient, paths: Paths) -> None:
    Health.model_validate(client.get(f"{V1}/health").json())
    with client.websocket_connect(f"{V1}/events", headers=WS_HEADERS) as socket:
        job = add(client, "https://a.test/uno").created[0].id
        states: list[str] = []
        while not states or states[-1] != "completed":
            event = socket.receive_json()
            if event["type"] == "download":
                states.append(event["download"]["state"])
        assert {"queued", "downloading", "processing"} <= set(states)
    done = state(client, job)
    assert done.path and Path(done.path).exists()
    assert add(client, "https://a.test/uno").skipped_urls
    assert "analizando" in client.get(f"{V1}/downloads/{job}/log").text
    assert client.post(f"{V1}/downloads/{job}/pause").status_code == 409
    assert client.delete(f"{V1}/history/{job}?delete_file=true").status_code == 204
    assert not Path(done.path).exists()
    assert client.get(f"{V1}/downloads/{job}/log").status_code == 404


def test_failure_persists_until_dismissed(client: TestClient) -> None:
    job = add(client, "https://a.test/drm").created[0].id
    wait(lambda: state(client, job).state == "failed")
    error = state(client, job).error
    assert error and error.code == "drm"
    client.post(f"{V1}/downloads/{job}/dismiss")
    assert client.get(f"{V1}/downloads").json()["total"] == 0
    assert client.get(f"{V1}/history").json()["total"] == 1


def test_invalid_url_adds_nothing(client: TestClient) -> None:
    body = {"items": [{"url": "https://a.test/v"}, {"url": "ftp://x"}]}
    response = client.post(f"{V1}/downloads", json=body)
    assert response.status_code == 422
    assert ApiError.model_validate(response.json()).code == "unsupported_url"
    assert client.get(f"{V1}/history").json()["total"] == 0


def test_settings_cookies_and_empty_sniffer(client: TestClient, paths: Paths) -> None:
    settings = client.get(f"{V1}/settings").json()
    changed = client.put(f"{V1}/settings", json=settings | {"max_concurrent": 5})
    assert changed.status_code == 200
    assert config.load(paths.settings).max_concurrent == 5
    for bad in ({"filename_template": "../{titulo}"}, {"download_dir": "relativa"}):
        assert client.put(f"{V1}/settings", json=settings | bad).status_code == 422
    assert client.post(f"{V1}/settings/reset").json()["max_concurrent"] == 3
    content = ".a.test\tTRUE\t/\tFALSE\t0\tsid\tSECRETO\n"
    imported = client.post(f"{V1}/cookies/import", json={"content": content})
    assert imported.json()[0]["domain"] == "a.test" and "SECRETO" not in imported.text
    assert client.delete(f"{V1}/cookies/a.test").status_code == 204
    assert client.get(f"{V1}/candidates").json() == []
    assert client.post(f"{V1}/candidates/x/download").status_code == 404


def test_server_owns_the_queue(client: TestClient, paths: Paths) -> None:
    assert try_lock(paths.lock) is None


def test_retry_applies_folder_and_headers(client: TestClient, paths: Paths) -> None:
    job = add(client, "https://a.test/drm").created[0].id
    wait(lambda: state(client, job).state == "failed")
    folder = str(paths.base / "otra")
    body = {"directory": folder, "referer": "https://a.test/", "user_agent": "UA/9"}
    response = client.post(f"{V1}/downloads/{job}/retry", json=body)
    assert response.status_code == 200, response.text
    row = Database(paths.database).get(job)  # lo que usará el motor
    spec = DownloadSpec.model_validate_json(row.spec_json)
    assert spec.directory == folder
    assert spec.context.referer == "https://a.test/"
    assert spec.context.user_agent == "UA/9"


def test_retry_rejects_relative_folder(client: TestClient) -> None:
    job = add(client, "https://a.test/drm").created[0].id
    wait(lambda: state(client, job).state == "failed")
    response = client.post(f"{V1}/downloads/{job}/retry", json={"directory": "x/y"})
    assert response.status_code == 422


def _write_fake(path: Path, version: str) -> None:
    path.write_text(f"#!/bin/sh\necho {version}\n", encoding="utf-8")
    path.chmod(0o755)


def _read_fake_version(path: str | Path | None, *_: str) -> str | None:
    if not path or not Path(path).is_file():
        return None
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return lines[-1].removeprefix("echo ").strip() if lines else None


def fake_binary(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, version: str) -> Path:
    binary = tmp_path / "yt-dlp"
    _write_fake(binary, version)
    monkeypatch.setattr("api.real.default_binary", lambda: binary)
    if sys.platform == "win32":
        monkeypatch.setattr("api.real.tool_version", _read_fake_version)
        monkeypatch.setattr("core.updater.ytdlp.run_version", _read_fake_version)
    return binary


def test_ytdlp_update_and_restore_endpoints(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from core.updater import ytdlp

    binary = fake_binary(monkeypatch, tmp_path, "2099.01.01")
    monkeypatch.setattr(
        ytdlp,
        "update",
        lambda path: ytdlp.UpdateResult("2000.01.01", "2099.01.01", True),
    )
    done = client.post(f"{V1}/tools/ytdlp/update")
    assert done.status_code == 200, done.text
    assert done.json()["after"] == "2099.01.01" and done.json()["changed"] is True
    assert client.get(f"{V1}/health").json()["ytdlp_version"] == "2099.01.01"
    monkeypatch.setattr(
        ytdlp,
        "update",
        lambda path: ytdlp.UpdateResult("2099.01.01", "2099.01.01", False),
    )
    assert client.post(f"{V1}/tools/ytdlp/update").json()["changed"] is False
    assert client.post(f"{V1}/tools/ytdlp/restore").status_code == 409  # sin .bak
    _write_fake(ytdlp.backup_of(binary), "2000.01.01")
    back = client.post(f"{V1}/tools/ytdlp/restore")
    assert back.status_code == 200 and back.json()["after"] == "2000.01.01"


def test_ytdlp_update_failure_is_a_clear_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from core.updater import ytdlp

    fake_binary(monkeypatch, tmp_path, "2000.01.01")

    def boom(path: Path) -> ytdlp.UpdateResult:
        raise ytdlp.UpdateError("el checksum del binario descargado no coincide")

    monkeypatch.setattr(ytdlp, "update", boom)
    failed = client.post(f"{V1}/tools/ytdlp/update")
    assert failed.status_code == 409
    assert "checksum" in ApiError.model_validate(failed.json()).detail


def test_ytdlp_update_waits_for_the_queue(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_binary(monkeypatch, tmp_path, "2000.01.01")
    add(client, "https://example.test/video")
    busy = client.post(f"{V1}/tools/ytdlp/update")
    assert busy.status_code == 409 and "descargas" in busy.json()["detail"]


def test_clear_history_removes_finished_entries_but_not_files(
    client: TestClient,
) -> None:
    job = add(client, "https://example.com/limpiar").created[0].id
    wait(lambda: state(client, job).state is JobState.COMPLETED)
    path = Path(state(client, job).path or "")
    assert path.exists()
    assert client.delete(f"{V1}/history?state=queued").status_code == 422
    other = client.delete(f"{V1}/history", params={"state": "failed"})
    assert other.json() == {"removed": 0} and state(client, job)
    done = client.delete(f"{V1}/history")
    assert done.status_code == 200 and done.json() == {"removed": 1}
    assert client.get(f"{V1}/history").json()["total"] == 0
    assert path.exists()  # el archivo descargado se conserva
    # Limpiar el historial no saca el video de la biblioteca ni de sus datos.
    library = client.get(f"{V1}/history", params={"library": True}).json()
    assert [d["id"] for d in library["items"]] == [job]
    assert client.get(f"{V1}/downloads").json()["total"] == 0
    # Solo borrar el archivo lo quita de la biblioteca.
    assert client.delete(f"{V1}/history/{job}?delete_file=true").status_code == 204
    assert not path.exists()
    assert client.get(f"{V1}/history", params={"library": True}).json()["total"] == 0


def test_removing_one_history_entry_keeps_the_video_in_the_library(
    client: TestClient,
) -> None:
    job = add(client, "https://example.com/uno-solo").created[0].id
    wait(lambda: state(client, job).state is JobState.COMPLETED)
    assert client.delete(f"{V1}/history/{job}").status_code == 204
    assert client.get(f"{V1}/history").json()["total"] == 0
    library = client.get(f"{V1}/history", params={"library": True}).json()
    assert [d["id"] for d in library["items"]] == [job]


def test_dismiss_all_clears_completed_from_downloads_but_keeps_history(
    client: TestClient,
) -> None:
    first = add(client, "https://example.com/limpiar-1").created[0].id
    second = add(client, "https://example.com/limpiar-2").created[0].id
    wait(lambda: state(client, first).state is JobState.COMPLETED)
    wait(lambda: state(client, second).state is JobState.COMPLETED)
    reply = client.post(f"{V1}/downloads/dismiss", params={"state": "completed"})
    assert reply.status_code == 200 and reply.json() == {"removed": 2}
    assert client.get(f"{V1}/downloads").json()["items"] == []
    assert client.get(f"{V1}/history").json()["total"] == 2
    bad = client.post(f"{V1}/downloads/dismiss", params={"state": "queued"})
    assert bad.status_code == 422


def test_tool_versions_that_failed_at_startup_are_retried(
    paths: Paths,
    clip: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers = iter([None, "ffmpeg 7"])
    real = RealBackend._probe_versions

    def flaky() -> dict[str, str | None]:
        found = real()
        found["ffmpeg_version"] = next(answers, "ffmpeg 7")
        return found

    monkeypatch.setattr(RealBackend, "_probe_versions", staticmethod(flaky))
    monkeypatch.setattr("api.real.VERSION_RETRY_S", 0.05)
    backend = RealBackend(
        paths,
        lambda s, j: FakeEngine(clip),
        resolver=lambda host: ["93.184.216.34"],
        tick_s=0.02,
    )
    backend.start()
    try:
        assert backend._versions["ffmpeg_version"] is None  # falló al arrancar
        wait(lambda: backend._versions["ffmpeg_version"] == "ffmpeg 7")
    finally:
        backend.close()
