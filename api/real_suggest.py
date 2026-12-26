"""Endpoint de sugerencias de la API real."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from api.real_reactions import ReactionEndpoints
from api.real_recommend import RecommendEndpoints
from core.api_schema import (
    Download,
    Settings,
    Suggestion,
    SuggestionKind,
    SuggestionList,
)
from core.contracts import JobState
from core.queue.worker import Worker
from core.suggest import sources, tips
from core.suggest.cache import RelatedCache
from core.suggest.related import Found, RelatedSearch, Seed, normalize

TTL = timedelta(hours=6)
RETRY_AFTER = timedelta(minutes=10)
SEEDS = 5
MAX_RELATED = 10  # en total, repartidos entre las últimas descargas
REASON = "Parecido a: {title}"


class SuggestEndpoints(RecommendEndpoints, ReactionEndpoints):
    """Mezcla de `RealBackend`: usa `_all`, `worker` y `_related`."""

    worker: Worker
    _related: RelatedCache
    searcher: Callable[[Settings], RelatedSearch]

    def _all(
        self, text: str = "", state: JobState | None = None, site: str | None = None
    ) -> list[Download]:
        raise NotImplementedError

    def _seeds(self, local: list[Download]) -> list[Seed]:
        """Semillas para buscar parecidos en YouTube; nunca usa títulos +18."""
        seeds: dict[str, Seed] = {}
        for title in self.hot_titles(exclude_adult=True)[:2]:
            seeds.setdefault(title.casefold(), Seed(title, ""))
        for d in local:
            title = (d.title or "").strip()
            if (
                d.state is JobState.COMPLETED
                and title
                and not d.device
                and not sources.looks_adult(d.url)
            ):
                seeds.setdefault(title.casefold(), Seed(title, d.url))
        return list(seeds.values())[:SEEDS]

    def suggestions(self, refresh: bool) -> SuggestionList:
        """Atajos del historial siempre; relacionados desde la caché, o buscados si
        está vencida o se pide actualizar."""
        everything = sorted(self._all(), key=lambda d: d.created_at, reverse=True)
        local = [d for d in everything if not d.dismissed]
        known = {normalize(d.url) for d in everything}
        cache = self._related
        error: str | None = None
        with cache.lock:
            at, related = cache.load()
            now = datetime.now(UTC)
            due = at is None or now - at > TTL
            paused = cache.retry_after is not None and now < cache.retry_after
            seeds = self._seeds(everything)  # también las descartadas de la lista
            if seeds and (refresh or (due and not paused)):
                try:
                    per_seed = -(-MAX_RELATED // len(seeds))
                    found = self.searcher(self.worker.settings).search(
                        seeds, known, per_seed
                    )
                    related = [_view(item) for item in found][:MAX_RELATED]
                    if related:  # una búsqueda vacía no se guarda: se reintenta
                        at, cache.retry_after = now, None
                        cache.save(related, now)
                    else:
                        cache.retry_after = now + RETRY_AFTER
                except RuntimeError as failure:
                    error = str(failure) or "la búsqueda no respondió"
                    cache.retry_after = now + RETRY_AFTER
        cold = self.cold_urls()
        completed = {
            normalize(d.url) for d in everything if d.state is JobState.COMPLETED
        }
        related = [item for item in related if normalize(item.url) not in known | cold]
        sent = [
            item
            for item in self._recommended_for_me(self.worker.settings, completed, local)
            if normalize(item.url) not in cold
        ]
        return SuggestionList(
            items=[*sent, *related, *tips.from_history(local)],
            refreshed_at=at,
            related_error=error,
        )


def _view(found: Found) -> Suggestion:
    return Suggestion(
        id=f"related:{normalize(found.url)}",
        kind=SuggestionKind.RELATED,
        title=found.title,
        url=found.url,
        site=found.site,
        thumbnail_url=found.thumbnail,
        duration_s=found.duration_s,
        reason=REASON.format(title=found.reason),
    )
