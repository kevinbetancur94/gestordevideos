"""DASH real (ffmpeg) bajado por el motor genérico: listar, descargar, unir periodos."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from hls_fixtures import build, ffmpeg
from webserver import Site

from core.api_schema import Settings
from core.contracts import DownloadSpec, EngineError, ErrorCode, Preset, RequestContext
from core.generic.engine import GenericEngine
from core.postprocess.verify import probe


class Flag:
    def is_set(self) -> bool:
        return False


@pytest.fixture(scope="module")
def dash(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = build(tmp_path_factory.mktemp("dash-src")).root
    out = tmp_path_factory.mktemp("dash")
    ffmpeg("-i", str(root / "src.mp4"), "-c", "copy", "-f", "dash",
           "-seg_duration", "2",
           "-use_template", "1", "-use_timeline", "1",
           "-init_seg_name", "init-$RepresentationID$.m4s",
           "-media_seg_name", "chunk-$RepresentationID$-$Number%05d$.m4s",
           str(out / "out.mpd"))  # fmt: skip
    return out


@pytest.fixture
def site(dash: Path) -> Iterator[Site]:
    server = Site().start()
    for file in dash.iterdir():
        server.add("/" + file.name, file.read_bytes())
    server.extra["/out.mpd"] = {"Content-Type": "application/dash+xml"}
    yield server
    server.stop()


def engine() -> GenericEngine:
    settings = Settings(download_dir="/tmp/x", allow_private_networks=True)
    return GenericEngine(settings)


def test_analyze_lists_video_variant_and_duration(site: Site) -> None:
    info = engine().analyze(site.base + "/out.mpd", RequestContext())
    assert info.is_live is False
    assert info.duration_s == pytest.approx(6.0, rel=0.1)
    assert [v.id for v in info.variants] == ["v0"]
    assert info.variants[0].height == 48 and info.variants[0].has_audio


def test_download_joins_video_and_audio(site: Site, tmp_path: Path) -> None:
    seen: list[int] = []
    [out] = engine().download(
        DownloadSpec(url=site.base + "/out.mpd"),
        tmp_path,
        lambda p: seen.append(p.segments_done or 0),
        Flag(),
    )
    info = probe(out)
    assert info.duration_s == pytest.approx(6.0, rel=0.1)
    assert info.has_video and info.has_audio
    assert seen and seen[-1] == 8  # 2 inicializaciones + 6 segmentos


def test_audio_preset_gives_m4a_without_video(site: Site, tmp_path: Path) -> None:
    spec = DownloadSpec(url=site.base + "/out.mpd", preset=Preset.AUDIO)
    [out] = engine().download(spec, tmp_path, lambda p: None, Flag())
    info = probe(out)
    assert out.suffix == ".m4a" and info.has_audio and not info.has_video


def test_resume_reuses_pieces(site: Site, tmp_path: Path) -> None:
    spec = DownloadSpec(url=site.base + "/out.mpd")
    engine().download(spec, tmp_path, lambda p: None, Flag())
    before = len(site.hits("/chunk-0-00001.m4s"))
    engine().download(spec, tmp_path, lambda p: None, Flag())
    assert len(site.hits("/chunk-0-00001.m4s")) == before


def test_two_periods_are_concatenated(site: Site, dash: Path, tmp_path: Path) -> None:
    text = (dash / "out.mpd").read_text()
    period = re.search(r"<Period.*?</Period>", text, re.S)
    assert period
    first = period.group(0).replace('start="PT0.0S"', 'start="PT0.0S" duration="PT6S"')
    second = first.replace('id="0"', 'id="1"', 1).replace(
        'start="PT0.0S"', 'start="PT6S"'
    )
    site.add("/two.mpd", text.replace(period.group(0), first + second)
             .replace("PT6.0S", "PT12.0S"))  # fmt: skip
    [out] = engine().download(
        DownloadSpec(url=site.base + "/two.mpd"), tmp_path, lambda p: None, Flag()
    )
    assert probe(out).duration_s == pytest.approx(12.0, rel=0.1)


def test_drm_and_live_are_refused(site: Site, dash: Path, tmp_path: Path) -> None:
    text = (dash / "out.mpd").read_text()
    protected = text.replace("<Period", "<ContentProtection/><Period", 1)
    site.add("/drm.mpd", protected)
    with pytest.raises(EngineError) as drm:
        engine().analyze(site.base + "/drm.mpd", RequestContext())
    assert drm.value.code is ErrorCode.DRM
    site.add("/live.mpd", text.replace('type="static"', 'type="dynamic"'))
    info = engine().analyze(site.base + "/live.mpd", RequestContext())
    assert info.is_live
    with pytest.raises(EngineError) as live:
        engine().download(
            DownloadSpec(url=site.base + "/live.mpd"), tmp_path, lambda p: None, Flag()
        )
    assert live.value.code is ErrorCode.UNSUPPORTED_URL
