"""Backend real sobre el núcleo. Es el único dueño de la cola mientras corre."""

import logging
import shutil
import threading
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

from api import APP_VERSION
from api.backend import ApiProblem, sort_and_page
from api.events import EventHub
from api.real_config import ConfigEndpoints
from api.real_home import HomeEndpoints
from api.real_suggest import SuggestEndpoints
from api.real_sync import SyncEndpoints
from api.real_tastes import TastesEndpoints
from api.real_update import AppUpdateEndpoints
from api.records import to_download
from core.api_schema import (
    ClearResult,
    CreateResult,
    Download,
    DownloadEvent,
    DownloadList,
    Health,
    ProgressEvent,
    RemovedEvent,
    RetryChanges,
    Settings,
    Stats,
    TagMap,
    TagSet,
    ToolUpdate,
)
from core.auth.cookies import CookieJar
from core.auth.secrets import SecretStore
from core.contracts import (
    DownloadEngine,
    DownloadSpec,
    DuplicatePolicy,
    ErrorCode,
    JobState,
    MediaInfo,
    Progress,
    RequestContext,
)
from core.engine.chain import ChainEngine
from core.engine.download import YtDlpEngine
from core.engine.ytdlp import default_binary
from core.generic.engine import GenericEngine
from core.metadata.files import companion_files
from core.queue.manager import QueueManager
from core.queue.urls import Resolver, check_public, normalize_url, system_resolver
from core.queue.worker import Worker
from core.stats import compute as compute_stats
from core.storage import config
from core.storage.database import Database, JobRecord
from core.storage.joblog import JobLog
from core.storage.observed import ObservedDatabase
from core.storage.paths import Paths, try_lock
from core.suggest.cache import RelatedCache
from core.suggest.related import RelatedSearch
from core.sync import share
from core.tags import TagStore
from core.tools import locate, seed_ytdlp
from core.updater import ytdlp as updater
from core.versions import tool_version

ACTIVE = (JobState.RESOLVING, JobState.DOWNLOADING, JobState.PROCESSING)
VERSION_RETRIES = 12  # reintentos de las versiones que no respondieron al arrancar
VERSION_RETRY_S = 5.0
EngineFactory = Callable[[Settings, CookieJar], DownloadEngine]


