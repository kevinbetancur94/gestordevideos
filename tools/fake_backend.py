"""Backend en memoria: mismo contrato que el real, sin red ni disco."""

import threading
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from api import APP_VERSION
from api.backend import ApiProblem, sort_and_page
from api.events import EventHub
from core.api_schema import (
    AppUpdate,
    ClearResult,
    CreateResult,
    DeviceReactionsList,
    DeviceTastes,
    DeviceTastesList,
    Download,
    DownloadEvent,
    DownloadList,
    Health,
    Reaction,
    ReactionList,
    ReactionSet,
    RecoEventIn,
    Recommend,
    Recommendation,
    RecommendationList,
    RemovedEvent,
    RetryChanges,
    Source,
    SourceCheck,
    SourceCheckList,
    SourceList,
    Stats,
    Suggestion,
    SuggestionKind,
    SuggestionList,
    SyncCheck,
    SyncDevice,
    TagCount,
    TagMap,
    TagSet,
    Tastes,
    ToolUpdate,
    WeeklySummary,
)
from core.contracts import (
    DownloadSpec,
    ErrorCode,
    JobState,
    MediaInfo,
    RequestContext,
)
from core.tags import clean as clean_tags
from tools.fake_config import FakeConfig
from tools.fake_scenarios import SCRIPTS, TOTAL_BYTES, media_info, pick
from tools.fake_sim import ACTIVE, Job, Simulation


