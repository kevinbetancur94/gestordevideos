"""Motor genérico y cadena yt-dlp → genérico."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from hls_fixtures import Assets, build, serve_plain
from pydantic import SecretStr
from webserver import Reply, Site

from core.api_schema import Settings
from core.auth.cookies import Cookie, CookieJar
from core.contracts import (
    DownloadSpec,
    EngineError,
    ErrorCode,
    MediaInfo,
    Preset,
    RequestContext,
)
from core.engine.chain import ChainEngine, prefers_generic
from core.generic.engine import GenericEngine, title_from
from core.postprocess.verify import probe


class Flag:
    def is_set(self) -> bool:
        return False


@pytest.fixture(scope="module")
def assets(tmp_path_factory: pytest.TempPathFactory) -> Assets:
    return build(tmp_path_factory.mktemp("eng"))


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site().start()
    yield server
    server.stop()


def engine(jar: CookieJar | None = None) -> GenericEngine:
    settings = Settings(
        download_dir="/tmp/x", allow_private_networks=True, segment_retries=2
    )
    return GenericEngine(settings, jar)


def serve_mp4(site: Site, assets: Assets) -> bytes:
    data = assets.read("src.mp4")
    site.add("/clip.mp4", data)
    site.extra["/clip.mp4"] = {"Content-Type": "video/mp4", "ETag": '"v1"'}
    return data


def test_analyze_hls_master_lists_variants_and_duration(
    site: Site, assets: Assets
) -> None:
    serve_plain(site, assets)
    site.add(
        "/m.m3u8",
        "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=64x48\ni.m3u8\n",
    )
    info = engine().analyze(site.base + "/m.m3u8", RequestContext())
    assert info.engine == "generic" and not info.is_live
    assert [v.height for v in info.variants] == [48]
    assert info.duration_s == pytest.approx(6.0, rel=0.1)


def test_analyze_live_playlist_is_flagged(site: Site) -> None:
    site.add("/l.m3u8", "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nx.ts\n")
    assert engine().analyze(site.base + "/l.m3u8", RequestContext()).is_live


def test_analyze_direct_media_by_content(site: Site, assets: Assets) -> None:
    data = serve_mp4(site, assets)
    site.add("/sin-extension", data)  # sin .mp4 ni tipo: se reconoce por los bytes
    info = engine().analyze(site.base + "/sin-extension", RequestContext())
    assert info.variants[0].size_bytes == len(data)
    assert title_from(site.base + "/clip.mp4") == "clip"


def test_analyze_rejects_html_and_maps_http_errors(site: Site) -> None:
    site.add("/p", "<html>hola</html>")
    site.add("/403", lambda r: Reply(403))
    site.add("/410", lambda r: Reply(410))
    for path, code in (
        ("/p", ErrorCode.UNSUPPORTED_URL),
        ("/403", ErrorCode.FORBIDDEN_REFERER),
        ("/410", ErrorCode.TOKEN_EXPIRED),
    ):
        with pytest.raises(EngineError) as raised:
            engine().analyze(site.base + path, RequestContext())
        assert raised.value.code is code


def test_direct_download_and_resume_by_range(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    data = serve_mp4(site, assets)
    folder = tmp_path / "w"
    folder.mkdir()
    (folder / "media.part").write_bytes(data[:5000])  # quedó a medias
    (folder / "direct.json").write_text(json.dumps({"etag": '"v1"', "size": len(data)}))
    spec = DownloadSpec(url=site.base + "/clip.mp4")
    [output] = engine().download(spec, folder, lambda p: None, Flag())
    assert output.name == "media.mp4" and output.read_bytes() == data
    assert site.hits("/clip.mp4")[-1].headers["Range"] == "bytes=5000-"


def test_direct_download_restarts_if_the_file_changed(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    data = serve_mp4(site, assets)
    folder = tmp_path / "w"
    folder.mkdir()
    (folder / "media.part").write_bytes(b"basura" * 100)
    (folder / "direct.json").write_text(json.dumps({"etag": '"viejo"', "size": 1}))
    [output] = engine().download(
        DownloadSpec(url=site.base + "/clip.mp4"), folder, lambda p: None, Flag()
    )
    assert output.read_bytes() == data


def test_hls_download_through_the_engine(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    serve_plain(site, assets)
    [output] = engine().download(
        DownloadSpec(url=site.base + "/i.m3u8"), tmp_path, lambda p: None, Flag()
    )
    assert probe(output).duration_s == pytest.approx(6.0, rel=0.1)


def test_jar_cookies_are_used_when_the_context_has_none(
    site: Site, tmp_path: Path
) -> None:
    jar = CookieJar(tmp_path / "cookies.txt")
    jar.add([Cookie("127.0.0.1", "sid", "zzz")])
    site.add("/l.m3u8", "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nx.ts\n")
    engine(jar).analyze(site.base + "/l.m3u8", RequestContext())
    assert site.hits("/l.m3u8")[0].headers["Cookie"] == "sid=zzz"
    own = RequestContext(cookie=SecretStr("mia=1"))
    engine(jar).analyze(site.base + "/l.m3u8", own)
    assert site.hits("/l.m3u8")[-1].headers["Cookie"] == "mia=1"


# --- cadena


class Stub:
    def __init__(self, name: str, error: ErrorCode | None = None) -> None:
        self.name, self.error = name, error
        self.analyzed: list[str] = []
        self.downloaded: list[str] = []

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        self.analyzed.append(url)
        if self.error:
            raise EngineError(self.error)
        return MediaInfo(url=url, engine=self.name, title="t")

    def download(self, spec, work_dir, on_progress, cancel):  # type: ignore[no-untyped-def]
        self.downloaded.append(spec.url)
        return [work_dir / "x.mp4"]


def test_order_manifests_generic_first_the_rest_ytdlp_first() -> None:
    assert prefers_generic("https://c.test/a/master.m3u8?t=1")
    assert prefers_generic("https://c.test/v.mp4")
    assert not prefers_generic("https://youtube.test/watch?v=1")
    y, g = Stub("yt"), Stub("gen")
    chain = ChainEngine(y, g)
    assert chain.analyze("https://c.test/m.m3u8", RequestContext()).engine == "gen"
    assert chain.analyze("https://s.test/watch", RequestContext()).engine == "yt"


def test_falls_back_on_unsupported_but_not_on_definitive_errors(tmp_path: Path) -> None:
    y, g = Stub("yt", ErrorCode.UNSUPPORTED_URL), Stub("gen")
    chain = ChainEngine(y, g)
    url = "https://s.test/watch"
    assert chain.analyze(url, RequestContext()).engine == "gen"
    chain.download(DownloadSpec(url=url), tmp_path, lambda p: None, Flag())
    assert g.downloaded == [url] and not y.downloaded
    for code in (ErrorCode.DRM, ErrorCode.GEO_BLOCKED, ErrorCode.LOGIN_REQUIRED):
        blocked = ChainEngine(Stub("yt", code), Stub("gen"))
        with pytest.raises(EngineError) as raised:
            blocked.analyze(url, RequestContext())
        assert raised.value.code is code


def test_both_failing_reports_the_first_engines_error() -> None:
    chain = ChainEngine(
        Stub("yt", ErrorCode.EXTRACTOR_OUTDATED), Stub("gen", ErrorCode.UNSUPPORTED_URL)
    )
    with pytest.raises(EngineError) as raised:
        chain.analyze("https://s.test/watch", RequestContext())
    assert raised.value.code is ErrorCode.EXTRACTOR_OUTDATED


def test_guest_quality_is_flagged_and_the_download_asks_for_login(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    serve_plain(site, assets)
    site.add(
        "/m.m3u8",
        "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=64x48\ni.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=6000000,RESOLUTION=1920x1080\nhd.m3u8\n",
    )
    site.add("/hd.m3u8", lambda r: Reply(403))
    info = engine().analyze(site.base + "/m.m3u8", RequestContext())
    assert info.guest_quality_limited
    assert [v.accessible for v in info.variants] == [True, False]
    assert info.duration_s == pytest.approx(6.0, rel=0.1)  # mide con la que sí abre
    with pytest.raises(EngineError) as raised:
        engine().download(
            DownloadSpec(url=site.base + "/m.m3u8"), tmp_path, lambda p: None, Flag()
        )
    assert raised.value.code is ErrorCode.LOGIN_REQUIRED


@pytest.mark.parametrize("fmt", ["mp3", "opus", "m4a"])
def test_audio_preset_converts_to_the_requested_format(
    site: Site, assets: Assets, tmp_path: Path, fmt: str
) -> None:
    serve_plain(site, assets)
    spec = DownloadSpec(
        url=site.base + "/i.m3u8", preset=Preset.AUDIO, audio_format=fmt
    )
    [out] = engine().download(spec, tmp_path, lambda p: None, Flag())
    assert out.suffix == f".{fmt}"
    info = probe(out)
    assert info.has_audio and not info.has_video
    assert info.duration_s == pytest.approx(6.0, rel=0.15)
