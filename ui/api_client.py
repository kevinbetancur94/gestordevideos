"""Cliente de la API local: una operación por endpoint del contrato.

Solo implementa `core.api_schema`; todas las operaciones vuelven de inmediato y
llaman a `on_ok` / `on_error` en el hilo de la interfaz (ver `ui/api_http.py`).
Los eventos en vivo están en `ui/api_events.py`.
"""

from typing import Any

from pydantic import TypeAdapter

from core.api_schema import (
    AppUpdate,
    Candidate,
    CandidateIn,
    ClearResult,
    CookieDomain,
    CreateResult,
    DeviceReactionsList,
    DeviceTastesList,
    Download,
    DownloadList,
    Health,
    ReactionList,
    ReactionSet,
    RecoAction,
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
from core.contracts import DownloadSpec, JobState, MediaInfo, RequestContext
from ui.api_http import (
    SLOW_TIMEOUT_S,
    TEXT,
    ApiConfig,
    ApiFailure,
    OnError,
    OnOk,
    Transport,
    context_body,
    spec_body,
)

__all__ = ["ApiClient", "ApiConfig", "ApiFailure"]


def _adapter(kind: Any) -> TypeAdapter[Any]:
    return TypeAdapter(kind)


_HEALTH = _adapter(Health)
_MEDIA = _adapter(MediaInfo)
_CREATE = _adapter(CreateResult)
_DOWNLOAD = _adapter(Download)
_LIST = _adapter(DownloadList)
_SETTINGS = _adapter(Settings)
_COOKIES = _adapter(list[CookieDomain])
_CANDIDATES = _adapter(list[Candidate])
_CANDIDATE = _adapter(Candidate)
_TOOL = _adapter(ToolUpdate)
_APP_UPDATE = _adapter(AppUpdate)
_STATS = _adapter(Stats)
_TAG_MAP = _adapter(TagMap)
_TAG_SET = _adapter(TagSet)
_CLEARED = _adapter(ClearResult)
_SUGGESTIONS = _adapter(SuggestionList)
_TASTES = _adapter(Tastes)
_WEEKLY = _adapter(WeeklySummary)
_SOURCES = _adapter(SourceList)
_SOURCE_CHECKS = _adapter(SourceCheckList)
_OTHER_TASTES = _adapter(DeviceTastesList)
_REACTIONS = _adapter(ReactionList)
_SYNC_CHECK = _adapter(SyncCheck)
_OTHER_REACTIONS = _adapter(DeviceReactionsList)
_RECOMMENDATIONS = _adapter(RecommendationList)


class ApiClient(Transport):
    """Un método por operación del contrato."""

    def _act(
        self, id: str, verb: str, on_ok: OnOk | None, on_error: OnError | None
    ) -> None:
        self._send("POST", f"/downloads/{id}/{verb}", _DOWNLOAD, on_ok, on_error)

    # Salud y análisis
    def health(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`Health`."""
        self._send("GET", "/health", _HEALTH, on_ok, on_error)

    def update_ytdlp(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`ToolUpdate`: baja, verifica y prueba el yt-dlp nuevo (tarda)."""
        self._send("POST", "/tools/ytdlp/update", _TOOL, on_ok, on_error,
                   timeout=SLOW_TIMEOUT_S * 3)  # fmt: skip

    def restore_ytdlp(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`ToolUpdate`: vuelve al yt-dlp anterior."""
        self._send("POST", "/tools/ytdlp/restore", _TOOL, on_ok, on_error)

    def analyze(
        self,
        url: str,
        context: RequestContext,
        on_ok: OnOk,
        on_error: OnError | None = None,
    ) -> None:
        """`MediaInfo` de una URL."""
        body = {"url": url, "context": context_body(context)}
        self._send(
            "POST",
            "/analyze",
            _MEDIA,
            on_ok,
            on_error,
            body=body,
            timeout=SLOW_TIMEOUT_S,
        )

    # Descargas
    def create(
        self,
        specs: list[DownloadSpec],
        on_ok: OnOk,
        on_error: OnError | None = None,
    ) -> None:
        """`CreateResult`: altas y URLs omitidas por duplicado."""
        body = {"items": [spec_body(spec) for spec in specs]}
        self._send("POST", "/downloads", _CREATE, on_ok, on_error, body=body)

    def downloads(
        self,
        on_ok: OnOk,
        on_error: OnError | None = None,
        state: JobState | None = None,
        limit: int = 500,
    ) -> None:
        """`DownloadList` de la cola y los recientes."""
        params: dict[str, Any] = {"limit": limit}
        if state is not None:
            params["state"] = state.value
        self._send("GET", "/downloads", _LIST, on_ok, on_error, params=params)

    def pause(
        self, id: str, on_ok: OnOk | None = None, on_error: OnError | None = None
    ) -> None:
        """Pausa una descarga."""
        self._act(id, "pause", on_ok, on_error)

    def resume(
        self, id: str, on_ok: OnOk | None = None, on_error: OnError | None = None
    ) -> None:
        """Reanuda una descarga."""
        self._act(id, "resume", on_ok, on_error)

    def retry(
        self,
        id: str,
        on_ok: OnOk | None = None,
        on_error: OnError | None = None,
        changes: RetryChanges | None = None,
    ) -> None:
        """Vuelve a encolar una fallida o cancelada, con correcciones opcionales."""
        if changes is None:
            self._act(id, "retry", on_ok, on_error)
            return
        body = changes.model_dump(mode="json", exclude_none=True)
        self._send(
            "POST", f"/downloads/{id}/retry", _DOWNLOAD, on_ok, on_error, body=body
        )

    def dismiss(
        self, id: str, on_ok: OnOk | None = None, on_error: OnError | None = None
    ) -> None:
        """Descarta una fallida o completada: deja de mostrarse en Descargas."""
        self._act(id, "dismiss", on_ok, on_error)

    def dismiss_all(
        self,
        state: JobState,
        on_ok: OnOk | None = None,
        on_error: OnError | None = None,
    ) -> None:
        """`ClearResult`: descarta todas las completadas o fallidas de Descargas."""
        self._send(
            "POST",
            "/downloads/dismiss",
            _CLEARED,
            on_ok,
            on_error,
            params={"state": state.value},
        )

    def stop(
        self, id: str, on_ok: OnOk | None = None, on_error: OnError | None = None
    ) -> None:
        """Detiene un directo conservando lo grabado."""
        self._act(id, "stop", on_ok, on_error)

    def cancel(
        self,
        id: str,
        on_ok: OnOk | None = None,
        on_error: OnError | None = None,
        delete_part: bool = False,
    ) -> None:
        """Cancela; el parcial se conserva salvo `delete_part`."""
        self._send(
            "POST",
            f"/downloads/{id}/cancel",
            _DOWNLOAD,
            on_ok,
            on_error,
            params={"delete_part": delete_part},
        )

    def log(self, id: str, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """Registro de la descarga, con secretos redactados."""
        self._send("GET", f"/downloads/{id}/log", TEXT, on_ok, on_error)

    # Historial
    def history(
        self,
        on_ok: OnOk,
        on_error: OnError | None = None,
        q: str = "",
        state: JobState | None = None,
        site: str | None = None,
        sort: str = "-created_at",
        offset: int = 0,
        limit: int = 100,
        device: str | None = None,
        library: bool = False,
    ) -> None:
        """Una página del historial; `library` incluye lo quitado del historial."""
        params: dict[str, Any] = {
            "q": q,
            "sort": sort,
            "offset": offset,
            "limit": limit,
        }
        if state is not None:
            params["state"] = state.value
        if site:
            params["site"] = site
        if device:
            params["device"] = device
        if library:
            params["library"] = True
        self._send("GET", "/history", _LIST, on_ok, on_error, params=params)

    def suggestions(
        self, on_ok: OnOk, on_error: OnError | None = None, refresh: bool = False
    ) -> None:
        """`SuggestionList`; con `refresh` se vuelven a buscar los relacionados."""
        params = {"refresh": "true"} if refresh else None
        self._send(
            "GET",
            "/suggestions",
            _SUGGESTIONS,
            on_ok,
            on_error,
            params=params,
            timeout=SLOW_TIMEOUT_S * 3,
        )

    def sources(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`SourceList`: fuentes de búsqueda de esta persona."""
        self._send("GET", "/sources", _SOURCES, on_ok, on_error)

    def set_sources(
        self, items: list[Source], on_ok: OnOk, on_error: OnError | None = None
    ) -> None:
        self._send(
            "PUT",
            "/sources",
            _SOURCES,
            on_ok,
            on_error,
            body=[i.model_dump(mode="json") for i in items],
        )

    def check_sources(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`SourceCheckList`: prueba cada fuente activa (tarda: pide varias páginas)."""
        self._send(
            "POST",
            "/sources/check",
            _SOURCE_CHECKS,
            on_ok,
            on_error,
            timeout=SLOW_TIMEOUT_S * 6,
        )

    def weekly_summary(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`WeeklySummary`: de qué iban las descargas de la semana."""
        self._send("GET", "/summary/weekly", _WEEKLY, on_ok, on_error)

    def mood(
        self,
        name: str,
        on_ok: OnOk,
        on_error: OnError | None = None,
        exclude: list[str] | None = None,
    ) -> None:
        """`SuggestionList` buscada según la categoría."""
        params: dict[str, object] | None = (
            {"exclude": exclude[:60]} if exclude else None
        )
        self._send(
            "GET",
            f"/moods/{name}",
            _SUGGESTIONS,
            on_ok,
            on_error,
            params=params,
            timeout=SLOW_TIMEOUT_S * 3,
        )

    def search(
        self,
        q: str,
        on_ok: OnOk,
        on_error: OnError | None = None,
        adult: bool = False,
        source: str | None = None,
    ) -> None:
        """`SuggestionList` con lo que se encontró para el texto escrito."""
        params: dict[str, object] = {"q": q, "adult": adult}
        if source:
            params["source"] = source
        self._send(
            "GET",
            "/search",
            _SUGGESTIONS,
            on_ok,
            on_error,
            params=params,
            timeout=SLOW_TIMEOUT_S * 3,
        )

    def tastes(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`Tastes`: lo que esta persona marcó (o vacío si nunca contestó)."""
        self._send("GET", "/tastes", _TASTES, on_ok, on_error)

    def set_tastes(
        self, value: Tastes, on_ok: OnOk, on_error: OnError | None = None
    ) -> None:
        self._send(
            "PUT",
            "/tastes",
            _TASTES,
            on_ok,
            on_error,
            body=value.model_dump(mode="json"),
        )

    def other_tastes(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`DeviceTastesList`: lo que compartieron los demás PCs (solo el principal)."""
        self._send("GET", "/tastes/others", _OTHER_TASTES, on_ok, on_error)

    def sync_check(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`SyncCheck`: estado de la carpeta sincronizada guardada en Ajustes."""
        self._send("GET", "/sync/check", _SYNC_CHECK, on_ok, on_error)

    def set_reaction(
        self, request: ReactionSet, on_ok: OnOk, on_error: OnError | None = None
    ) -> None:
        """`ReactionList`: «me encendió» / «no me prendió» / quitar."""
        self._send(
            "PUT",
            "/reactions",
            _REACTIONS,
            on_ok,
            on_error,
            body=request.model_dump(mode="json"),
        )

    def other_reactions(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`DeviceReactionsList`: reacciones compartidas por los demás PCs."""
        self._send("GET", "/reactions/others", _OTHER_REACTIONS, on_ok, on_error)

    def recommendations(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`RecommendationList`: recomendaciones vigentes en la carpeta sincronizada."""
        self._send("GET", "/recommendations", _RECOMMENDATIONS, on_ok, on_error)

    def recommend(
        self, request: Recommend, on_ok: OnOk, on_error: OnError | None = None
    ) -> None:
        """`RecommendationList`; solo el PC principal con carpeta sincronizada."""
        self._send(
            "POST",
            "/recommendations",
            _RECOMMENDATIONS,
            on_ok,
            on_error,
            body=request.model_dump(mode="json"),
            timeout=SLOW_TIMEOUT_S,
        )

    def mark_recommendation(self, url: str, action: RecoAction) -> None:
        """Avisa al principal qué hizo este PC con una recomendación."""
        self._send(
            "POST",
            "/recommendations/status",
            None,
            None,
            None,
            body=RecoEventIn(url=url, action=action).model_dump(mode="json"),
        )

    def dismiss_recommendation(
        self, id: str, on_ok: OnOk, on_error: OnError | None = None
    ) -> None:
        """`RecommendationList`: elimina una recomendación (id sin el prefijo)."""
        self._send(
            "DELETE", f"/recommendations/{id}", _RECOMMENDATIONS, on_ok, on_error
        )

    def tags(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`TagMap`: etiquetas de todas las descargas."""
        self._send("GET", "/tags", _TAG_MAP, on_ok, on_error)

    def set_tags(
        self,
        job_id: str,
        tags: list[str],
        on_ok: OnOk,
        on_error: OnError | None = None,
    ) -> None:
        """`TagSet` con las etiquetas ya normalizadas."""
        self._send(
            "PUT",
            f"/tags/{job_id}",
            _TAG_SET,
            on_ok,
            on_error,
            body=TagSet(tags=tags).model_dump(mode="json"),
        )

    def stats(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`Stats`: lo descargado en este PC."""
        self._send("GET", "/stats", _STATS, on_ok, on_error)

    def app_update(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`AppUpdate`: ¿hay una versión nueva de la aplicación?"""
        self._send("GET", "/app/update", _APP_UPDATE, on_ok, on_error)

    def apply_app_update(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """Baja e instala la nueva versión; después hay que cerrar la app."""
        self._send(
            "POST", "/app/update", _APP_UPDATE, on_ok, on_error,
            timeout=SLOW_TIMEOUT_S * 10,
        )  # fmt: skip

    def clear_history(
        self,
        on_ok: OnOk,
        on_error: OnError | None = None,
        state: JobState | None = None,
    ) -> None:
        """`ClearResult`: quita las entradas terminadas (de un estado o todas)."""
        params = {"state": state.value} if state else None
        self._send("DELETE", "/history", _CLEARED, on_ok, on_error, params=params)

    def delete_history(
        self,
        id: str,
        on_ok: OnOk | None = None,
        on_error: OnError | None = None,
        delete_file: bool = False,
    ) -> None:
        """Quita una entrada; con `delete_file` borra también el archivo."""
        self._send(
            "DELETE",
            f"/history/{id}",
            None,
            on_ok,
            on_error,
            params={"delete_file": delete_file},
        )

    # Ajustes y cookies
    def settings(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """`Settings` vigentes."""
        self._send("GET", "/settings", _SETTINGS, on_ok, on_error)

    def save_settings(
        self, settings: Settings, on_ok: OnOk, on_error: OnError | None = None
    ) -> None:
        """Guarda y devuelve los ajustes."""
        body = settings.model_dump(mode="json")
        self._send("PUT", "/settings", _SETTINGS, on_ok, on_error, body=body)

    def reset_settings(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """Vuelve a los valores por defecto."""
        self._send("POST", "/settings/reset", _SETTINGS, on_ok, on_error)

    def cookies(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """Dominios con sesión (nunca los valores)."""
        self._send("GET", "/cookies", _COOKIES, on_ok, on_error)

    def import_cookies(
        self, content: str, on_ok: OnOk, on_error: OnError | None = None
    ) -> None:
        """Importa un cookies.txt y devuelve los dominios resultantes."""
        body = {"content": content}
        self._send("POST", "/cookies/import", _COOKIES, on_ok, on_error, body=body)

    def delete_cookies(
        self, domain: str, on_ok: OnOk | None = None, on_error: OnError | None = None
    ) -> None:
        """Borra las cookies de un dominio."""
        self._send("DELETE", f"/cookies/{domain}", None, on_ok, on_error)

    # Sniffer
    def candidates(self, on_ok: OnOk, on_error: OnError | None = None) -> None:
        """Candidatos vigentes."""
        self._send("GET", "/candidates", _CANDIDATES, on_ok, on_error)

    def add_candidate(
        self, candidate: CandidateIn, on_ok: OnOk, on_error: OnError | None = None
    ) -> None:
        """Registra media vista por el navegador embebido."""
        body = candidate.model_dump(mode="json")
        body["context"] = context_body(candidate.context)
        self._send("POST", "/candidates", _CANDIDATE, on_ok, on_error, body=body)

    def clear_candidates(
        self, on_ok: OnOk | None = None, on_error: OnError | None = None
    ) -> None:
        """Descarta todos los candidatos."""
        self._send("DELETE", "/candidates", None, on_ok, on_error)

    def download_candidate(
        self, id: str, on_ok: OnOk, on_error: OnError | None = None
    ) -> None:
        """Descarga un candidato con sus cabeceras y cookies."""
        self._send("POST", f"/candidates/{id}/download", _DOWNLOAD, on_ok, on_error)