class FakeBackend(Simulation, FakeConfig):
    """Avanza con un hilo propio o a mano con `step` (para pruebas)."""

    def __init__(
        self, scenarios: Iterable[str] = (), rate_hz: float = 4, auto: bool = True
    ) -> None:
        # A más de 4 Hz (--stress) no se limita: es lo que se quiere probar.
        self.events = EventHub(0.25 if rate_hz <= 4 else 0)
        self.rate_hz, self.auto = rate_hz, auto
        self.jobs: dict[str, Job] = {}
        self._tag_map: dict[str, list[str]] = {}
        self._recommended: list[Recommendation] = []
        self._reactions: list[Reaction] = []
        self._tastes = Tastes()
        self._sources: list[Source] = []
        self._lock = threading.RLock()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self.init_config()
        for scenario in scenarios:
            self._seed(scenario)

    def _seed(self, scenario: str) -> None:
        if scenario == "carga":
            for number in range(20):
                self._add(
                    f"https://fake.test/lenta/{number}", "lenta", age_s=60 + number
                )
        else:
            self._add(f"https://fake.test/{scenario}", scenario, age_s=30)

    def start(self) -> None:
        """Arranca el reloj."""
        if not self.auto:
            return
        self._stopping.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def close(self) -> None:
        """Detiene el reloj."""
        self._stopping.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        period = 1 / self.rate_hz
        while not self._stopping.wait(period):
            self.step(period)

    # --- endpoints

    def _add(self, url: str, scenario: str, age_s: int = 0) -> Download:
        script = SCRIPTS[scenario]
        download = Download(
            id=uuid.uuid4().hex,
            url=url,
            title=script.title,
            site="fake.test",
            state=JobState.QUEUED,
            paused=False,
            dismissed=False,
            is_live=script.live,
            quality="1080p",
            path=None,
            size_bytes=None if script.live else TOTAL_BYTES,
            duration_s=None,
            thumbnail_url=None,
            error=None,
            progress=None,
            created_at=datetime.now(UTC) - timedelta(seconds=age_s),
            finished_at=None,
        )
        self.jobs[download.id] = Job(download, scenario)
        self.events.publish(DownloadEvent(download=download))
        return download

    def health(self) -> Health:
        return Health(
            app_version=APP_VERSION,
            ytdlp_version="2026.11.23",
            ffmpeg_version="ffmpeg version 7.0",
            ffprobe_version="ffprobe version 7.0",
            js_runtime="deno 2.0",
            free_bytes=184_000_000_000,
        )

    def update_ytdlp(self) -> ToolUpdate:
        return ToolUpdate(before="2026.11.23", after="2026.12.01", changed=True)

    def restore_ytdlp(self) -> ToolUpdate:
        return ToolUpdate(before="2026.12.01", after="2026.11.23", changed=True)

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        if not url.startswith(("http://", "https://")):
            raise ApiProblem(422, "solo http o https", ErrorCode.UNSUPPORTED_URL)
        return media_info(url, pick(url))

    def create(self, items: list[DownloadSpec]) -> CreateResult:
        for spec in items:
            if not spec.url.startswith(("http://", "https://")):
                raise ApiProblem(422, "solo http o https", ErrorCode.UNSUPPORTED_URL)
        created, skipped = [], []
        with self._lock:
            for spec in items:
                if any(j.download.url == spec.url for j in self.jobs.values()):
                    skipped.append(spec.url)
                else:
                    created.append(self._add(spec.url, pick(spec.url)))
        return CreateResult(created=created, skipped_urls=skipped)

    def _job(self, job_id: str, *states: JobState) -> Job:
        job = self.jobs[job_id]
        if states and job.download.state not in states:
            raise ApiProblem(409, f"no se puede con estado {job.download.state}")
        return job

    def downloads(
        self, state: JobState | None, offset: int, limit: int
    ) -> DownloadList:
        items = self._list(state)
        items = [d for d in items if not d.dismissed]
        return DownloadList(items=items[offset : offset + limit], total=len(items))

    def _list(self, state: JobState | None) -> list[Download]:
        with self._lock:
            items = [job.download for job in self.jobs.values()]
        items.sort(key=lambda d: d.created_at, reverse=True)
        return [d for d in items if state is None or d.state is state]

    def suggestions(self, refresh: bool) -> SuggestionList:
        """Dos sugerencias fijas para probar la pestaña sin red."""
        items = [
            Suggestion(
                id=f"related:{n}",
                kind=SuggestionKind.RELATED,
                title=f"Video parecido {n}",
                url=f"https://example.com/watch/{n}",
                site="example",
                thumbnail_url=None,
                duration_s=60.0 * n,
                reason="Parecido a: Video de ejemplo",
            )
            for n in (1, 2)
        ]
        return SuggestionList(items=items, refreshed_at=None)

    def sources(self) -> SourceList:
        return SourceList(items=list(self._sources), limit=8)

    def set_sources(self, items: list[Source]) -> SourceList:
        self._sources = list(items)[:8]
        return self.sources()

    def check_sources(self) -> SourceCheckList:
        return SourceCheckList(
            items=[
                SourceCheck(name=s.name, template=s.template, status="ok", count=6)
                for s in self._sources
                if s.enabled
            ]
        )

    def weekly_summary(self) -> WeeklySummary:
        top = [TagCount(tag="accion", count=2), TagCount(tag="suspenso", count=1)]
        return WeeklySummary(total=3, top=top)

    def mood(self, name: str, exclude: list[str] | None = None) -> SuggestionList:
        item = Suggestion(
            id=f"mood:{name}",
            kind=SuggestionKind.SEARCH,
            title=f"Video para la categoría {name}",
            url=f"https://example.com/mood/{name}",
            site="example",
            thumbnail_url=None,
            duration_s=90.0,
            reason="Categoría",
        )
        return SuggestionList(items=[item], refreshed_at=None)

    def search(
        self, q: str, adult: bool = False, source: str | None = None
    ) -> SuggestionList:
        item = Suggestion(
            id=f"mood:search:{q}",
            kind=SuggestionKind.SEARCH,
            title=f"Resultado para {q}",
            url=f"https://example.com/search/{q}",
            site="example",
            thumbnail_url=None,
            duration_s=60.0,
            reason=f"Tu búsqueda: {q}",
        )
        return SuggestionList(items=[item], refreshed_at=None)

    def tastes(self) -> Tastes:
        return self._tastes

    def set_tastes(self, value: Tastes) -> Tastes:
        self._tastes = value.model_copy(update={"answered": True})
        return self._tastes

    def others_tastes(self) -> DeviceTastesList:
        item = DeviceTastes(
            device="Portátil", tags=["accion", "erotico"], updated_at=datetime.now(UTC)
        )
        return DeviceTastesList(items=[item])

    def sync_check(self) -> SyncCheck:
        return SyncCheck(
            status="ok",
            devices=[SyncDevice(name="Portatil", files=["historial"])],
        )

    def reactions(self) -> ReactionList:
        return ReactionList(items=list(self._reactions))

    def set_reaction(self, request: ReactionSet) -> ReactionList:
        self._reactions = [r for r in self._reactions if r.url != request.url]
        if request.value:
            self._reactions.append(
                Reaction(
                    url=request.url,
                    title=request.title,
                    value=request.value,
                    at=datetime.now(UTC),
                )
            )
        return ReactionList(items=list(self._reactions))

    def others_reactions(self) -> DeviceReactionsList:
        return DeviceReactionsList(items=[])

    def recommendations(self) -> RecommendationList:
        return RecommendationList(items=list(self._recommended), limit=10)

    def mark_recommendation(self, request: RecoEventIn) -> None:
        return None

    def recommend(self, request: Recommend) -> RecommendationList:
        item = Recommendation(
            id=f"r{len(self._recommended)}",
            url=request.url,
            title=request.title or request.url,
            site=request.site,
            thumbnail_url=request.thumbnail_url,
            duration_s=request.duration_s,
            target=request.target,
            note=request.note,
            author="PC de prueba",
            created_at=datetime.now(UTC),
        )
        self._recommended = [*self._recommended, item][-10:]
        return RecommendationList(items=self._recommended, limit=10)

    def dismiss_recommendation(self, id: str) -> RecommendationList:
        self._recommended = [r for r in self._recommended if r.id != id]
        return RecommendationList(items=self._recommended, limit=10)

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
        needle = text.casefold()
        items = [
            d
            for d in self._list(state)
            if needle in f"{d.title} {d.url}".casefold() and site in (None, d.site)
        ]
        return sort_and_page(items, sort, offset, limit)

    def pause(self, job_id: str) -> Download:
        with self._lock:
            job = self._job(job_id, JobState.QUEUED, *ACTIVE)
            self._set(job, state=JobState.QUEUED, paused=True, progress=None)
            return job.download

    def resume(self, job_id: str) -> Download:
        with self._lock:
            job = self._job(job_id, JobState.QUEUED)
            self._set(job, paused=False)
            return job.download

    def cancel(self, job_id: str, delete_part: bool) -> Download:
        with self._lock:
            finished = (JobState.FAILED, JobState.CANCELED) if delete_part else ()
            job = self._job(job_id, JobState.QUEUED, *ACTIVE, *finished)
            if job.download.state is not JobState.FAILED:
                self._set(job, state=JobState.CANCELED, progress=None)
            return job.download

    def retry(self, job_id: str, changes: RetryChanges | None = None) -> Download:
        with self._lock:
            job = self._job(job_id, JobState.FAILED, JobState.CANCELED)
            job.will_fail, job.done = False, 0.0
            self._set(
                job, state=JobState.QUEUED, error=None, paused=False, dismissed=False
            )
            return job.download

    def dismiss(self, job_id: str) -> Download:
        with self._lock:
            job = self._job(job_id, JobState.FAILED, JobState.COMPLETED)
            self._set(job, dismissed=True)
            return job.download

    def dismiss_all(self, state: JobState) -> ClearResult:
        if state not in (JobState.FAILED, JobState.COMPLETED):
            raise ApiProblem(422, "solo se descartan completadas o fallidas")
        removed = 0
        with self._lock:
            for job in list(self.jobs.values()):
                if job.download.state is state and not job.download.dismissed:
                    self._set(job, dismissed=True)
                    removed += 1
        return ClearResult(removed=removed)

    def stop(self, job_id: str) -> Download:
        with self._lock:
            job = self._job(job_id, JobState.DOWNLOADING)
            if not job.download.is_live:
                raise ApiProblem(409, "no es un directo")
            self._complete(job)
            return job.download

    def log(self, job_id: str) -> str:
        job = self.jobs[job_id]
        return f"analizando\nescenario {job.scenario}\n"

    def delete_history(self, job_id: str, delete_file: bool) -> None:
        with self._lock:
            if self.jobs[job_id].download.state in ACTIVE:
                raise ApiProblem(409, "la descarga está en marcha")
            del self.jobs[job_id]
        self.events.publish(RemovedEvent(id=job_id))

    def tags(self) -> TagMap:
        return TagMap(tags=dict(self._tag_map))

    def set_tags(self, job_id: str, tags: TagSet) -> TagSet:
        self._job(job_id)
        cleaned = clean_tags(tags.tags)
        if cleaned:
            self._tag_map[job_id] = cleaned
        else:
            self._tag_map.pop(job_id, None)
        return TagSet(tags=cleaned)

    def stats(self) -> Stats:
        from datetime import date

        from core import stats

        return stats.compute(self._list(None), date.today(), 50 * 10**9)

    def app_update(self) -> AppUpdate:
        return AppUpdate(current="dev", latest="2099.01.01.1", available=True, notes="")

    def apply_app_update(self) -> AppUpdate:
        return self.app_update()

    def clear_history(self, state: JobState | None) -> ClearResult:
        done = {JobState.COMPLETED, JobState.FAILED, JobState.CANCELED}
        with self._lock:
            ids = [
                id
                for id, job in self.jobs.items()
                if job.download.state in done and state in (None, job.download.state)
            ]
            for id in ids:
                del self.jobs[id]
        for id in ids:
            self.events.publish(RemovedEvent(id=id))
        return ClearResult(removed=len(ids))

    def download_candidate(self, candidate_id: str) -> Download:
        candidate = self.found[candidate_id]
        if candidate.status != "valid":
            raise ApiProblem(409, f"candidato {candidate.status}", ErrorCode.UNKNOWN)
        with self._lock:
            return self._add(candidate.url, "normal")
