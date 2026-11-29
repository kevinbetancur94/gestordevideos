"""Cómo avanza una descarga simulada."""

import threading
from dataclasses import dataclass
from datetime import UTC, datetime

from api.events import EventHub
from core.api_schema import ApiError, Download, DownloadEvent, ProgressEvent
from core.contracts import ErrorCode, JobState, Progress
from tools.fake_scenarios import SCRIPTS, TOTAL_BYTES

ACTIVE = (JobState.RESOLVING, JobState.DOWNLOADING, JobState.PROCESSING)
PHASE_S = 0.5  # análisis y post-proceso simulados


@dataclass
class Job:
    """Una descarga simulada."""

    download: Download
    scenario: str
    clock: float = 0.0
    done: float = 0.0  # fracción descargada
    will_fail: bool = True  # al reintentar ya funciona
    paused_once: bool = False


class Simulation:
    """Estado y reloj de las descargas."""

    events: EventHub
    jobs: dict[str, Job]
    _lock: threading.RLock

    # --- simulación

    def _set(self, job: Job, **changes: object) -> None:
        job.download = job.download.model_copy(update=changes)
        self.events.publish(DownloadEvent(download=job.download))

    def step(self, seconds: float) -> None:
        """Hace avanzar todas las descargas."""
        with self._lock:
            for job in list(self.jobs.values()):
                state = job.download.state
                if job.download.paused:
                    continue
                if state is JobState.QUEUED:
                    job.clock = 0
                    self._set(job, state=JobState.RESOLVING)
                elif state in ACTIVE:
                    self._advance(job, seconds)

    def _advance(self, job: Job, seconds: float) -> None:
        script = SCRIPTS[job.scenario]
        fail = script.fail if job.will_fail else None
        job.clock += seconds
        state = job.download.state
        if state is JobState.RESOLVING:
            if job.clock < PHASE_S:
                return
            if fail and script.fail_at == 0:
                self._fail(job, fail)
            else:
                job.clock = 0
                self._set(job, state=JobState.DOWNLOADING)
        elif state is JobState.PROCESSING:
            if job.clock < PHASE_S:
                return
            if fail:
                self._fail(job, fail)
            else:
                self._complete(job)
        else:
            self._download(job, seconds, fail)

    def _download(self, job: Job, seconds: float, fail: ErrorCode | None) -> None:
        script = SCRIPTS[job.scenario]
        speed = TOTAL_BYTES / script.seconds
        elapsed = job.clock
        if script.live:
            progress = Progress(
                downloaded_bytes=int(speed / 10 * elapsed),
                speed_bps=speed / 10,
                elapsed_s=elapsed,
            )
        else:
            job.done = min(job.done + seconds / script.seconds, 1.0)
            progress = Progress(
                downloaded_bytes=int(TOTAL_BYTES * job.done),
                total_bytes=TOTAL_BYTES,
                speed_bps=speed * (1 + 0.15 * ((int(elapsed * 4) % 5) - 2) / 2),
                eta_s=(1 - job.done) * script.seconds,
                elapsed_s=elapsed,
            )
        job.download = job.download.model_copy(update={"progress": progress})
        self.events.publish(ProgressEvent(id=job.download.id, progress=progress))
        if fail and 0 < script.fail_at < 1 and job.done >= script.fail_at:
            self._fail(job, fail)
        elif script.pause_at and not job.paused_once and job.done >= script.pause_at:
            job.paused_once = True
            self._set(job, state=JobState.QUEUED, paused=True, progress=None)
        elif job.done >= 1:
            job.clock = 0
            self._set(job, state=JobState.PROCESSING)

    def _fail(self, job: Job, code: ErrorCode) -> None:
        self._set(
            job,
            state=JobState.FAILED,
            progress=None,
            error=ApiError(code=code, detail=f"simulado: {code}"),
            finished_at=datetime.now(UTC),
        )

    def _complete(self, job: Job) -> None:
        self._set(
            job,
            state=JobState.COMPLETED,
            progress=None,
            path=f"/descargas/{job.download.title}.mp4",
            size_bytes=TOTAL_BYTES,
            quality="1080p",
            duration_s=754.0,
            finished_at=datetime.now(UTC),
        )
