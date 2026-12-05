"""Lo que debe saber hacer quien esté detrás de las rutas."""

from typing import Protocol

from api.events import EventHub
from core.api_schema import (
    AppUpdate,
    Candidate,
    CandidateIn,
    ClearResult,
    CookieDomain,
    CreateResult,
    Download,
    DownloadList,
    Health,
    RetryChanges,
    Settings,
    Stats,
    SuggestionList,
    TagMap,
    TagSet,
    ToolUpdate,
)
from core.contracts import (
    DownloadSpec,
    ErrorCode,
    JobState,
    MediaInfo,
    RequestContext,
)


class ApiProblem(Exception):
    """Respuesta de error con cuerpo `ApiError`."""

    def __init__(
        self, status: int, detail: str = "", code: ErrorCode = ErrorCode.UNKNOWN
    ) -> None:
        super().__init__(detail)
        self.status, self.detail, self.code = status, detail, code


class Backend(Protocol):
    """Una función por endpoint del contrato."""

    events: EventHub

    def start(self) -> None: ...
    def close(self) -> None: ...
    def health(self) -> Health: ...
    def analyze(self, url: str, context: RequestContext) -> MediaInfo: ...
    def create(self, items: list[DownloadSpec]) -> CreateResult: ...
    def downloads(
        self, state: JobState | None, offset: int, limit: int
    ) -> DownloadList: ...
    def pause(self, job_id: str) -> Download: ...
    def resume(self, job_id: str) -> Download: ...
    def cancel(self, job_id: str, delete_part: bool) -> Download: ...
    def retry(self, job_id: str, changes: RetryChanges | None = None) -> Download: ...
    def dismiss(self, job_id: str) -> Download: ...
    def stop(self, job_id: str) -> Download: ...
    def update_ytdlp(self) -> ToolUpdate: ...
    def restore_ytdlp(self) -> ToolUpdate: ...
    def log(self, job_id: str) -> str: ...
    def history(
        self,
        text: str,
        state: JobState | None,
        site: str | None,
        sort: str,
        offset: int,
        limit: int,
        device: str | None = None,
    ) -> DownloadList: ...
    def delete_history(self, job_id: str, delete_file: bool) -> None: ...
    def suggestions(self, refresh: bool) -> SuggestionList: ...
    def stats(self) -> Stats: ...
    def tags(self) -> TagMap: ...
    def set_tags(self, job_id: str, tags: TagSet) -> TagSet: ...
    def app_update(self) -> AppUpdate: ...
    def apply_app_update(self) -> AppUpdate: ...
    def clear_history(self, state: JobState | None) -> ClearResult: ...
    def get_settings(self) -> Settings: ...
    def put_settings(self, settings: Settings) -> Settings: ...
    def reset_settings(self) -> Settings: ...
    def cookies(self) -> list[CookieDomain]: ...
    def import_cookies(self, content: str) -> list[CookieDomain]: ...
    def delete_cookies(self, domain: str) -> None: ...
    def candidates(self) -> list[Candidate]: ...
    def add_candidate(self, candidate: CandidateIn) -> Candidate: ...
    def clear_candidates(self) -> None: ...
    def download_candidate(self, candidate_id: str) -> Download: ...


SORT_KEYS = ("created_at", "title", "site", "size_bytes", "duration_s")


def sort_and_page(
    items: list[Download], sort: str, offset: int, limit: int
) -> DownloadList:
    """Orden `campo` o `-campo` (descendente); los vacíos van al final."""
    key = sort.removeprefix("-")
    if key not in SORT_KEYS:
        raise ApiProblem(422, f"sort admite: {', '.join(SORT_KEYS)}")
    known = [item for item in items if getattr(item, key) is not None]
    known.sort(
        key=lambda item: (
            str(getattr(item, key)).casefold()
            if key in ("title", "site")
            else getattr(item, key)
        ),
        reverse=sort.startswith("-"),
    )
    ordered = known + [item for item in items if getattr(item, key) is None]
    return DownloadList(items=ordered[offset : offset + limit], total=len(items))
