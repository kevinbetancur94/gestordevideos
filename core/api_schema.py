"""Contrato de la API local (REST y WebSocket). Congelado en la Fase 0."""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, SecretStr

from core.contracts import (
    DownloadSpec,
    ErrorCode,
    JobState,
    Model,
    Progress,
    RequestContext,
)

AUTH_HEADER = "X-Auth-Token"
CLIENT_ORIGIN = "app://descargador"
API_PREFIX = "/api/v1"


class Health(Model):
    """Salud y versiones."""

    app_version: str
    ytdlp_version: str | None
    ffmpeg_version: str | None
    ffprobe_version: str | None
    js_runtime: str | None
    free_bytes: int


class ApiError(Model):
    """Cuerpo de cualquier respuesta de error."""

    code: ErrorCode
    detail: str = ""


class AnalyzeRequest(Model):
    """Petición de análisis."""

    url: str
    context: RequestContext = RequestContext()


class CreateDownloads(Model):
    """Alta de una o varias descargas."""

    items: list[DownloadSpec] = Field(min_length=1, max_length=500)


class Download(Model):
    """Descarga vista por los clientes; no incluye cabeceras ni cookies."""

    id: str
    url: str
    title: str | None
    site: str | None
    state: JobState
    paused: bool
    dismissed: bool
    is_live: bool
    quality: str | None
    path: str | None
    size_bytes: int | None
    duration_s: float | None
    thumbnail_url: str | None
    error: ApiError | None
    progress: Progress | None
    created_at: datetime
    finished_at: datetime | None
    device: str | None = None  # PC de origen; None = este PC


class CreateResult(Model):
    """Altas realizadas y URLs omitidas por duplicado."""

    created: list[Download]
    skipped_urls: list[str]


class DownloadList(Model):
    """Página de descargas o de historial."""

    items: list[Download]
    total: int


class ClearResult(Model):
    """Entradas quitadas del historial en una limpieza (los archivos no se tocan)."""

    removed: int


class WeekStat(Model):
    """Una semana (desde su lunes) de descargas completadas."""

    start: date
    count: int
    bytes: int


class SiteStat(Model):
    site: str
    count: int
    bytes: int


class Stats(Model):
    """Lo descargado en este PC; `weeks` va de la más antigua a la actual."""

    completed: int
    failed: int
    total_bytes: int
    media_seconds: float
    weeks: list[WeekStat]
    sites: list[SiteStat]  # por tamaño, de mayor a menor
    free_bytes: int | None


class TagSet(Model):
    """Etiquetas de una descarga (se normalizan al guardarlas)."""

    tags: list[str]


class TagMap(Model):
    """Etiquetas de todas las descargas que tienen; clave: id de la descarga."""

    tags: dict[str, list[str]]


class AppUpdate(Model):
    """Estado de la actualización de la propia app (`POST` la aplica)."""

    current: str
    latest: str
    available: bool
    notes: str = ""


class SuggestionKind(StrEnum):
    """Origen de una sugerencia."""

    RELATED = "related"  # parecido a lo último descargado
    RETRY = "retry"  # falló o se canceló
    MISSING = "missing"  # descargado, pero el archivo ya no está
    RECOMMENDED = "recommended"  # lo envió el PC principal
    SEARCH = "search"  # resultado de lo que se escribió en el buscador


class Suggestion(Model):
    """Algo que se puede descargar con un clic; la descarga usa `POST /downloads`."""

    id: str
    kind: SuggestionKind
    title: str
    url: str
    site: str | None
    thumbnail_url: str | None
    duration_s: float | None
    reason: str  # «Parecido a: …», «Falló la última vez»…


class SuggestionList(Model):
    """Sugerencias; `refreshed_at` es la última búsqueda de relacionados."""

    items: list[Suggestion]
    refreshed_at: datetime | None
    related_error: str | None = None  # la búsqueda falló; se muestran las anteriores


class Recommend(Model):
    """Pedido del PC principal: recomendar un video a los demás PCs."""

    url: str
    title: str | None = None  # si falta, se intenta analizar el enlace
    site: str | None = None
    thumbnail_url: str | None = None
    duration_s: float | None = None
    target: str | None = None  # nombre de un PC; None = todos
    note: str | None = None  # frase corta que se muestra como dicha por la app


class Recommendation(Model):
    """Una recomendación guardada en la carpeta sincronizada."""

    id: str
    url: str
    title: str
    site: str | None = None
    thumbnail_url: str | None = None
    duration_s: float | None = None
    target: str | None = None
    note: str | None = None
    author: str  # PC que la envió; no se muestra en pantalla (anonimato)
    created_at: datetime


class RecommendationList(Model):
    """Las recomendaciones vigentes; `limit` es el máximo que se conserva."""

    items: list[Recommendation]
    limit: int


RecoAction = Literal["revealed", "opened", "downloaded", "dismissed"]


class RecoEventIn(Model):
    """Acción de un PC secundario sobre una recomendación recibida."""

    url: str
    action: RecoAction


class RecoEvent(Model):
    url: str
    action: RecoAction
    at: datetime


class DeviceRecoStatus(Model):
    """Estados de recomendaciones publicados por un PC en la carpeta sincronizada."""

    device: str
    events: list[RecoEvent] = []
    updated_at: datetime


class Tastes(Model):
    """Gustos de esta persona. `adult`: confirmó ser mayor de edad (habilita lo +18)."""

    answered: bool = False
    adult: bool = False
    tags: list[str] = []
    share: bool = False  # los ve el PC principal, por la carpeta sincronizada


