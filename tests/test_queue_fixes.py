"""Casos hallados al usar la cola desde la línea de comandos."""

import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest
from test_queue import FakeEngine, Rig, clip  # noqa: F401  (clip es un fixture)

from core.contracts import (
    EngineError,
    ErrorCode,
    JobState,
    MediaInfo,
    RequestContext,
    Variant,
)

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)


class GenericEngine(FakeEngine):
    """Como el extractor genérico: el ID es solo el nombre del archivo."""

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        return MediaInfo(
            url=url,
            engine="yt-dlp",
            extractor="Generic",
            media_id="master",
            title="master",
            duration_s=2.0,
            variants=[Variant(id="1", has_video=True, has_audio=False)],
        )


def test_generic_ids_are_not_identity(tmp_path: Path, clip: Path) -> None:  # noqa: F811
    rig = Rig(tmp_path, clip)
    rig.queue.worker.engine = GenericEngine(clip)
    one = rig.add("https://a.test/master.mp4")
    two = rig.add("https://b.test/master.mp4")
    rig.queue.run_until_idle()
    first, second = rig.db.get(one), rig.db.get(two)
    assert first.state is second.state is JobState.COMPLETED
    assert first.path != second.path and first.media_id != second.media_id
    rig.db.close()


@dataclass
class DyingEngine:
    """El análisis muere porque la señal de parada también alcanzó a yt-dlp."""

    rig: Rig
    name: str = "dying"

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        for _, stop, _ in list(self.rig.queue._running.values()):
            stop.request("shutdown")
        raise EngineError(ErrorCode.UNKNOWN, "Interrupted by user")


def test_failure_after_stop_returns_to_queue(tmp_path: Path, clip: Path) -> None:  # noqa: F811
    rig = Rig(tmp_path, clip)
    rig.queue.worker.engine = DyingEngine(rig)  # type: ignore[assignment]
    job = rig.add("https://a.test/uno")
    rig.queue.tick()
    for _, _, thread in list(rig.queue._running.values()):
        thread.join(timeout=10)
    record = rig.db.get(job)
    assert record.state is JobState.QUEUED and record.error_code is None
    assert record.attempts == 0
    rig.db.close()