def _prune_old_partials(
    partials_dir: Path, keep_ids: set[str], max_age_s: float = 7 * 86400
) -> None:
    """Borra subcarpetas huérfanas de `.parciales` con más de `max_age_s` segundos."""
    if not partials_dir.is_dir():
        return
    cutoff = time.time() - max_age_s
    try:
        entries = list(partials_dir.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.name in keep_ids or not entry.is_dir():
            continue
        try:
            if entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            pass


def default_engine(settings: Settings, jar: CookieJar) -> ChainEngine:
    """yt-dlp y, si no resuelve, el motor genérico; con lo configurado."""
    ytdlp = YtDlpEngine(
        jar=jar,
        fragments=settings.fragment_concurrency,
        retries=settings.segment_retries,
        cookies_browser=settings.cookies_browser,
    )
    return ChainEngine(ytdlp, GenericEngine(settings, jar))


class RealBackend(
    ConfigEndpoints,
    SuggestEndpoints,
    TastesEndpoints,
    HomeEndpoints,
    AppUpdateEndpoints,
    SyncEndpoints,
):
    """Cola, historial, ajustes y cookies del usuario."""

    def __init__(
        self,
        paths: Paths,
        make_engine: EngineFactory = default_engine,
        resolver: Resolver = system_resolver,
        tick_s: float = 0.2,
    ) -> None:
        self.paths, self.make_engine, self.resolver = paths, make_engine, resolver
        self.tick_s = tick_s
        self.events = EventHub()
        self._progress: dict[str, Progress] = {}
        self._stopping = threading.Event()
        self._release: Callable[[], None] | None = None
        self._related = RelatedCache(paths.base / "sugerencias.json")
        self._tags = TagStore(paths.base / "etiquetas.json")
        self.searcher = lambda settings: RelatedSearch(proxy=settings.proxy)

    # --- ciclo de vida

    def start(self) -> None:
        """Toma el cerrojo de la cola y empieza a procesarla."""
        settings = config.load(self.paths.settings)
        release = try_lock(self.paths.lock)
        if release is None:
            raise RuntimeError("la cola ya la usa otro proceso")
        self._release = release
        self.jar = CookieJar(self.paths.cookies)
        self._writer: share.ShareWriter | None = None
        self._readers: dict[tuple[Path, str], share.ShareReader] = {}
        self.hidden = share.Hidden(self.paths.base / "ocultos.json")
        self.db: Database = ObservedDatabase(
            self.paths.database, self._changed, self._removed
        )
        self.engine = self.make_engine(settings, self.jar)
        self.log_store = JobLog(self.paths.logs)
        self.worker = Worker(
            self.db,
            self.engine,
            settings,
            SecretStore(self.paths.secrets),
            jar=self.jar,
            resolve=self.resolver,
            log=self.log_store,
        )
        self.queue = QueueManager(self.worker, on_progress=self._advanced)
        seed_ytdlp()
        active_ids = {
            j.id
            for j in self.db.search(limit=2000)[0]
            if j.state in (*ACTIVE, JobState.QUEUED)
        }
        partials_dir = Path(settings.download_dir) / ".parciales"
        threading.Thread(
            target=_prune_old_partials,
            args=(partials_dir, active_ids),
            daemon=True,
        ).start()
        self._versions = self._probe_versions()
        threading.Thread(target=self._retry_versions, daemon=True).start()
        self.registry = self.make_registry()
        self._stopping.clear()
        self._thread = threading.Thread(target=self._schedule, daemon=True)
        self._thread.start()

    @staticmethod
    def _probe_versions() -> dict[str, str | None]:
        binary = default_binary()
        return {
            "ytdlp_version": tool_version(
                str(binary) if binary.is_file() else None, "--version"
            ),
            "ffmpeg_version": tool_version(locate("ffmpeg"), "-version"),
            "ffprobe_version": tool_version(locate("ffprobe"), "-version"),
            "js_runtime": tool_version(locate("deno"), "--version"),
        }

    def _retry_versions(self) -> None:
        """Repite lo que no respondió: en el primer arranque el antivirus o el
        desempaquetado pueden hacer fallar la primera consulta."""
        for _ in range(VERSION_RETRIES):
            if self._stopping.wait(VERSION_RETRY_S):
                return
            missing = [
                k
                for k in ("ytdlp_version", "ffmpeg_version", "ffprobe_version")
                if not self._versions.get(k)
            ]
            if not missing:
                return
            for key, value in self._probe_versions().items():
                if value and not self._versions.get(key):
                    self._versions[key] = value

    def _schedule(self) -> None:
        while not self._stopping.wait(self.tick_s):
            try:
                self.queue.tick()
            except Exception:  # la cola no debe morir en silencio
                logging.getLogger(__name__).exception("fallo al planificar")

    def close(self) -> None:
        """Lo activo vuelve a la cola, con sus parciales."""
        if self._release is None:
            return
        self._stopping.set()
        self._thread.join(timeout=10)
        self.registry.close()
        self.queue.shutdown()
        self.db.close()
        self._release()
        self._release = None

    # --- eventos

    def _advanced(self, job_id: str, progress: Progress) -> None:
        self._progress[job_id] = progress
        self.events.publish(ProgressEvent(id=job_id, progress=progress))

    def _changed(self, job: JobRecord) -> None:
        if job.state not in ACTIVE:
            self._progress.pop(job.id, None)
        view = self._view(job)
        self._share(lambda writer: writer.record(view))
        self.events.publish(DownloadEvent(download=view))

    def _removed(self, job_id: str) -> None:
        self._progress.pop(job_id, None)
        self._share(lambda writer: writer.forget(job_id))
        self.events.publish(RemovedEvent(id=job_id))

    def _share(self, action: Callable[[share.ShareWriter], object]) -> None:
        """Historial compartido: si la carpeta falla no se afecta a la descarga."""
        settings = self.worker.settings
        if not settings.sync_dir:
            return
        folder, name = Path(settings.sync_dir), share.device_name(settings.device_name)
        writer = self._writer
        if writer is None or (writer.folder, writer.device) != (folder, name):
            writer = self._writer = share.ShareWriter(folder, name)
        try:
            action(writer)
        except OSError as error:
            logging.getLogger(__name__).warning("historial compartido: %s", error)

    def _view(self, job: JobRecord) -> Download:
        return to_download(job, self._progress.get(job.id))

    def _get(self, job_id: str) -> Download:
        return self._view(self.db.get(job_id))

    def _require(self, job_id: str, *states: JobState) -> JobRecord:
        job = self.db.get(job_id)
        if job.state not in states:
            raise ApiProblem(409, f"no se puede con estado {job.state}")
        return job

    # --- consultas

    @staticmethod
    def _free_bytes(folder: Path) -> int:
        existing = next((p for p in (folder, *folder.parents) if p.exists()), None)
        if existing is None:
            return 0
        try:
            return shutil.disk_usage(existing).free
        except OSError:
            return 0

    def health(self) -> Health:
        """Versiones leídas al arrancar y espacio libre actual."""
        return Health(
            app_version=APP_VERSION,
            free_bytes=self._free_bytes(Path(self.worker.settings.download_dir)),
            **self._versions,
        )

    def tags(self) -> TagMap:
        return TagMap(tags=self._tags.all())

    def set_tags(self, job_id: str, tags: TagSet) -> TagSet:
        self.db.get(job_id)  # 404 si no existe
        return TagSet(tags=self._tags.set(job_id, tags.tags))

    def stats(self) -> Stats:
        """Totales, semanas y sitios de lo descargado en este PC."""
        return compute_stats(
            self._all(),
            date.today(),
            self._free_bytes(Path(self.worker.settings.download_dir)),
        )

    def update_ytdlp(self) -> ToolUpdate:
        """Última versión verificada de yt-dlp; con descargas en curso no se toca."""
        return self._swap_ytdlp(lambda binary: updater.update(binary), restoring=False)

    def restore_ytdlp(self) -> ToolUpdate:
        """Vuelve a la versión anterior guardada."""
        return self._swap_ytdlp(updater.restore, restoring=True)

    def _swap_ytdlp(
        self, action: Callable[[Path], object], restoring: bool
    ) -> ToolUpdate:
        if not self.queue.idle():
            raise ApiProblem(
                409, "hay descargas en curso o en cola; espera a que terminen",
                ErrorCode.NETWORK,
            )  # fmt: skip
        binary = default_binary()
        before = self._versions.get("ytdlp_version")
        try:
            outcome = action(binary)
        except updater.UpdateError as error:
            raise ApiProblem(409, str(error), ErrorCode.NETWORK) from None
        after = tool_version(str(binary), "--version") or ""
        self._versions["ytdlp_version"] = after or None
        changed = True if restoring else bool(getattr(outcome, "changed", True))
        return ToolUpdate(before=before, after=after, changed=changed)

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        """Análisis previo con el proxy general si no se indica otro."""
        settings = self.worker.settings
        if context.proxy is None:
            context = context.model_copy(update={"proxy": settings.proxy})
        check_public(url, settings.allow_private_networks, self.resolver)
        return self.engine.analyze(url, context)

    def _all(
        self,
        text: str = "",
        state: JobState | None = None,
        site: str | None = None,
        archived: bool = True,
    ) -> list[Download]:
        """`archived=False` salta lo que se quitó del historial (sigue en la
        biblioteca, que lo pide con `archived=True`)."""
        items, _ = self.db.search(text, state, site, limit=-1)
        return [self._view(job) for job in items if archived or not job.archived]

    def downloads(
        self, state: JobState | None, offset: int, limit: int
    ) -> DownloadList:
        """Todo menos lo descartado, lo más reciente primero."""
        items = [d for d in self._all(state=state, archived=False) if not d.dismissed]
        return DownloadList(items=items[offset : offset + limit], total=len(items))

    def history(
        self,
        text: str,
        state: JobState | None,
        site: str | None,
        sort: str,
        offset: int,
        limit: int,
        device: str | None = None,
        library: bool = False,
    ) -> DownloadList:
        """Archivo completo; en el PC principal, también el de los demás PCs."""
        items = self._all(text, state, site, archived=library)
        settings = self.worker.settings
        if settings.sync_main and settings.sync_dir:
            items = self._with_other_pcs(items, text, state, site, device)
        return sort_and_page(items, sort, offset, limit)

    def _with_other_pcs(
        self,
        local: list[Download],
        text: str,
        state: JobState | None,
        site: str | None,
        device: str | None,
    ) -> list[Download]:
        settings = self.worker.settings
        own = share.device_name(settings.device_name)
        mine = [d.model_copy(update={"device": own}) for d in local]
        reader = share.ShareReader(Path(settings.sync_dir or ""), own)
        hidden = self.hidden.ids()
        needle = text.casefold()

        def wanted(d: Download) -> bool:
            haystack = f"{d.title or ''} {d.url} {d.site or ''}".casefold()
            return (
                d.id not in hidden
                and (state is None or d.state is state)
                and (site is None or d.site == site)
                and needle in haystack
            )

        others = [d for d in self._other_pcs(reader) if wanted(d)]
        merged = [*mine, *others]
        return [d for d in merged if device is None or d.device == device]

    def _other_pcs(self, reader: share.ShareReader) -> list[Download]:
        key = (reader.folder, reader.own)
        cached = self._readers.get(key)
        if cached is None:
            cached = self._readers[key] = reader
        return cached.items()

    def log(self, job_id: str) -> str:
        """Registro ya redactado."""
        self.db.get(job_id)
        return self.log_store.read(job_id)

    # --- cambios en la cola

    def create(self, items: list[DownloadSpec]) -> CreateResult:
        """Si una URL no es válida no se añade ninguna."""
        for spec in items:
            normalize_url(spec.url)
        default = DuplicatePolicy(self.worker.settings.duplicate_policy)
        created, skipped = [], []
        for spec in items:
            if "duplicate_policy" not in spec.model_fields_set:
                spec = spec.model_copy(update={"duplicate_policy": default})
            job_id = self.queue.add(spec)
            if job_id is None:
                skipped.append(spec.url)
            else:
                created.append(self._get(job_id))
        return CreateResult(created=created, skipped_urls=skipped)

    def pause(self, job_id: str) -> Download:
        """En cola o activa."""
        self._require(job_id, JobState.QUEUED, *ACTIVE)
        self.queue.pause(job_id)
        return self._get(job_id)

    def resume(self, job_id: str) -> Download:
        """Quita la pausa."""
        self._require(job_id, JobState.QUEUED)
        self.queue.resume(job_id)
        return self._get(job_id)

    def cancel(self, job_id: str, delete_part: bool) -> Download:
        """Con `delete_part` también sirve para limpiar una ya terminada mal."""
        finished = (JobState.FAILED, JobState.CANCELED) if delete_part else ()
        self._require(job_id, JobState.QUEUED, *ACTIVE, *finished)
        self.queue.cancel(job_id, delete_part)
        return self._get(job_id)

    def retry(self, job_id: str, changes: RetryChanges | None = None) -> Download:
        """Fallida o cancelada, con la carpeta o las cabeceras corregidas."""
        job = self._require(job_id, JobState.FAILED, JobState.CANCELED)
        if changes is not None:
            self.db.update(job_id, spec_json=self._amended(job, changes))
        self.queue.retry(job_id)
        return self._get(job_id)

    @staticmethod
    def _amended(job: JobRecord, changes: RetryChanges) -> str:
        spec = DownloadSpec.model_validate_json(job.spec_json)
        wanted = changes.model_dump(exclude_none=True)
        update: dict[str, object] = {}
        folder = wanted.pop("directory", None)
        if folder is not None:
            if not Path(folder).is_absolute():
                raise ApiProblem(422, "la carpeta debe ser una ruta absoluta")
            update["directory"] = folder
        if wanted:
            update["context"] = spec.context.model_copy(update=wanted)
        return spec.model_copy(update=update).model_dump_json()

    def dismiss(self, job_id: str) -> Download:
        """Sigue en el historial, marcada."""
        self._require(job_id, JobState.FAILED, JobState.COMPLETED)
        self.db.update(job_id, dismissed=True)
        return self._get(job_id)

    def dismiss_all(self, state: JobState) -> ClearResult:
        """Descarta todas las completadas o fallidas de la vista Descargas."""
        if state not in (JobState.FAILED, JobState.COMPLETED):
            raise ApiProblem(422, "solo se descartan completadas o fallidas")
        removed = 0
        for job in self.db.search(state=state, limit=-1)[0]:
            if not job.dismissed:
                self.db.update(job.id, dismissed=True)
                removed += 1
        return ClearResult(removed=removed)

    def stop(self, job_id: str) -> Download:
        """Termina un directo en grabación y conserva lo grabado."""
        self.db.get(job_id)
        if not self.queue.finish(job_id):
            raise ApiProblem(
                409, "no hay una grabación en curso", ErrorCode.UNSUPPORTED_URL
            )
        self.worker.note(job_id, "terminar grabación: pedido por el usuario")
        return self._get(job_id)

    def clear_history(self, state: JobState | None) -> ClearResult:
        """Quita las entradas terminadas (de un estado o todas); nunca los archivos
        ni lo que está en marcha. Solo las de este PC."""
        done = {JobState.COMPLETED, JobState.FAILED, JobState.CANCELED}
        if state is not None and state not in done:
            raise ApiProblem(422, "solo se limpian descargas terminadas")
        wanted = {state} if state else done
        removed = 0
        for job in self.db.search(limit=-1)[0]:
            if job.state in wanted and not self.queue.is_running(job.id):
                self.delete_history(job.id, False)
                removed += 1
        return ClearResult(removed=removed)

    def delete_history(self, job_id: str, delete_file: bool) -> None:
        """Nunca con la descarga en marcha."""
        if share.is_remote_id(job_id):  # de otro PC: solo se quita de esta vista
            self.hidden.add(job_id)
            return
        job = self.db.get(job_id)
        if job.state in ACTIVE or self.queue.is_running(job_id):
            raise ApiProblem(409, "la descarga está en marcha")
        if not delete_file and job.state is JobState.COMPLETED and job.path:
            # Quitarla del historial no la saca de la biblioteca: el video sigue.
            self.db.update(job_id, archived=True)
            self._removed(job_id)  # sale del historial, de Descargas y del compartido
            return
        if delete_file:
            others, _ = self.db.search(limit=-1)
            if not any(o.id != job.id and o.path == job.path for o in others):
                for path in companion_files(job.path):
                    path.unlink(missing_ok=True)
            shutil.rmtree(self.worker.work_dir(job), ignore_errors=True)
        self.db.delete(job_id)
        self._tags.forget(job_id)
        self.worker.secrets.delete(job_id)
        self.log_store.delete(job_id)
