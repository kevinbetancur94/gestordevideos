"""Registros, valores generales de red y carátula."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from test_queue import Rig, clip  # noqa: F401  (clip es un fixture)

from core.contracts import (
    CancelToken,
    DownloadSpec,
    JobState,
    ProgressCallback,
    RequestContext,
)
from core.engine.options import download_args
from core.storage.joblog import JobLog

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)


def test_log_is_redacted(tmp_path: Path) -> None:
    log, job = JobLog(tmp_path), "b" * 32
    log.write(job, "GET https://c.test/a?token=SECRETO\nCookie: sid=SECRETO")
    assert "SECRETO" not in log.read(job) and "c.test" in log.read(job)
    log.delete(job)
    assert log.read(job) == ""
    with pytest.raises(ValueError):
        log.path("../fuera")


def test_failures_and_success_are_logged(tmp_path: Path, clip: Path) -> None:  # noqa: F811
    rig = Rig(tmp_path, clip)
    rig.queue.worker.log = JobLog(tmp_path / "logs")
    good, bad = rig.add("https://a.test/uno"), rig.add("https://b.test/caido")
    rig.queue.run_until_idle()
    assert "completada" in rig.queue.worker.log.read(good)
    text = rig.queue.worker.log.read(bad)
    assert "fallo 3: network" in text and "SECRETO" not in text
    rig.db.close()


def test_global_network_defaults_and_cover(tmp_path: Path, clip: Path) -> None:  # noqa: F811
    rig = Rig(tmp_path, clip)
    seen: list[DownloadSpec] = []
    download = rig.engine.download

    def with_cover(
        spec: DownloadSpec,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
    ) -> list[Path]:
        seen.append(spec)
        files = download(spec, work_dir, on_progress, cancel)
        cover = work_dir / "media.jpg"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(files[0]), "-frames:v", "1",
             str(cover)],
            check=True,
        )  # fmt: skip
        return [*files, cover]

    rig.engine.download = with_cover  # type: ignore[method-assign]
    settings = rig.queue.worker.settings
    settings.proxy, settings.rate_limit_bps = "http://yo:SECRETO@p.test:1", 5000
    first = rig.add("https://a.test/uno")
    own = RequestContext(proxy="", rate_limit_bps=9)
    rig.add("https://b.test/dos", context=own)
    rig.queue.run_until_idle()
    used = {s.url: s.context for s in seen}
    assert used["https://a.test/uno"].proxy == settings.proxy
    assert used["https://a.test/uno"].rate_limit_bps == 5000
    assert used["https://b.test/dos"].proxy == ""
    assert used["https://b.test/dos"].rate_limit_bps == 9
    record = rig.db.get(first)
    assert record.state is JobState.COMPLETED and "SECRETO" not in record.spec_json

    video = Path(str(record.path))
    assert not video.with_suffix(".jpg").exists()
    streams = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(video)],
        capture_output=True, encoding="utf-8", check=True,
    )  # fmt: skip
    found = json.loads(streams.stdout)["streams"]
    assert any(s["disposition"]["attached_pic"] for s in found)
    rig.db.close()


def test_thumbnail_is_requested() -> None:
    args = download_args(DownloadSpec(url="u"))
    assert "--write-thumbnail" in args
    assert args[args.index("--convert-thumbnails") + 1] == "jpg"


def test_youtube_downloads_ask_for_chunks_and_others_do_not() -> None:
    from core.contracts import DownloadSpec
    from core.engine.options import download_args

    def chunked(url: str) -> bool:
        return "--http-chunk-size" in download_args(DownloadSpec(url=url))

    assert chunked("https://www.youtube.com/watch?v=abc")
    assert chunked("https://youtu.be/abc")
    assert chunked("https://music.youtube.com/watch?v=abc")
    assert not chunked("https://vimeo.com/1")
    assert not chunked("https://notyoutube.com/x")
