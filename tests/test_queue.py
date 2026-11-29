"""Pruebas de la cola con un motor simulado y ffmpeg real."""

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from pydantic import SecretStr

from core.api_schema import Settings
from core.auth.secrets import SecretStore
from core.contracts import (
    CancelToken,
    DownloadSpec,
    EngineError,
    ErrorCode,
    JobState,
    MediaInfo,
    PlaylistEntry,
    Progress,
    ProgressCallback,
    RequestContext,
    Variant,
)
from core.engine.download import DownloadCanceled
from core.queue.manager import QueueManager, backoff_s
from core.queue.urls import check_public, domain_of, normalize_url, parse_input
from core.queue.worker import Worker, playlist_selection
from core.storage.database import Database

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("clip") / "c.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
         "testsrc=size=64x48:duration=2", "-c:v", "mpeg4", str(path)],
        check=True,
    )  # fmt: skip
    return path


class FakeEngine:
    """El comportamiento depende de palabras en la URL."""

    name = "fake"

    def __init__(self, clip: Path) -> None:
        self.clip = clip
        self.release = threading.Event()
        self.active: list[str] = []
        self.peak: dict[str, int] = {}
        self.calls: dict[str, int] = {}
        self.cookies: list[str] = []

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        if "drm" in url:
            return MediaInfo(url=url, engine="fake", title="x", drm=True)
        if "lista" in url:
            entries = [
                PlaylistEntry(index=n, url=f"https://v{n}.test/{n}") for n in (1, 2, 3)
            ]
            return MediaInfo(url=url, engine="fake", title="L", entries=entries)
        media_id = "igual" if "espejo" in url else url.rsplit("/", 1)[1]
        return MediaInfo(
            url=url,
            engine="fake",
            extractor="Fake",
            media_id=media_id,
            title="Mi video",
            uploader="Autor",
            duration_s=60.0 if "corto" in url else 2.0,
            variants=[Variant(id="1", has_video=True, has_audio=False)],
        )

    def download(
        self,
        spec: DownloadSpec,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
    ) -> list[Path]:
        url = spec.url
        self.calls[url] = self.calls.get(url, 0) + 1
        if spec.context.cookie:
            self.cookies.append(spec.context.cookie.get_secret_value())
        domain = domain_of(url)
        self.active.append(domain)
        self.peak[domain] = max(self.peak.get(domain, 0), self.active.count(domain))
        try:
            on_progress(Progress(downloaded_bytes=1))
            if "red" in url and self.calls[url] < 2 or "caido" in url:
                raise EngineError(ErrorCode.NETWORK, "corte ?token=SECRETO")
            if "lento" in url:
                (work_dir / "media.mp4.part").write_text("parcial")
                while not self.release.is_set():
                    if cancel.is_set():
                        raise DownloadCanceled
                    time.sleep(0.01)
            target = work_dir / "media.mp4"
            shutil.copy(self.clip, target)
            return [target]
        finally:
            self.active.remove(domain)


class Rig:
    def __init__(self, tmp: Path, clip: Path, free: int = 10**12) -> None:
        self.out = tmp / "salida"
        self.db = Database(tmp / "data.db")
        self.engine = FakeEngine(clip)
        settings = Settings(download_dir=str(self.out), max_concurrent=2)
        worker = Worker(
            self.db,
            self.engine,
            settings,
            SecretStore(tmp / "secrets"),
            resolve=lambda host: ["93.184.216.34"],
            free_bytes=lambda path: free,
        )
        self.queue = QueueManager(worker, delay=lambda attempt: 0.0)

    def add(self, url: str, **fields: object) -> str:
        job = self.queue.add(DownloadSpec.model_validate({"url": url, **fields}))
        assert job
        return job

    def wait(self, job: str, state: JobState) -> None:
        end = time.monotonic() + 15
        while self.db.get(job).state is not state:
            assert time.monotonic() < end, self.db.get(job)
            self.queue.tick()
            time.sleep(0.01)

    def wait_idle(self) -> None:
        """El hilo cambia el estado antes de salir de `_running`; en Windows se nota."""
        end = time.monotonic() + 5
        while not self.queue.idle():
            assert time.monotonic() < end, "la cola no quedó en reposo"
            time.sleep(0.01)


@pytest.fixture
def rig(tmp_path: Path, clip: Path):  # type: ignore[no-untyped-def]
    built = Rig(tmp_path, clip)
    yield built
    built.engine.release.set()
    built.queue.shutdown()
    built.db.close()


def test_complete_flow(rig: Rig) -> None:
    context = RequestContext(cookie=SecretStr("sid=SECRETO"))
    job = rig.add("https://a.test/uno", context=context)
    rig.queue.run_until_idle()
    done = rig.db.get(job)
    assert done.state is JobState.COMPLETED, done.error_detail
    assert done.path == str(rig.out / "Autor" / "Mi video [uno].mp4")
    info = Path(done.path).with_name("Mi video [uno].info.json")
    assert json.loads(info.read_text("utf-8"))["resolution"] == "48p"
    assert "SECRETO" not in info.read_text("utf-8")
    assert rig.engine.cookies == ["sid=SECRETO"]
    assert not list((rig.out / ".parciales").iterdir())
    assert rig.queue.add(DownloadSpec(url="https://a.test/uno#t=3")) is None


