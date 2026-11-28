"""Contratos del núcleo: estados, errores, modelos e interfaz de motor.

CONGELADOS al aprobar la Fase 0: cualquier cambio se propone antes.
"""

from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class JobState(StrEnum):
    """Estado principal de una descarga. La pausa es un indicador aparte."""

    QUEUED = "queued"
    RESOLVING = "resolving"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"


_S = JobState
# Volver a QUEUED desde un estado activo cubre la recuperación tras un cierre.
TRANSITIONS: dict[JobState, frozenset[JobState]] = {
    _S.QUEUED: frozenset({_S.RESOLVING, _S.FAILED, _S.CANCELED}),
    _S.RESOLVING: frozenset({_S.DOWNLOADING, _S.QUEUED, _S.FAILED, _S.CANCELED}),
    _S.DOWNLOADING: frozenset(
        {_S.PROCESSING, _S.RESOLVING, _S.QUEUED, _S.FAILED, _S.CANCELED}
    ),
    _S.PROCESSING: frozenset({_S.COMPLETED, _S.QUEUED, _S.FAILED, _S.CANCELED}),
    _S.COMPLETED: frozenset(),
    _S.FAILED: frozenset({_S.QUEUED}),
    _S.CANCELED: frozenset({_S.QUEUED}),
}


def can_transition(source: JobState, target: JobState) -> bool:
    """Indica si la máquina de estados permite pasar de `source` a `target`."""
    return target in TRANSITIONS[source]


class ErrorCode(StrEnum):
    """Códigos de fallo; cada uno se traduce a un mensaje en `strings.py`."""

    GEO_BLOCKED = "geo_blocked"
    LOGIN_REQUIRED = "login_required"
    DRM = "drm"
    FORBIDDEN_REFERER = "forbidden_referer"
    TOKEN_EXPIRED = "token_expired"
    TIMEOUT = "timeout"
    DISK_FULL = "disk_full"
    EXTRACTOR_OUTDATED = "extractor_outdated"
    FFMPEG_MISSING = "ffmpeg_missing"
    INTEGRITY_FAILED = "integrity_failed"
    YTDLP_MISSING = "ytdlp_missing"
    JS_RUNTIME_MISSING = "js_runtime_missing"
    UNSUPPORTED_URL = "unsupported_url"
    BLOCKED_ADDRESS = "blocked_address"
    NETWORK = "network"
    UNKNOWN = "unknown"


class EngineError(Exception):
    """Fallo de un motor, con código accionable y detalle ya redactado."""

    def __init__(self, code: ErrorCode, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class Model(BaseModel):
    """Base estricta: rechaza campos desconocidos."""

    model_config = ConfigDict(extra="forbid")


class Preset(StrEnum):
    """Preajustes de calidad."""

    BEST = "best"
    P1080 = "1080p"
    P720 = "720p"
    AUDIO = "audio"
    VIDEO = "video"


class DuplicatePolicy(StrEnum):
    """Qué hacer si la URL o el ID ya están en el historial."""

    SKIP = "skip"
    RENAME = "rename"
    OVERWRITE = "overwrite"


class RequestContext(Model):
    """Cabeceras y red de una petición. La cookie nunca se imprime."""

    referer: str | None = None
    origin: str | None = None
    user_agent: str | None = None
    cookie: SecretStr | None = None
    proxy: str | None = None
    rate_limit_bps: int | None = Field(default=None, gt=0)
    no_check_certificate: bool = False


class Variant(Model):
    """Una calidad o pista disponible."""

    id: str
    has_video: bool
    has_audio: bool
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    bitrate_bps: int | None = None
    size_bytes: int | None = None
    language: str | None = None
    drm: bool = False
    accessible: bool = True


class PlaylistEntry(Model):
    """Elemento de una playlist o perfil."""

    index: int = Field(ge=1)
    url: str
    title: str | None = None


class MediaInfo(Model):
    """Resultado del análisis previo."""

    url: str
    engine: str
    extractor: str | None = None
    media_id: str | None = None
    title: str
    uploader: str | None = None
    duration_s: float | None = None
    thumbnails: list[str] = []
    variants: list[Variant] = []
    subtitles: list[str] = []
    entries: list[PlaylistEntry] = []
    is_live: bool = False
    drm: bool = False
    guest_quality_limited: bool = False


class DownloadSpec(Model):
    """Lo que el usuario pide descargar."""

    url: str
    preset: Preset = Preset.BEST
    variant_id: str | None = None
    audio_ids: list[str] = []
    subtitle_ids: list[str] = []
    audio_format: str = Field(default="m4a", pattern="^(mp3|m4a|opus)$")
    container: str = Field(default="mp4", pattern="^(mp4|mkv|webm)$")
    trim_start_s: float | None = Field(default=None, ge=0)
    trim_end_s: float | None = Field(default=None, gt=0)
    filename: str | None = None
    directory: str | None = None
    duplicate_policy: DuplicatePolicy = DuplicatePolicy.SKIP
    playlist_items: str | None = None
    context: RequestContext = RequestContext()


class Progress(Model):
    """Avance de una descarga."""

    downloaded_bytes: int = Field(ge=0)
    total_bytes: int | None = None
    speed_bps: float | None = None
    eta_s: float | None = None
    segments_done: int | None = None
    segments_total: int | None = None
    elapsed_s: float = 0.0


ProgressCallback = Callable[[Progress], None]


class CancelToken(Protocol):
    """Señal de parada que el motor consulta con frecuencia."""

    def is_set(self) -> bool:
        """Verdadero si se pidió pausar, cancelar o detener."""
        ...


class DownloadEngine(Protocol):
    """Interfaz común de los motores yt-dlp y genérico."""

    name: str

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        """Analiza sin descargar. Lanza `EngineError`."""
        ...

    def download(
        self,
        spec: DownloadSpec,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
    ) -> list[Path]:
        """Descarga a `work_dir` y devuelve los archivos. Conserva los `.part`."""
        ...
