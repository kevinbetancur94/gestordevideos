"""Endpoint de sugerencias de la API real."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from core.api_schema import (
    Download,
    Settings,
    Suggestion,
    SuggestionKind,
    SuggestionList,
)
from core.contracts import JobState
from core.queue.worker import Worker
from core.suggest import tips
from core.suggest.cache import RelatedCache
from core.suggest.related import Found, RelatedSearch, Seed, normalize

TTL = timedelta(hours=6)
RETRY_AFTER = timedelta(minutes=10)
SEEDS = 5
PER_SEED = 4
REASON = "Parecido a: {title}"


class SuggestEndpoints:
    """Mezcla de `RealBackend`: usa `_all`, `worker` y `_related`."""

    worker: Worker
    _related: RelatedCache
    searcher: Callable[[Settings], RelatedSearch]

    def _all(
        self, text: str = "", state: JobState | None = None, site: str | None = None
    ) -> list[Download]:
        raise NotImplementedError

    def _seeds(self, local: list[Download]) -> list[Seed]:
        seeds: dict[str, Seed] = {}
        for d in local:
            title = (d.title or "").strip()
            if d.state is JobState.COMPLETED and title and not d.device:
                seeds.setdefault(title.casefold(), Seed(title, d.url))
        return list(seeds.values())[:SEEDS]

    def suggestions(self, refresh: bool) -> SuggestionList:
        """Atajos del historial siempre; relacionados desde la caché, o buscados si
        está vencida o se pide actualizar."""
        local = sorted(
            (d for d in self._all() if not d.dismissed),
            key=lambda d: d.created_at,
            reverse=True,
        )
        known = {normalize(d.url) for d in local}
        cache = self._related
        error: str | None = None
        with cache.lock:
            at, related = cache.load()
            now = datetime.now(UTC)
            due = at is None or now - at > TTL
            paused = cache.retry_after is not None and now < cache.retry_after
            seeds = self._seeds(local)
            if seeds and (refresh or (due and not paused)):
                try:
                    found = self.searcher(self.worker.settings).search(
                        seeds, known, PER_SEED
                    )
                    related = [_view(item) for item in found]
                    at, cache.retry_after = now, None
                    cache.save(related, now)
                except RuntimeError as failure:
                    error = str(failure) or "la búsqueda no respondió"
                    cache.retry_after = now + RETRY_AFTER
        related = [item for item in related if normalize(item.url) not in known]
        return SuggestionList(
            items=[*related, *tips.from_history(local)],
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
