"""Orden de resolución: yt-dlp primero y el motor genérico después.

Las URL de manifiestos y de archivos directos van primero al genérico (yt-dlp solo
bajaría el texto del manifiesto). Los errores definitivos (DRM, geobloqueo, login,
dirección bloqueada) no se reintentan con el otro motor.
"""

import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

from core.api_schema import Settings
from core.contracts import (
    CancelToken,
    DownloadEngine,
    DownloadSpec,
    EngineError,
    ErrorCode,
    MediaInfo,
    ProgressCallback,
    RequestContext,
)

DIRECT = re.compile(r"\.(m3u8|mpd|mp4|webm|mkv|mov|mp3|m4a)$", re.IGNORECASE)
RETRY_WITH_OTHER = {
    ErrorCode.UNSUPPORTED_URL,
    ErrorCode.EXTRACTOR_OUTDATED,
    ErrorCode.FORBIDDEN_REFERER,
    ErrorCode.UNKNOWN,
}


def prefers_generic(url: str) -> bool:
    return bool(DIRECT.search(urlsplit(url).path))


class ChainEngine:
    """Implementa `DownloadEngine` repartiendo entre dos motores reales."""

    name = "chain"

    def __init__(self, ytdlp: DownloadEngine, generic: DownloadEngine) -> None:
        self.ytdlp, self.generic = ytdlp, generic
        self._chosen: dict[str, DownloadEngine] = {}
        self._lock = threading.Lock()

    def configure(self, settings: Settings) -> None:
        """Concurrencia y reintentos de los dos motores."""
        for engine in (self.ytdlp, self.generic):
            if hasattr(engine, "fragments"):
                engine.fragments = settings.fragment_concurrency
            if hasattr(engine, "retries"):
                engine.retries = settings.segment_retries
            if hasattr(engine, "cookies_browser"):
                engine.cookies_browser = settings.cookies_browser
        if hasattr(self.generic, "settings"):
            self.generic.settings = settings

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        order = (
            (self.generic, self.ytdlp)
            if prefers_generic(url)
            else (
                self.ytdlp,
                self.generic,
            )
        )
        first_error: EngineError | None = None
        for engine in order:
            try:
                info = engine.analyze(url, context)
            except EngineError as error:
                if error.code not in RETRY_WITH_OTHER:
                    raise
                first_error = first_error or error  # el del primer motor informa mejor
                continue
            with self._lock:
                self._chosen[url] = engine
            return info
        assert first_error is not None
        raise first_error

    def download(
        self,
        spec: DownloadSpec,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
    ) -> list[Path]:
        with self._lock:
            engine = self._chosen.get(spec.url)
        if engine is None:  # tras reiniciar: se vuelve a analizar para decidir
            self.analyze(spec.url, spec.context)
            with self._lock:
                engine = self._chosen[spec.url]
        return engine.download(spec, work_dir, on_progress, cancel)