def test_one_job_per_domain(rig: Rig) -> None:
    first = rig.add("https://www.a.test/lento1")
    second = rig.add("https://cdn.a.test/lento2")
    other = rig.add("https://b.test/lento3")
    rig.wait(first, JobState.DOWNLOADING)
    rig.wait(other, JobState.DOWNLOADING)
    assert rig.db.get(second).state is JobState.QUEUED
    rig.engine.release.set()
    rig.queue.run_until_idle()
    assert rig.db.get(second).state is JobState.COMPLETED
    assert rig.engine.peak["a.test"] == 1


def test_pause_resume_cancel_keep_part(rig: Rig) -> None:
    job = rig.add("https://a.test/lento")
    rig.wait(job, JobState.DOWNLOADING)
    rig.queue.pause(job)
    rig.wait(job, JobState.QUEUED)
    part = rig.out / ".parciales" / job / "media.mp4.part"
    assert rig.db.get(job).paused and part.exists()
    rig.wait_idle()
    rig.queue.resume(job)
    rig.wait(job, JobState.DOWNLOADING)
    rig.queue.cancel(job)
    assert rig.db.get(job).state is JobState.CANCELED and part.exists()
    rig.queue.cancel(job, delete_part=True)
    assert not part.parent.exists()


def test_shutdown_returns_to_queue(rig: Rig) -> None:
    job = rig.add("https://a.test/lento")
    rig.wait(job, JobState.DOWNLOADING)
    rig.queue.shutdown()
    record = rig.db.get(job)
    assert record.state is JobState.QUEUED and not record.paused


def test_retries_and_redaction(rig: Rig) -> None:
    flaky, dead = rig.add("https://a.test/red"), rig.add("https://b.test/caido")
    rig.queue.run_until_idle()
    assert rig.db.get(flaky).state is JobState.COMPLETED
    failed = rig.db.get(dead)
    assert failed.state is JobState.FAILED and failed.attempts == 3
    assert failed.error_code is ErrorCode.NETWORK
    assert "SECRETO" not in str(failed.error_detail)


def test_drm_integrity_and_duplicate_id(rig: Rig) -> None:
    drm, short = rig.add("https://a.test/drm"), rig.add("https://b.test/corto")
    one, two = rig.add("https://c.test/espejo"), rig.add("https://c.test/espejo2")
    rig.queue.run_until_idle()
    assert rig.db.get(drm).error_code is ErrorCode.DRM
    assert rig.db.get(short).error_code is ErrorCode.INTEGRITY_FAILED
    assert (rig.out / ".parciales" / short / "rechazado" / "media.mp4").exists()
    states = {rig.db.get(one).state, rig.db.get(two).state}
    assert states == {JobState.COMPLETED, JobState.CANCELED}


def test_playlist_expands_selection(rig: Rig) -> None:
    rig.add("https://a.test/lista", playlist_items="1,3")
    rig.queue.run_until_idle()
    items, total = rig.db.search()
    assert total == 2 and {i.url for i in items} == {
        "https://v1.test/1",
        "https://v3.test/3",
    }
    assert all(i.state is JobState.COMPLETED for i in items)


def test_disk_full(tmp_path: Path, clip: Path) -> None:
    rig = Rig(tmp_path, clip, free=1000)
    job = rig.add("https://a.test/uno")
    rig.queue.run_until_idle()
    assert rig.db.get(job).error_code is ErrorCode.DISK_FULL
    assert not rig.engine.calls
    rig.db.close()


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1",
                "::ffff:127.0.0.1", "0.0.0.0", "224.0.0.1"],
)  # fmt: skip
def test_private_addresses_blocked(address: str) -> None:
    with pytest.raises(EngineError) as error:
        check_public("https://e.test/", resolve=lambda host: ["93.184.216.34", address])
    assert error.value.code is ErrorCode.BLOCKED_ADDRESS
    check_public("https://e.test/", allow_private=True)


def test_url_helpers() -> None:
    assert normalize_url("HTTPS://E.test:443/v?b=2&utm_source=x&a=1#f") == (
        "https://e.test/v?a=1&b=2"
    )
    assert domain_of("https://www.sitio.com.co/x") == "sitio.com.co"
    assert parse_input(" a \n\nb\na\n") == ["a", "b"]
    assert playlist_selection("2:3,9", 5) == {2, 3}
    assert 1 <= backoff_s(1) <= 2 and backoff_s(20) <= 60
    for bad in ("ftp://e.test/", "https://", "https://e.test:99999/"):
        with pytest.raises(EngineError):
            normalize_url(bad)
