"""Una descarga de principio a fin: analizar, bajar, verificar y colocar."""

import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path

from core.api_schema import Settings
from core.auth.cookies import CookieJar
from core.auth.redact import redact
from core.auth.secrets import SecretStore
from core.contracts import (
    DownloadEngine,
    DownloadSpec,
    DuplicatePolicy,
    EngineError,
    ErrorCode,
    JobState,
    MediaInfo,
    Preset,
    Progress,
)
from core.engine.download import DownloadCanceled
from core.metadata.files import place_files, public_url, write_info
from core.metadata.naming import NamingError, build_stem, resolve_duplicate
from core.postprocess.ffmpeg import remux
from core.postprocess.verify import ProbeResult, verify
from core.queue.urls import Resolver, check_public, system_resolver, unique_id
from core.storage.database import Database, JobRecord
from core.storage.joblog import JobLog

MARGIN_BYTES = 500 * 1024 * 1024
_COVERS = (".jpg", ".png")
_SIDECARS = (".vtt", ".srt", ".ass", ".lrc", ".jpg", ".png", ".webp", ".json")

ProgressSink = Callable[[str, Progress], None]
Expand = Callable[[DownloadSpec, list[str]], None]


class Stop:
    """Señal de parada con motivo: pause, cancel, shutdown o disk."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._finish = threading.Event()
        self.reason = ""

    def request_finish(self) -> None:
        """Terminar un directo conservando lo grabado (no es cancelar)."""
        self._finish.set()

    def wants_finish(self) -> bool:
        return self._finish.is_set()

    def request(self, reason: str) -> None:
        """El primer motivo es el que vale."""
        if not self._event.is_set():
            self.reason = reason
            self._event.set()

    def is_set(self) -> bool:
        """Interfaz `CancelToken`."""
        return self._event.is_set()


class Duplicate(Exception):
    """Ya estaba en el historial o en disco."""


def playlist_selection(items: str | None, total: int) -> set[int]:
    """Índices pedidos con la forma `1,3,5-8` o `5:8`; sin rango, todos."""
    if not items:
        return set(range(1, total + 1))
    chosen: set[int] = set()
    for part in items.split(","):
        first, _, last = part.replace(":", "-").partition("-")
        start = int(first)
        end = int(last) if last else start
        chosen.update(range(max(start, 1), min(end, total) + 1))
    return chosen


def estimate_bytes(info: MediaInfo, spec: DownloadSpec) -> int:
    """Tamaño aproximado de lo que se va a bajar; 0 si no se sabe."""
    cap = {Preset.P1080: 1080, Preset.P720: 720}.get(spec.preset)
    audio = max(
        (v.size_bytes or 0 for v in info.variants if not v.has_video), default=0
    )
    if spec.preset is Preset.AUDIO:
        return audio
    videos = [v for v in info.variants if v.has_video]
    if spec.variant_id:
        videos = [v for v in videos if v.id == spec.variant_id]
    elif cap:
        videos = [v for v in videos if (v.height or 0) <= cap] or videos
    return max((v.size_bytes or 0 for v in videos), default=0) + audio


class Worker:
    """Ejecuta un trabajo. Los fallos salen como excepción hacia el gestor."""

    def __init__(
        self,
        db: Database,
        engine: DownloadEngine,
        settings: Settings,
        secrets: SecretStore,
        jar: CookieJar | None = None,
        resolve: Resolver = system_resolver,
        free_bytes: Callable[[Path], int] = lambda p: shutil.disk_usage(p).free,
        log: JobLog | None = None,
    ) -> None:
        self.log = log
        self.db, self.engine, self.settings = db, engine, settings
        self.secrets, self.jar = secrets, jar
        self.resolve, self.free_bytes = resolve, free_bytes

    def note(self, job_id: str, message: str) -> None:
        """Anota en el registro, si hay."""
        if self.log:
            self.log.write(job_id, message)

    def _with_defaults(self, spec: DownloadSpec) -> DownloadSpec:
        """Proxy y límite generales, si el pedido no trae los suyos."""
        own = spec.context
        update = {
            "proxy": own.proxy if own.proxy is not None else self.settings.proxy,
            "rate_limit_bps": own.rate_limit_bps or self.settings.rate_limit_bps,
        }
        return spec.model_copy(update={"context": own.model_copy(update=update)})

    def work_dir(self, job: JobRecord) -> Path:
        """Carpeta de parciales, en el mismo disco que el destino."""
        if job.work_dir:
            return Path(job.work_dir)
        spec = DownloadSpec.model_validate_json(job.spec_json)
        base = Path(spec.directory or self.settings.download_dir)
        return base / ".parciales" / job.id

    def run(
        self, job: JobRecord, stop: Stop, sink: ProgressSink, expand: Expand
    ) -> None:
        """De `queued` a `completed`. Una playlist se convierte en varios."""
        stored = DownloadSpec.model_validate_json(job.spec_json)
        original = self.secrets.restore(job.id, stored)
        spec = self._with_defaults(original)
        self.note(job.id, f"analizando {spec.url}")
        self.db.set_state(job.id, JobState.RESOLVING)
        check_public(spec.url, self.settings.allow_private_networks, self.resolve)
        info = self.engine.analyze(spec.url, spec.context)
        self._check_stop(stop)
        if info.entries:
            chosen = playlist_selection(spec.playlist_items, len(info.entries))
            expand(original, [e.url for e in info.entries if e.index in chosen])
            self.secrets.delete(job.id)
            self.db.delete(job.id)
            return
        info = unique_id(info, spec.url)
        self._describe(job, spec, info)
        folder = self.work_dir(job)
        folder.mkdir(parents=True, exist_ok=True)
        self.db.update(job.id, work_dir=str(folder))
        self._check_space(folder, estimate_bytes(info, spec) * 2)
        self.db.set_state(job.id, JobState.DOWNLOADING)
        self.note(job.id, f"descargando con {info.engine}, preset {spec.preset}")
        files = self.engine.download(
            spec, folder, self._watch(job.id, folder, stop, sink), stop
        )
        self._check_stop(stop)
        self.db.set_state(job.id, JobState.PROCESSING)
        self.note(job.id, "verificando y procesando")
        self._finish(job, spec, info, files, folder, stop)

    def _describe(self, job: JobRecord, spec: DownloadSpec, info: MediaInfo) -> None:
        self.db.update(
            job.id,
            engine=info.engine,
            extractor=info.extractor,
            media_id=info.media_id,
            title=info.title,
            uploader=info.uploader,
            site=job.domain,
            duration_s=info.duration_s,
            is_live=info.is_live,
            thumbnail_url=info.thumbnails[-1] if info.thumbnails else None,
        )
        if info.drm:
            raise EngineError(ErrorCode.DRM)
        if info.is_live and info.engine != "generic":
            raise EngineError(ErrorCode.UNSUPPORTED_URL, "directos: solo HLS")
        skip = spec.duplicate_policy is DuplicatePolicy.SKIP and info.media_id
        if skip and self.db.find_duplicate("", info.extractor, info.media_id, job.id):
            raise Duplicate

    def _check_stop(self, stop: Stop) -> None:
        if stop.is_set():
            raise DownloadCanceled

    def _check_space(self, folder: Path, needed: int) -> None:
        if self.free_bytes(folder) < needed + MARGIN_BYTES:
            raise EngineError(ErrorCode.DISK_FULL)

    def _watch(
        self, job_id: str, folder: Path, stop: Stop, sink: ProgressSink
    ) -> Callable[[Progress], None]:
        checked = time.monotonic()

        def report(progress: Progress) -> None:
            nonlocal checked
            if time.monotonic() - checked >= 5:
                checked = time.monotonic()
                if self.free_bytes(folder) < MARGIN_BYTES:
                    stop.request("disk")
            sink(job_id, progress)

        return report

    def _finish(
        self,
        job: JobRecord,
        spec: DownloadSpec,
        info: MediaInfo,
        files: list[Path],
        folder: Path,
        stop: Stop,
    ) -> None:
        media = [f for f in files if f.suffix.lower() not in _SIDECARS]
        if not media:
            raise EngineError(ErrorCode.INTEGRITY_FAILED, "no hay archivo de medios")
        main = media[0]
        has_sound = any(v.audio_codec for v in info.variants)
        try:
            result = verify(
                main,
                info.duration_s,
                need_video=spec.preset is not Preset.AUDIO
                and any(v.has_video for v in info.variants),
                need_audio=spec.preset is Preset.AUDIO
                or (has_sound and spec.preset is not Preset.VIDEO),
                trim=(spec.trim_start_s, spec.trim_end_s),
            )
        except EngineError as error:
            self._check_stop(stop)  # ffprobe interrumpido no es un archivo roto
            if error.code is ErrorCode.INTEGRITY_FAILED:
                # Se conserva, pero apartado para que el reintento vuelva a bajar.
                (folder / "rechazado").mkdir(exist_ok=True)
                main.replace(folder / "rechazado" / main.name)
            raise
        cover = next((f for f in files if f.suffix.lower() in _COVERS), None)
        tagged = self._tag(main, info, stop, cover)
        others = [f for f in files if f not in (main, cover)]
        self._place(job, spec, info, result, tagged, others)
        shutil.rmtree(folder, ignore_errors=True)

    def _tag(self, main: Path, info: MediaInfo, stop: Stop, cover: Path | None) -> Path:
        """Añade metadatos; si el contenedor no deja, se queda el original."""
        tags = {"title": info.title, "comment": public_url(info.url)}
        if info.uploader:
            tags["artist"] = info.uploader
        output = main.parent / "salida" / main.name
        for image in dict.fromkeys([cover, None]):  # sin carátula si con ella falla
            try:
                return remux([main], output, tags, image, cancel=stop)
            except EngineError as error:
                self._check_stop(stop)
                if error.code is ErrorCode.DISK_FULL:
                    raise
        return main

    def _place(
        self,
        job: JobRecord,
        spec: DownloadSpec,
        info: MediaInfo,
        result: ProbeResult,
        main: Path,
        others: list[Path],
    ) -> None:
        values = {
            "titulo": spec.filename or info.title,
            "autor_o_estudio": info.uploader,
            "id": info.media_id or job.id[:8],
            "sitio": job.domain,
        }
        base = Path(spec.directory or self.settings.download_dir)
        try:
            stem = build_stem(base, self.settings.filename_template, values)
            target = resolve_duplicate(stem, main.suffix, spec.duplicate_policy)
        except NamingError as error:
            raise EngineError(ErrorCode.UNKNOWN, redact(str(error))) from None
        if target is None:
            raise Duplicate
        sidecars = [f for f in others if f.name.startswith("media.")]
        placed = place_files([main, *sidecars], target)
        cookies = self.jar.for_url(spec.url) if self.jar else []
        height = f"{result.height}p" if result.height else None
        write_info(target, info, cookies, height)
        self.db.update(
            job.id,
            path=str(placed[0]),
            size_bytes=placed[0].stat().st_size,
            duration_s=result.duration_s,
            quality=height,
        )
        self.db.set_state(job.id, JobState.COMPLETED)
        self.note(job.id, f"completada: {placed[0]}")
        self.secrets.delete(job.id)
