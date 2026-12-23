"""Planificador: concurrencia, un trabajo por dominio, pausa y reintentos."""

import random
import shutil
import threading
import time
from collections.abc import Callable

from core.auth.redact import redact
from core.contracts import (
    DownloadSpec,
    DuplicatePolicy,
    EngineError,
    ErrorCode,
    JobState,
)
from core.engine.download import DownloadCanceled
from core.postprocess.ffmpeg import RemuxCanceled
from core.queue.urls import domain_of, normalize_url
from core.queue.worker import Duplicate, ProgressSink, Stop, Worker

MAX_ATTEMPTS = 3
_RETRYABLE = {ErrorCode.NETWORK, ErrorCode.TIMEOUT, ErrorCode.TOKEN_EXPIRED}


def backoff_s(attempt: int, base: float = 2.0, cap: float = 60.0) -> float:
    """Espera exponencial con jitter, entre la mitad y el total del tramo."""
    top = min(cap, base * 2 ** (attempt - 1))
    return random.uniform(top / 2, top)


class QueueManager:
    """Un hilo por trabajo activo. `tick` arranca lo que quepa."""

    def __init__(
        self,
        worker: Worker,
        on_progress: ProgressSink = lambda job_id, progress: None,
        on_change: Callable[[str], None] = lambda job_id: None,
        delay: Callable[[int], float] = backoff_s,
    ) -> None:
        self.worker, self.db = worker, worker.db
        self.on_progress, self.on_change, self.delay = on_progress, on_change, delay
        self._lock = threading.RLock()
        self._running: dict[str, tuple[str, Stop, threading.Thread]] = {}
        self._not_before: dict[str, float] = {}
        self._closed = False
        self.db.recover()

    def add(self, spec: DownloadSpec) -> str | None:
        """Encola y devuelve el id; `None` si se saltó por duplicado."""
        key = normalize_url(spec.url)
        with self._lock:
            skip = spec.duplicate_policy is DuplicatePolicy.SKIP
            if skip and self.db.find_duplicate(key):
                return None
            job = self.db.add(spec, key, domain_of(spec.url))
            self.worker.secrets.save(job.id, spec)
        self.on_change(job.id)
        return job.id

    def tick(self) -> None:
        """Arranca trabajos respetando el límite global y el de cada dominio."""
        with self._lock:
            if self._closed:
                return
            busy = {domain for domain, _, _ in self._running.values()}
            for job in self.db.pending():
                if len(self._running) >= self.worker.settings.max_concurrent:
                    break
                waiting = self._not_before.get(job.id, 0) > time.monotonic()
                if waiting or job.id in self._running or job.domain in busy:
                    continue
                stop = Stop()
                thread = threading.Thread(target=self._run, args=(job.id, stop))
                self._running[job.id] = (job.domain, stop, thread)
                busy.add(job.domain)
                thread.start()

    def _run(self, job_id: str, stop: Stop) -> None:
        try:
            self.worker.run(self.db.get(job_id), stop, self.on_progress, self._expand)
        except (DownloadCanceled, RemuxCanceled):
            self._stopped(job_id, stop.reason)
        except Duplicate:
            self.worker.note(job_id, "omitida por duplicada")
            self.db.set_state(job_id, JobState.CANCELED, error_detail="duplicate")
        except EngineError as error:
            self._failed(job_id, stop, error.code, error.detail)
        except OSError as error:
            full = error.errno == 28 or getattr(error, "winerror", None) == 112
            code = ErrorCode.DISK_FULL if full else ErrorCode.UNKNOWN
            self._failed(job_id, stop, code, str(error))
        except Exception as error:  # un trabajo roto no debe tumbar la cola
            detail = f"{type(error).__name__}: {error}"
            self._failed(job_id, stop, ErrorCode.UNKNOWN, detail)
        finally:
            with self._lock:
                self._running.pop(job_id, None)
            self.on_change(job_id)

    def _expand(self, spec: DownloadSpec, urls: list[str]) -> None:
        for url in urls:
            child = spec.model_copy(update={"url": url, "playlist_items": None})
            try:
                self.add(child)
            except EngineError:
                continue  # una entrada con URL inválida no anula las demás

    def _stopped(self, job_id: str, reason: str) -> None:
        self.worker.note(job_id, f"detenida: {reason}")
        if reason == "cancel":
            self.db.set_state(job_id, JobState.CANCELED)
        elif reason == "disk":
            self.db.set_state(job_id, JobState.FAILED, ErrorCode.DISK_FULL)
        else:  # pausa o cierre: vuelve a la cola y continuará desde el parcial
            with self._lock:
                self.db.set_state(job_id, JobState.QUEUED)
                if reason == "pause":
                    self.db.update(job_id, paused=True)

    def _failed(self, job_id: str, stop: Stop, code: ErrorCode, detail: str) -> None:
        if stop.is_set():  # la propia parada hizo morir a yt-dlp o a ffmpeg
            self._stopped(job_id, stop.reason)
            return
        attempts = self.db.get(job_id).attempts + 1
        self.db.update(job_id, attempts=attempts)
        self.worker.note(job_id, f"fallo {attempts}: {code} {detail}")
        if code in _RETRYABLE and attempts < MAX_ATTEMPTS:
            self._not_before[job_id] = time.monotonic() + self.delay(attempts)
            self.db.set_state(job_id, JobState.QUEUED)
        else:
            self.db.set_state(job_id, JobState.FAILED, code, redact(detail))

    def pause(self, job_id: str) -> None:
        """Detiene sin perder lo descargado."""
        with self._lock:
            if job_id in self._running:
                self._running[job_id][1].request("pause")
            elif self.db.get(job_id).state is JobState.QUEUED:
                self.db.update(job_id, paused=True)

    def finish(self, job_id: str) -> bool:
        """Termina una grabación en directo y conserva lo grabado."""
        with self._lock:
            if job_id not in self._running:
                return False
            self._running[job_id][1].request_finish()
            return True

    def resume(self, job_id: str) -> None:
        """Quita la pausa."""
        self.db.update(job_id, paused=False)

    def cancel(self, job_id: str, delete_part: bool = False) -> None:
        """Cancela; los parciales se conservan salvo que se pida borrarlos."""
        with self._lock:
            running = self._running.get(job_id)
            if running:
                running[1].request("cancel")
        if running:
            running[2].join(timeout=30)
        job = self.db.get(job_id)
        if job.state is JobState.QUEUED:
            self.db.set_state(job_id, JobState.CANCELED)
        if delete_part and self.db.get(job_id).state in (
            JobState.CANCELED,
            JobState.FAILED,
        ):
            shutil.rmtree(self.worker.work_dir(job), ignore_errors=True)
        self.on_change(job_id)

    def retry(self, job_id: str) -> None:
        """Reencola una fallida o cancelada."""
        with self._lock:
            self._not_before.pop(job_id, None)
            self.db.set_state(job_id, JobState.QUEUED)
            self.db.update(job_id, attempts=0, paused=False)

    def is_running(self, job_id: str) -> bool:
        """Hay un hilo trabajando en ella."""
        with self._lock:
            return job_id in self._running

    def idle(self) -> bool:
        """Nada corriendo ni esperando turno."""
        with self._lock:
            return not self._running and not self.db.pending()

    def run_until_idle(self, poll: float = 0.1) -> None:
        """Procesa hasta vaciar la cola (lo usará la línea de comandos)."""
        while not self.idle():
            self.tick()
            time.sleep(poll)

    def shutdown(self) -> None:
        """Detiene todo; lo activo vuelve a la cola."""
        with self._lock:
            self._closed = True
            running = list(self._running.values())
        for _, stop, _ in running:
            stop.request("shutdown")
        for _, _, thread in running:
            thread.join(timeout=30)