class DeviceTastes(Model):
    """Gustos que un PC compartió con el principal."""

    device: str
    tags: list[str]
    updated_at: datetime


class DeviceTastesList(Model):
    items: list[DeviceTastes]


class SyncDevice(Model):
    """Un PC que dejó archivos en la carpeta sincronizada."""

    name: str
    last_seen: datetime | None = None
    files: list[str] = []


class SyncCheck(Model):
    """Resultado de «Probar carpeta»; `status` es un código que la interfaz explica."""

    status: Literal["ok", "no_folder", "missing", "read_only"]
    devices: list[SyncDevice] = []
    has_recommendations: bool = False


class ReactionSet(Model):
    """Pedido: «me encendió» (`hot`), «no me prendió» (`cold`) o quitar (`None`)."""

    url: str
    title: str = ""
    value: Literal["hot", "cold"] | None = None


class Reaction(Model):
    url: str
    title: str
    value: Literal["hot", "cold"]
    at: datetime


class ReactionList(Model):
    items: list[Reaction]


class DeviceReactions(Model):
    """Reacciones que un PC compartió con el principal."""

    device: str
    items: list[Reaction]
    updated_at: datetime


class DeviceReactionsList(Model):
    items: list[DeviceReactions]


class Source(Model):
    """Una fuente de búsqueda: dirección con `{q}` donde va la palabra."""

    name: str
    template: str
    enabled: bool = True
    adult: bool = False  # sitio +18: solo lo usan «Prohibido» y la búsqueda con +18


class SourceList(Model):
    items: list[Source]
    limit: int


class SourceCheck(Model):
    """Qué pasó al probar una fuente con una palabra de prueba."""

    name: str
    template: str
    status: Literal["ok", "empty", "error"]
    count: int = 0  # videos reconocidos en la página
    seconds: float = 0.0
    detail: str | None = None  # por qué no sirvió, en palabras de la persona


class SourceCheckList(Model):
    items: list[SourceCheck]


class TagCount(Model):
    tag: str  # identificador del catálogo de gustos
    count: int


class WeeklySummary(Model):
    """Lo descargado en los últimos 7 días y de qué iba, según los títulos."""

    total: int
    top: list[TagCount]


class ToolUpdate(Model):
    """Resultado de actualizar o restaurar una herramienta (yt-dlp)."""

    before: str | None
    after: str
    changed: bool


class RetryChanges(Model):
    """Lo que se puede corregir al reintentar una descarga fallida."""

    directory: str | None = None
    referer: str | None = None
    origin: str | None = None
    user_agent: str | None = None


class Settings(Model):
    """Ajustes editables desde los clientes."""

    download_dir: str
    filename_template: str = "{autor_o_estudio}/{titulo} [{id}]"
    duplicate_policy: Literal["skip", "rename", "overwrite"] = "skip"
    cookies_browser: Literal["", "firefox", "edge", "chrome", "brave", "opera"] = ""
    max_concurrent: int = Field(default=3, ge=1, le=10)
    fragment_concurrency: int = Field(default=8, ge=1, le=16)
    segment_retries: int = Field(default=3, ge=1, le=10)
    manifest_max_age_min: int = Field(default=10, ge=1)
    live_max_hours: float = Field(default=4, gt=0)
    live_max_gb: float = Field(default=20, gt=0)
    live_stale_cycles: int = Field(default=6, ge=2)
    rate_limit_bps: int | None = Field(default=None, gt=0)
    proxy: str | None = None
    allow_private_networks: bool = False
    clipboard_monitor: bool = True
    notifications: bool = True
    close_to_tray: bool = False
    low_disk_gb: float = Field(default=5, ge=0)
    discreet_level: Literal["mosaico", "oculto", "off"] = "mosaico"
    cache_thumbnails: bool = True
    device_name: str = ""  # vacío = el nombre del equipo
    sync_dir: str | None = None  # carpeta sincronizada del historial compartido
    sync_main: bool = False  # este es el PC principal: lee los historiales de los demás


class CookieImport(Model):
    """Contenido de un cookies.txt en formato Netscape."""

    content: SecretStr


class CookieDomain(Model):
    """Dominio con cookies; los valores nunca salen del núcleo."""

    domain: str
    count: int
    expires_at: datetime | None


class CandidateIn(Model):
    """Petición de media observada por el navegador o la extensión."""

    url: str
    page_url: str
    context: RequestContext


class Candidate(Model):
    """Candidato del sniffer tras clasificarlo."""

    id: str
    url: str
    page_url: str
    kind: Literal["hls", "dash", "mp4", "webm"]
    status: Literal["probing", "valid", "forbidden", "drm", "expired", "error"]
    max_height: int | None
    bandwidth_bps: int | None
    variant_count: int
    captured_at: datetime
    expires_at: datetime | None


class ProgressEvent(Model):
    """Progreso de un job (máximo 4 por segundo)."""

    type: Literal["progress"] = "progress"
    id: str
    progress: Progress


class DownloadEvent(Model):
    """Alta o cambio de estado."""

    type: Literal["download"] = "download"
    download: Download


class RemovedEvent(Model):
    """Descarga eliminada del historial."""

    type: Literal["removed"] = "removed"
    id: str


class CandidateEvent(Model):
    """Candidato nuevo o actualizado."""

    type: Literal["candidate"] = "candidate"
    candidate: Candidate


Event = Annotated[
    ProgressEvent | DownloadEvent | RemovedEvent | CandidateEvent,
    Field(discriminator="type"),
]
