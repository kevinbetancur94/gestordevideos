"""Rutas del contrato (ARCHITECTURE §5). No hay lógica de descarga aquí."""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, FastAPI, Query, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.exceptions import HTTPException
from starlette.websockets import WebSocketDisconnect

from api import APP_VERSION
from api.backend import ApiProblem, Backend
from api.security import Guard
from core.api_schema import (
    API_PREFIX,
    AnalyzeRequest,
    ApiError,
    AppUpdate,
    Candidate,
    CandidateIn,
    ClearResult,
    CookieDomain,
    CookieImport,
    CreateDownloads,
    CreateResult,
    DeviceReactionsList,
    DeviceTastesList,
    Download,
    DownloadList,
    Health,
    ReactionList,
    ReactionSet,
    RecoEventIn,
    Recommend,
    RecommendationList,
    RetryChanges,
    Settings,
    Source,
    SourceCheckList,
    SourceList,
    Stats,
    SuggestionList,
    SyncCheck,
    TagMap,
    TagSet,
    Tastes,
    ToolUpdate,
    WeeklySummary,
)
from core.contracts import EngineError, ErrorCode, JobState, MediaInfo
from core.suggest.moods import Mood

Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=10_000)]


def _error(status: int, code: ErrorCode, detail: str) -> JSONResponse:
    body = ApiError(code=code, detail=detail).model_dump(mode="json")
    return JSONResponse(body, status_code=status)


