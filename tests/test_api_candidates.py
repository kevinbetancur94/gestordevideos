"""Candidatos del sniffer en la API real, con un servidor local que exige cookie."""

import shutil
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import HEADERS, TOKEN, V1
from test_api_real import wait
from test_queue import FakeEngine, clip  # noqa: F401  (clip es un fixture)

from api.real import RealBackend
from api.server import create_app
from core.api_schema import Candidate, Download
from core.storage import config
from core.storage.paths import Paths

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)
MASTER = (
    "#EXTM3U\n"
    "#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360\nlow/index.m3u8\n"
    "#EXT-X-STREAM-INF:BANDWIDTH=2400000,RESOLUTION=1280x720\nhigh/index.m3u8\n"
)


class Site(BaseHTTPRequestHandler):
    """El manifiesto solo se sirve con la cookie de sesión."""

    def do_GET(self) -> None:
        if "sid=ok" not in (self.headers.get("Cookie") or ""):
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.apple.mpegurl")
        self.end_headers()
        self.wfile.write(MASTER.encode())

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def site() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def serve(tmp_path: Path, clip: Path, private: bool) -> Iterator[TestClient]:  # noqa: F811
    paths = Paths(tmp_path)
    settings = config.default_settings()
    settings.download_dir = str(tmp_path / "salida")
    settings.allow_private_networks = private
    config.save(settings, paths.settings)
    backend = RealBackend(paths, lambda s, j: FakeEngine(clip), tick_s=0.02)
    with TestClient(
        create_app(backend, TOKEN), base_url="http://127.0.0.1", headers=HEADERS
    ) as c:
        yield c


@pytest.fixture
def client(tmp_path: Path, clip: Path) -> Iterator[TestClient]:  # noqa: F811
    yield from serve(tmp_path, clip, private=True)  # el servidor de prueba es local


@pytest.fixture
def strict(tmp_path: Path, clip: Path) -> Iterator[TestClient]:  # noqa: F811
    yield from serve(tmp_path, clip, private=False)


def post(client: TestClient, url: str, cookie: str | None = None) -> Candidate:
    context = {"cookie": cookie} if cookie else {}
    body = {"url": url, "page_url": "https://pagina.test/ver", "context": context}
    response = client.post(f"{V1}/candidates", json=body)
    assert response.status_code == 200, response.text
    return Candidate.model_validate(response.json())


def status_of(client: TestClient, id: str) -> str:
    found = [Candidate.model_validate(c) for c in client.get(f"{V1}/candidates").json()]
    return next(c.status for c in found if c.id == id)


def settle(client: TestClient, id: str, wanted: str) -> Callable[[], bool]:
    return lambda: status_of(client, id) == wanted


def test_probe_uses_the_captured_cookie(client: TestClient, site: str) -> None:
    good = post(client, f"{site}/a/master.m3u8", "sid=ok")
    assert good.status == "probing"
    wait(settle(client, good.id, "valid"))
    found = next(c for c in client.get(f"{V1}/candidates").json() if c["id"] == good.id)
    assert found["variant_count"] == 2 and found["max_height"] == 720
    assert "sid=ok" not in client.get(f"{V1}/candidates").text  # la cookie nunca sale

    bad = post(client, f"{site}/b/master.m3u8")
    wait(settle(client, bad.id, "forbidden"))


def test_download_candidate_enqueues_with_context(
    client: TestClient, site: str
) -> None:
    good = post(client, f"{site}/a/master.m3u8", "sid=ok")
    wait(settle(client, good.id, "valid"))
    response = client.post(f"{V1}/candidates/{good.id}/download")
    assert response.status_code == 200, response.text
    job = Download.model_validate(response.json())
    assert job.url == good.url
    wait(lambda: client.get(f"{V1}/history").json()["total"] == 1)


def test_rejections_and_clear(client: TestClient, site: str) -> None:
    body = {"url": f"{site}/seg-1.ts", "page_url": "https://p.test", "context": {}}
    assert (
        client.post(f"{V1}/candidates", json=body).status_code == 422
    )  # segmento suelto
    assert client.post(f"{V1}/candidates/x/download").status_code == 404
    bad = post(client, f"{site}/c/master.m3u8")
    wait(settle(client, bad.id, "forbidden"))
    assert client.post(f"{V1}/candidates/{bad.id}/download").status_code == 409
    assert client.delete(f"{V1}/candidates").status_code == 204
    assert client.get(f"{V1}/candidates").json() == []


def test_private_networks_are_refused_by_default(strict: TestClient, site: str) -> None:
    body = {"url": f"{site}/a/master.m3u8", "page_url": "https://p.test", "context": {}}
    assert strict.post(f"{V1}/candidates", json=body).status_code == 422
    assert strict.get(f"{V1}/candidates").json() == []
