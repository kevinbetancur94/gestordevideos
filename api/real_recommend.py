"""Recomendaciones del PC principal a los demás PCs (un solo sentido)."""

import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from api.backend import ApiProblem
from core.api_schema import (
    Download,
    Recommend,
    Recommendation,
    RecommendationList,
    Settings,
    Suggestion,
    SuggestionKind,
)
from core.contracts import ErrorCode, MediaInfo, RequestContext
from core.metadata.files import public_url
from core.queue.worker import Worker
from core.storage.paths import Paths
from core.suggest.dismissed import DismissStore
from core.suggest.recommend import MAX, RecommendStore
from core.suggest.related import normalize
from core.suggest.teasers import clean_note, teaser
from core.sync import share


class RecommendEndpoints:
    """Mezcla de `RealBackend`: usa `worker`, `paths` y `analyze`."""

    worker: Worker
    paths: Paths

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        raise NotImplementedError

    def _recommend_store(self) -> RecommendStore | None:
        settings = self.worker.settings
        return RecommendStore(Path(settings.sync_dir)) if settings.sync_dir else None

    def recommendations(self) -> RecommendationList:
        store = self._recommend_store()
        return RecommendationList(items=store.read() if store else [], limit=MAX)

    def recommend(self, request: Recommend) -> RecommendationList:
        settings = self.worker.settings
        store = self._recommend_store()
        if store is None or not settings.sync_main:
            raise ApiProblem(
                409,
                "solo el PC principal con carpeta sincronizada puede recomendar",
                ErrorCode.UNSUPPORTED_URL,
            )
        url = public_url(request.url.strip())
        if urlsplit(url).scheme not in ("http", "https"):
            raise ApiProblem(422, "el enlace no es válido", ErrorCode.UNSUPPORTED_URL)
        title, thumb, duration = (
            request.title,
            request.thumbnail_url,
            request.duration_s,
        )
        if not title:
            try:
                info = self.analyze(url, RequestContext())
                title = info.title
                thumb = thumb or (info.thumbnails[0] if info.thumbnails else None)
                duration = duration or info.duration_s
            except Exception:  # un enlace que no se pudo analizar igual se recomienda
                title = None
        item = Recommendation(
            id=uuid.uuid4().hex,
            url=url,
            title=title or urlsplit(url).netloc or url,
            site=request.site or urlsplit(url).hostname,
            thumbnail_url=thumb,
            duration_s=duration,
            target=(request.target or "").strip() or None,
            note=clean_note(request.note),
            author=share.device_name(settings.device_name),
            created_at=datetime.now(UTC),
        )
        return RecommendationList(items=store.add(item), limit=MAX)

    def dismiss_recommendation(self, id: str) -> RecommendationList:
        """Elimina una recomendación: del archivo compartido si es el principal; en los
        demás PCs solo deja de mostrarse aquí (ellos no escriben en esa carpeta)."""
        store = self._recommend_store()
        if store is None:
            raise ApiProblem(
                409, "no hay carpeta sincronizada", ErrorCode.UNSUPPORTED_URL
            )
        found = next((r for r in store.read() if r.id == id), None)
        if found is None:
            raise ApiProblem(404, "esa recomendación ya no está")
        if self.worker.settings.sync_main:
            store.remove(id)
        else:
            DismissStore(self.paths.base).add(found.url)
        return RecommendationList(items=store.read(), limit=MAX)

    def _recommended_for_me(
        self, settings: Settings, known: set[str], local: list[Download]
    ) -> list[Suggestion]:
        """Lo que mandó el principal para este PC y que aún no se descargó."""
        store = self._recommend_store()
        if store is None or settings.sync_main:
            return []
        own = share.device_name(settings.device_name)
        gone = DismissStore(self.paths.base).urls()
        found = []
        for item in reversed(store.read()):
            if normalize(item.url) in known or normalize(item.url) in gone:
                continue
            if item.target and share.file_stem(item.target) != share.file_stem(own):
                continue
            found.append(
                Suggestion(
                    id=f"recommended:{item.id}",
                    kind=SuggestionKind.RECOMMENDED,
                    title=item.title,
                    url=item.url,
                    site=item.site,
                    thumbnail_url=item.thumbnail_url,
                    duration_s=item.duration_s,
                    reason=teaser(item.title, item.note),
                )
            )
        return found