def _routes(backend: Backend) -> APIRouter:
    statuses = (401, 403, 404, 409, 422, 501)
    responses: dict[int | str, dict[str, object]] = {
        s: {"model": ApiError} for s in statuses
    }
    # Python 3.13 renombró la frase del 422; fijarla mantiene el esquema estable.
    responses[422]["description"] = "Unprocessable Entity"
    api = APIRouter(prefix=API_PREFIX, responses=responses)

    @api.get("/health")
    def health() -> Health:
        return backend.health()

    @api.post("/analyze")
    def analyze(request: AnalyzeRequest) -> MediaInfo:
        return backend.analyze(request.url, request.context)

    @api.post("/downloads")
    def create(request: CreateDownloads) -> CreateResult:
        return backend.create(request.items)

    @api.get("/downloads")
    def downloads(
        state: JobState | None = None, offset: Offset = 0, limit: Limit = 100
    ) -> DownloadList:
        return backend.downloads(state, offset, limit)

    @api.post("/downloads/{id}/pause")
    def pause(id: str) -> Download:
        return backend.pause(id)

    @api.post("/downloads/{id}/resume")
    def resume(id: str) -> Download:
        return backend.resume(id)

    @api.post("/downloads/{id}/cancel")
    def cancel(id: str, delete_part: bool = False) -> Download:
        return backend.cancel(id, delete_part)

    @api.post("/downloads/{id}/retry")
    def retry(id: str, changes: RetryChanges | None = None) -> Download:
        return backend.retry(id, changes)

    @api.post("/downloads/dismiss")
    def dismiss_all(state: JobState) -> ClearResult:
        return backend.dismiss_all(state)

    @api.post("/downloads/{id}/dismiss")
    def dismiss(id: str) -> Download:
        return backend.dismiss(id)

    @api.post("/downloads/{id}/stop")
    def stop(id: str) -> Download:
        return backend.stop(id)

    @api.post("/tools/ytdlp/update")
    def update_ytdlp() -> ToolUpdate:
        return backend.update_ytdlp()

    @api.post("/tools/ytdlp/restore")
    def restore_ytdlp() -> ToolUpdate:
        return backend.restore_ytdlp()

    @api.get("/tags")
    def tags() -> TagMap:
        return backend.tags()

    @api.put("/tags/{id}")
    def set_tags(id: str, body: TagSet) -> TagSet:
        return backend.set_tags(id, body)

    @api.get("/stats")
    def stats() -> Stats:
        return backend.stats()

    @api.get("/app/update")
    def app_update() -> AppUpdate:
        return backend.app_update()

    @api.post("/app/update")
    def apply_app_update() -> AppUpdate:
        return backend.apply_app_update()

    @api.get("/downloads/{id}/log", response_class=PlainTextResponse)
    def log(id: str) -> str:
        return backend.log(id)

    @api.get("/history")
    def history(
        q: str = "",
        state: JobState | None = None,
        site: str | None = None,
        sort: str = "-created_at",
        offset: Offset = 0,
        limit: Limit = 100,
        device: str | None = None,
        library: bool = False,
    ) -> DownloadList:
        return backend.history(q, state, site, sort, offset, limit, device, library)

    @api.get("/suggestions")
    def suggestions(refresh: bool = False) -> SuggestionList:
        return backend.suggestions(refresh)

    @api.get("/sources")
    def get_sources() -> SourceList:
        return backend.sources()

    @api.put("/sources")
    def put_sources(items: list[Source]) -> SourceList:
        return backend.set_sources(items)

    @api.post("/sources/check")
    def check_sources() -> SourceCheckList:
        return backend.check_sources()

    @api.get("/summary/weekly")
    def weekly_summary() -> WeeklySummary:
        return backend.weekly_summary()

    @api.get("/moods/{name}")
    def mood(
        name: Mood,
        exclude: Annotated[list[str] | None, Query()] = None,
    ) -> SuggestionList:
        return backend.mood(name, exclude)

    @api.get("/search")
    def search(
        q: Annotated[str, Query(min_length=1, max_length=100)],
        adult: bool = False,
        source: str | None = None,
    ) -> SuggestionList:
        return backend.search(q, adult, source)

    @api.get("/tastes")
    def get_tastes() -> Tastes:
        return backend.tastes()

    @api.put("/tastes")
    def put_tastes(value: Tastes) -> Tastes:
        return backend.set_tastes(value)

    @api.get("/tastes/others")
    def others_tastes() -> DeviceTastesList:
        return backend.others_tastes()

    @api.get("/sync/check")
    def sync_check() -> SyncCheck:
        return backend.sync_check()

    @api.get("/reactions")
    def reactions() -> ReactionList:
        return backend.reactions()

    @api.put("/reactions")
    def put_reaction(request: ReactionSet) -> ReactionList:
        return backend.set_reaction(request)

    @api.get("/reactions/others")
    def others_reactions() -> DeviceReactionsList:
        return backend.others_reactions()

    @api.get("/recommendations")
    def recommendations() -> RecommendationList:
        return backend.recommendations()

    @api.post("/recommendations")
    def recommend(request: Recommend) -> RecommendationList:
        return backend.recommend(request)

    @api.post("/recommendations/status", status_code=204)
    def mark_recommendation(request: RecoEventIn) -> None:
        backend.mark_recommendation(request)

    @api.delete("/recommendations/{id}")
    def dismiss_recommendation(id: str) -> RecommendationList:
        return backend.dismiss_recommendation(id)

    @api.delete("/history")
    def clear_history(state: JobState | None = None) -> ClearResult:
        return backend.clear_history(state)

    @api.delete("/history/{id}", status_code=204)
    def delete_history(id: str, delete_file: bool = False) -> None:
        backend.delete_history(id, delete_file)

    @api.get("/settings")
    def get_settings() -> Settings:
        return backend.get_settings()

    @api.put("/settings")
    def put_settings(settings: Settings) -> Settings:
        return backend.put_settings(settings)

    @api.post("/settings/reset")
    def reset_settings() -> Settings:
        return backend.reset_settings()

    @api.get("/cookies")
    def cookies() -> list[CookieDomain]:
        return backend.cookies()

    @api.post("/cookies/import")
    def import_cookies(request: CookieImport) -> list[CookieDomain]:
        return backend.import_cookies(request.content.get_secret_value())

    @api.delete("/cookies/{domain}", status_code=204)
    def delete_cookies(domain: str) -> None:
        backend.delete_cookies(domain)

    @api.get("/candidates")
    def candidates() -> list[Candidate]:
        return backend.candidates()

    @api.post("/candidates")
    def add_candidate(candidate: CandidateIn) -> Candidate:
        return backend.add_candidate(candidate)

    @api.delete("/candidates", status_code=204)
    def clear_candidates() -> None:
        backend.clear_candidates()

    @api.post("/candidates/{id}/download")
    def download_candidate(id: str) -> Download:
        return backend.download_candidate(id)

    @api.websocket("/events")
    async def events(socket: WebSocket) -> None:
        await socket.accept()
        subscriber = backend.events.subscribe()

        async def forward() -> None:
            while True:
                await socket.send_text(await subscriber.queue.get())

        sender = asyncio.create_task(forward())
        try:
            while True:  # el cliente no envía nada; esto detecta el cierre
                await socket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            backend.events.unsubscribe(subscriber)
            sender.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await sender

    return api


def create_app(backend: Backend, token: str) -> FastAPI:
    """Aplicación completa; arranca y cierra el backend con ella."""

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        backend.start()
        try:
            yield
        finally:
            backend.close()

    app = FastAPI(
        title="Descargador",
        version=APP_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    @app.exception_handler(ApiProblem)
    def problem(request: Request, error: ApiProblem) -> JSONResponse:
        return _error(error.status, error.code, error.detail)

    @app.exception_handler(EngineError)
    def engine(request: Request, error: EngineError) -> JSONResponse:
        return _error(422, error.code, error.detail)

    @app.exception_handler(KeyError)
    def missing(request: Request, error: KeyError) -> JSONResponse:
        return _error(404, ErrorCode.UNKNOWN, "no existe")

    @app.exception_handler(HTTPException)
    def http(request: Request, error: HTTPException) -> JSONResponse:
        return _error(error.status_code, ErrorCode.UNKNOWN, str(error.detail))

    @app.exception_handler(RequestValidationError)
    def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        # Solo los nombres: el cuerpo puede traer cookies o contraseñas.
        fields = sorted({".".join(map(str, e["loc"])) for e in error.errors()})
        return _error(422, ErrorCode.UNKNOWN, f"no válido: {', '.join(fields)}")

    app.include_router(_routes(backend))
    app.add_middleware(Guard, token=token)
    return app
