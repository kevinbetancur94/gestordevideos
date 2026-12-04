"""Grabación de HLS en directo con segmentos reales: ventana deslizante, fin, tope."""

import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from hls_fixtures import Assets, build
from webserver import Reply, Req, Site

from core.api_schema import Settings
from core.contracts import DownloadSpec, EngineError, RequestContext
from core.engine.download import DownloadCanceled
from core.generic.engine import GenericEngine
from core.generic.http import Fetcher
from core.generic.live import Limits, LiveRecorder
from core.postprocess.verify import probe

HEAD = "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:2\n"


class Flag:
    def is_set(self) -> bool:
        return False


@pytest.fixture(scope="module")
def assets(tmp_path_factory: pytest.TempPathFactory) -> Assets:
    return build(tmp_path_factory.mktemp("live"))


@pytest.fixture
def site(assets: Assets) -> Iterator[Site]:
    server = Site().start()
    for name in ("s0.ts", "s1.ts", "s2.ts"):
        server.add(f"/{name}", assets.read(name))
    yield server
    server.stop()


def playlist(first: int, names: list[str], end: bool = False) -> str:
    body = HEAD + f"#EXT-X-MEDIA-SEQUENCE:{first}\n"
    body += "".join(f"#EXTINF:2.0,\n{n}\n" for n in names)
    return body + ("#EXT-X-ENDLIST\n" if end else "")


def sliding(site: Site) -> None:
    """Cada recarga ve una ventana distinta; la cuarta cierra con ENDLIST."""
    steps = [
        playlist(0, ["s0.ts"]),
        playlist(0, ["s0.ts", "s1.ts"]),
        playlist(1, ["s1.ts", "s2.ts"]),
        playlist(1, ["s1.ts", "s2.ts"], end=True),
    ]
    count = {"n": 0}

    def route(request: Req) -> str:
        index = min(count["n"], len(steps) - 1)
        count["n"] += 1
        return steps[index]

    site.add("/live.m3u8", route)


def recorder(
    site: Site,
    folder: Path,
    finish: Callable[[], bool] = lambda: False,
    limits: Limits | None = None,
    notes: list[str] | None = None,
) -> LiveRecorder:
    context = RequestContext()
    fetcher = Fetcher(context, site.base, retries=2, allow_private=True)
    return LiveRecorder(
        fetcher,
        DownloadSpec(url=site.base + "/live.m3u8"),
        folder,
        Flag(),
        finish,
        lambda p: None,
        limits or Limits(60, 10**9, 3),
        note=(notes if notes is not None else []).append,
        min_wait=0.05,
    )


def test_sliding_window_is_recorded_without_duplicates(
    site: Site, tmp_path: Path
) -> None:
    sliding(site)
    [out] = recorder(site, tmp_path).run(site.base + "/live.m3u8")
    assert probe(out).duration_s == pytest.approx(6.0, rel=0.1)


def test_user_finish_keeps_what_was_recorded(site: Site, tmp_path: Path) -> None:
    site.add("/live.m3u8", playlist(0, ["s0.ts", "s1.ts"]))
    seen = {"n": 0}

    def finish() -> bool:
        seen["n"] += 1
        return seen["n"] > 1

    notes: list[str] = []
    [out] = recorder(site, tmp_path, finish, notes=notes).run(site.base + "/live.m3u8")
    assert probe(out).duration_s == pytest.approx(4.0, rel=0.15)
    assert any("usuario" in n for n in notes)


def test_stale_playlist_ends_the_recording(site: Site, tmp_path: Path) -> None:
    site.add("/live.m3u8", playlist(0, ["s0.ts", "s1.ts"]))
    notes: list[str] = []
    [out] = recorder(site, tmp_path, limits=Limits(60, 10**9, 3), notes=notes).run(
        site.base + "/live.m3u8"
    )
    assert probe(out).duration_s == pytest.approx(4.0, rel=0.15)
    assert any("dejó de avanzar" in n for n in notes)


def test_size_cap_stops_the_recording(site: Site, tmp_path: Path) -> None:
    sliding(site)
    notes: list[str] = []
    recorder(site, tmp_path, limits=Limits(60, 1, 3), notes=notes).run(
        site.base + "/live.m3u8"
    )
    assert any("tope de tamaño" in n for n in notes)


def test_missing_segment_is_skipped_and_reported(site: Site, tmp_path: Path) -> None:
    site.add("/live.m3u8", playlist(0, ["s0.ts", "gone.ts", "s2.ts"], end=True))
    site.add("/gone.ts", lambda r: Reply(404))
    notes: list[str] = []
    [out] = recorder(site, tmp_path, notes=notes).run(site.base + "/live.m3u8")
    # el hueco se queda en las marcas de tiempo (s0 + s2 = 4 s de datos)
    assert probe(out).duration_s >= 3.5
    assert any("ya no está" in n for n in notes)


def test_pause_resume_continues_from_what_was_recorded(
    site: Site, tmp_path: Path
) -> None:
    site.add("/live.m3u8", playlist(0, ["s0.ts", "s1.ts"]))
    cancel = threading.Event()

    class Pausable:
        def is_set(self) -> bool:
            return cancel.is_set()

    def pause_after_first_cycle() -> bool:
        cancel.set()
        return False

    first = recorder(site, tmp_path, pause_after_first_cycle)
    first.cancel = Pausable()
    first_url = site.base + "/live.m3u8"
    with pytest.raises(DownloadCanceled):
        first.run(first_url)
    hits_before = len(site.hits("/s0.ts"))
    site.add("/live.m3u8", playlist(1, ["s1.ts", "s2.ts"], end=True))
    [out] = recorder(site, tmp_path).run(first_url)
    assert len(site.hits("/s0.ts")) == hits_before  # no se vuelve a bajar
    assert probe(out).duration_s == pytest.approx(6.0, rel=0.2)


def test_engine_flags_live_and_records_it(site: Site, tmp_path: Path) -> None:
    site.add("/live.m3u8", playlist(0, ["s0.ts", "s1.ts"]))
    settings = Settings(
        download_dir="/tmp/x", allow_private_networks=True, live_stale_cycles=2
    )
    engine = GenericEngine(settings)
    assert engine.analyze(site.base + "/live.m3u8", RequestContext()).is_live
    [out] = engine.download(
        DownloadSpec(url=site.base + "/live.m3u8"), tmp_path, lambda p: None, Flag()
    )
    assert probe(out).duration_s == pytest.approx(4.0, rel=0.15)


def test_non_live_never_reaches_the_recorder(site: Site, tmp_path: Path) -> None:
    site.add("/vod.m3u8", playlist(0, ["s0.ts"], end=True))
    engine = GenericEngine(Settings(download_dir="/tmp/x", allow_private_networks=True))
    [out] = engine.download(
        DownloadSpec(url=site.base + "/vod.m3u8"), tmp_path, lambda p: None, Flag()
    )
    assert probe(out).duration_s == pytest.approx(2.0, rel=0.3)
    with pytest.raises(EngineError):
        engine.analyze(site.base + "/s0.ts", RequestContext())
