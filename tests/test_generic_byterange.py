"""EXT-X-MAP + BYTERANGE (un solo archivo) y segmento faltante: no se da por bueno."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from hls_fixtures import build, ffmpeg
from webserver import Reply, Site

from core.api_schema import Settings
from core.contracts import DownloadSpec, EngineError, ErrorCode
from core.generic.engine import GenericEngine
from core.postprocess.verify import probe


class Flag:
    def is_set(self) -> bool:
        return False


@pytest.fixture(scope="module")
def single(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = build(tmp_path_factory.mktemp("br-src")).root
    out = tmp_path_factory.mktemp("br")
    ffmpeg("-i", str(root / "src.mp4"), "-c", "copy", "-f", "hls", "-hls_time", "2",
           "-hls_list_size", "0", "-hls_segment_type", "fmp4",
           "-hls_flags", "single_file", "-hls_fmp4_init_filename", "init.mp4",
           "-hls_segment_filename", str(out / "all.m4s"),
           str(out / "b.m3u8"))  # fmt: skip
    return out


@pytest.fixture
def site(single: Path) -> Iterator[Site]:
    server = Site().start()
    server.add("/b.m3u8", (single / "b.m3u8").read_bytes())
    server.add("/all.m4s", (single / "all.m4s").read_bytes())
    yield server
    server.stop()


def engine() -> GenericEngine:
    settings = Settings(
        download_dir="/tmp/x", allow_private_networks=True, segment_retries=2
    )
    return GenericEngine(settings)


def test_single_file_byteranges_download_and_play(site: Site, tmp_path: Path) -> None:
    [out] = engine().download(
        DownloadSpec(url=site.base + "/b.m3u8"), tmp_path, lambda p: None, Flag()
    )
    info = probe(out)
    assert info.duration_s == pytest.approx(6.0, rel=0.1)
    assert info.has_video and info.has_audio
    ranges = {r.headers.get("Range") for r in site.hits("/all.m4s")}
    assert None not in ranges and len(ranges) >= 4  # init + 3 trozos, nunca el archivo


def test_resume_does_not_ask_again_for_finished_ranges(
    site: Site, tmp_path: Path
) -> None:
    spec = DownloadSpec(url=site.base + "/b.m3u8")
    engine().download(spec, tmp_path, lambda p: None, Flag())
    before = len(site.hits("/all.m4s"))
    engine().download(spec, tmp_path, lambda p: None, Flag())
    assert len(site.hits("/all.m4s")) == before


def test_a_missing_segment_fails_and_leaves_no_media(
    site: Site, single: Path, tmp_path: Path
) -> None:
    text = (single / "b.m3u8").read_text()
    site.add("/b.m3u8", text)
    site.add("/all.m4s", lambda r: Reply(404))
    with pytest.raises(EngineError) as raised:
        engine().download(
            DownloadSpec(url=site.base + "/b.m3u8"), tmp_path, lambda p: None, Flag()
        )
    assert raised.value.code is ErrorCode.NETWORK
    assert not list(tmp_path.glob("media.*"))
