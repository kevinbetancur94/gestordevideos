"""Del manifiesto a la historia: cola real + cadena de motores + descarga genérica."""

import shutil
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hls_fixtures import Assets, build, serve_encrypted, serve_plain
from test_api import HEADERS, TOKEN, V1
from webserver import Reply, Req, Site

from api.real import RealBackend
from api.server import create_app
from core.api_schema import CreateResult, Download, DownloadList
from core.contracts import EngineError, ErrorCode
from core.engine.chain import ChainEngine
from core.generic.engine import GenericEngine
from core.postprocess.verify import probe
from core.storage import config
from core.storage.paths import Paths

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)


class NoYtDlp:
    """yt-dlp que no reconoce nada: obliga a pasar por el genérico."""

    name = "yt-dlp"

    def analyze(self, url, context):  # type: ignore[no-untyped-def]
        raise EngineError(ErrorCode.UNSUPPORTED_URL)

    def download(self, *args):  # type: ignore[no-untyped-def]
        raise AssertionError("no debería usarse")


@pytest.fixture(scope="module")
def assets(tmp_path_factory: pytest.TempPathFactory) -> Assets:
    return build(tmp_path_factory.mktemp("e2e"))


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site().start()
    yield server
    server.stop()


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    paths = Paths(tmp_path)
    settings = config.default_settings()
    settings.download_dir = str(tmp_path / "salida")
    settings.allow_private_networks = True  # el servidor de pruebas es 127.0.0.1
    config.save(settings, paths.settings)
    backend = RealBackend(
        paths,
        lambda s, j: ChainEngine(NoYtDlp(), GenericEngine(s, j)),
        tick_s=0.02,
    )
    with TestClient(create_app(backend, TOKEN), base_url="http://127.0.0.1",
                    headers=HEADERS) as client:  # fmt: skip
        yield client


def wait(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 40
    while not check():
        assert time.monotonic() < deadline, "tiempo agotado"
        time.sleep(0.05)


def run(client: TestClient, url: str) -> Download:
    response = client.post(f"{V1}/downloads", json={"items": [{"url": url}]})
    assert response.status_code == 200, response.text
    job = CreateResult.model_validate(response.json()).created[0].id

    def current() -> Download:
        found = DownloadList.model_validate(client.get(f"{V1}/history").json()).items
        return next(d for d in found if d.id == job)

    wait(lambda: current().state in ("completed", "failed"))
    return current()


def test_hls_manifest_completes_and_is_verified(
    client: TestClient, site: Site, assets: Assets
) -> None:
    serve_plain(site, assets)
    done = run(client, site.base + "/i.m3u8")
    assert done.state == "completed", done.error
    assert done.path and probe(Path(done.path)).has_video
    assert done.duration_s == pytest.approx(6.0, rel=0.1)


def test_aes128_manifest_completes(
    client: TestClient, site: Site, assets: Assets
) -> None:
    serve_encrypted(site, assets)
    done = run(client, site.base + "/e.m3u8")
    assert done.state == "completed", done.error
    assert done.path and probe(Path(done.path)).has_audio


def test_direct_mp4_completes(client: TestClient, site: Site, assets: Assets) -> None:
    site.add("/clip.mp4", assets.read("src.mp4"))
    site.extra["/clip.mp4"] = {"Content-Type": "video/mp4"}
    done = run(client, site.base + "/clip.mp4")
    assert done.state == "completed", done.error


def test_forbidden_manifest_fails_with_an_actionable_code(
    client: TestClient, site: Site
) -> None:
    site.add("/p.m3u8", lambda r: Reply(403))
    done = run(client, site.base + "/p.m3u8")
    assert done.state == "failed"
    assert done.error and done.error.code == "forbidden_referer"


def test_live_recording_is_stopped_by_the_user_and_kept(
    client: TestClient, site: Site, assets: Assets
) -> None:
    serve_plain(site, assets)
    live = (
        "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:0\n"
        "#EXTINF:2.0,\ns0.ts\n#EXTINF:2.0,\ns1.ts\n"
    )
    site.add("/live.m3u8", live)
    response = client.post(
        f"{V1}/downloads", json={"items": [{"url": site.base + "/live.m3u8"}]}
    )
    job = CreateResult.model_validate(response.json()).created[0].id

    def current() -> Download:
        found = DownloadList.model_validate(client.get(f"{V1}/history").json()).items
        return next(d for d in found if d.id == job)

    wait(lambda: len(site.hits("/s1.ts")) >= 1)
    stopped = client.post(f"{V1}/downloads/{job}/stop")
    assert stopped.status_code == 200, stopped.text
    wait(lambda: current().state in ("completed", "failed"))
    done = current()
    assert done.state == "completed", done.error
    assert done.is_live
    assert done.path and probe(Path(done.path)).duration_s == pytest.approx(
        4.0, rel=0.2
    )
    again = client.post(f"{V1}/downloads/{job}/stop")
    assert again.status_code == 409


def test_pause_and_resume_do_not_download_again(
    client: TestClient, site: Site, assets: Assets
) -> None:
    for name in ("i.m3u8", "s0.ts", "s2.ts"):
        site.add(f"/{name}", assets.read(name))
    slow = assets.read("s1.ts")
    gate = {"open": False}

    def segment(request: Req) -> Reply:
        deadline = time.monotonic() + 10
        while not gate["open"] and time.monotonic() < deadline:
            time.sleep(0.02)
        return Reply(200, slow)

    site.add("/s1.ts", segment)
    response = client.post(
        f"{V1}/downloads", json={"items": [{"url": site.base + "/i.m3u8"}]}
    )
    job = CreateResult.model_validate(response.json()).created[0].id

    def current() -> Download:
        found = DownloadList.model_validate(client.get(f"{V1}/history").json()).items
        return next(d for d in found if d.id == job)

    wait(lambda: len(site.hits("/s1.ts")) >= 1 and len(site.hits("/s0.ts")) >= 1)
    assert client.post(f"{V1}/downloads/{job}/pause").status_code == 200
    wait(lambda: current().state == "queued")
    first_hits = len(site.hits("/s0.ts"))
    gate["open"] = True
    assert client.post(f"{V1}/downloads/{job}/resume").status_code == 200
    wait(lambda: current().state in ("completed", "failed"))
    assert current().state == "completed", current().error
    assert len(site.hits("/s0.ts")) == first_hits  # reutilizada, no rebajada
