"""Descarga directa con varias conexiones (rangos) y su reserva."""

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_generic_http import fetcher
from webserver import Reply, Site

from core.contracts import Progress
from core.engine.download import DownloadCanceled
from core.generic.direct import SLICE_BYTES, download_direct

SIZE = 3 * SLICE_BYTES + 12345  # 4 trozos, el último más corto
DATA = os.urandom(SIZE)


class Flag:
    def __init__(self, stop: bool = False) -> None:
        self.stop = stop

    def is_set(self) -> bool:
        return self.stop


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site().start()
    yield server
    server.stop()


def run(site: Site, folder: Path, **kwargs: object) -> Path:
    seen: list[Progress] = []
    options: dict[str, object] = {"connections": 4, "ranges": True}
    return download_direct(
        fetcher(site),
        site.base + "/v.mp4",
        folder,
        kwargs.pop("cancel", Flag()),  # type: ignore[arg-type]
        seen.append,
        ".mp4",
        '"e"',
        SIZE,
        **(options | kwargs),  # type: ignore[arg-type]
    )


def test_parallel_download_is_identical_and_uses_ranges(
    site: Site, tmp_path: Path
) -> None:
    site.add("/v.mp4", DATA)
    out = run(site, tmp_path)
    assert out.read_bytes() == DATA
    spans = {r.headers.get("Range") for r in site.hits("/v.mp4")}
    assert len(spans) == 4 and None not in spans
    assert not (tmp_path / "multi.json").exists()


def test_server_that_ignores_range_falls_back_to_one_stream(
    site: Site, tmp_path: Path
) -> None:
    site.add("/v.mp4", lambda req: Reply(200, DATA))  # callable: ignora Range
    out = run(site, tmp_path)
    assert out.read_bytes() == DATA


def test_without_range_support_declared_it_stays_single(
    site: Site, tmp_path: Path
) -> None:
    site.add("/v.mp4", DATA)
    out = run(site, tmp_path, ranges=False)
    assert out.read_bytes() == DATA
    assert len(site.hits("/v.mp4")) == 1


def test_resume_skips_finished_slices(site: Site, tmp_path: Path) -> None:
    site.add("/v.mp4", DATA)
    part = bytearray(SIZE)
    part[:SLICE_BYTES] = DATA[:SLICE_BYTES]
    (tmp_path / "media.multi").write_bytes(bytes(part))
    (tmp_path / "multi.json").write_text(
        json.dumps({"etag": '"e"', "size": SIZE, "done": [0]})
    )
    out = run(site, tmp_path)
    assert out.read_bytes() == DATA
    spans = {r.headers.get("Range") for r in site.hits("/v.mp4")}
    assert f"bytes=0-{SLICE_BYTES - 1}" not in spans and len(spans) == 3


def test_cancel_stops_and_keeps_progress_file(site: Site, tmp_path: Path) -> None:
    site.add("/v.mp4", DATA)
    with pytest.raises(DownloadCanceled):
        run(site, tmp_path, cancel=Flag(True))
    assert (tmp_path / "multi.json").exists()


def test_engine_uses_parallel_when_server_declares_ranges(
    site: Site, tmp_path: Path
) -> None:
    from core.api_schema import Settings
    from core.contracts import DownloadSpec
    from core.generic.engine import GenericEngine

    data = b"\x00\x00\x00\x18ftypmp42" + DATA
    site.add("/v.mp4", data)
    site.extra["/v.mp4"] = {"Content-Type": "video/mp4", "Accept-Ranges": "bytes"}
    settings = Settings(download_dir="/tmp/x", allow_private_networks=True)
    [out] = GenericEngine(settings, None).download(
        DownloadSpec(url=site.base + "/v.mp4"), tmp_path, lambda p: None, Flag()
    )
    assert out.read_bytes() == data
    assert len([r for r in site.hits("/v.mp4") if r.headers.get("Range")]) >= 4
