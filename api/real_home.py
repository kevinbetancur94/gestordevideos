"""«Para ti»: resumen semanal y búsquedas por ánimo."""

from collections.abc import Callable
from datetime import UTC, datetime

import strings
from core import insights
from core.api_schema import (
    Download,
    Settings,
    Suggestion,
    SuggestionKind,
    SuggestionList,
    Tastes,
    WeeklySummary,
)
from core.contracts import JobState
from core.queue.worker import Worker
from core.suggest import moods
from core.suggest.related import Found, RelatedSearch, Seed, normalize

PER_QUERY = 2
MAX_MOOD = 6
NAMES = {
    "soft": "suave y lento",
    "intense": "intenso",
    "new": "algo nuevo",
    "same": "más de lo que te gusta",
}


class HomeEndpoints:
    """Mezcla de `RealBackend`: usa `_all`, `_read_tastes`, `worker` y `searcher`."""

    worker: Worker
    searcher: Callable[[Settings], RelatedSearch]

    def _all(
        self, text: str = "", state: JobState | None = None, site: str | None = None
    ) -> list[Download]:
        raise NotImplementedError

    def _read_tastes(self) -> Tastes:
        raise NotImplementedError

    def weekly_summary(self) -> WeeklySummary:
        return insights.weekly(self._all(state=JobState.COMPLETED), datetime.now(UTC))

    def mood(self, name: moods.Mood) -> SuggestionList:
        """Busca por las etiquetas que encajan con el ánimo; no se guarda en caché."""
        mine = self._read_tastes()
        week = [t.tag for t in self.weekly_summary().top]
        picked = moods.pick(name, mine.tags, mine.adult, week)
        seeds = [Seed(strings.UI_TASTE_LABELS[tag].lower(), "") for tag in picked]
        known = {normalize(d.url) for d in self._all()}
        error = None
        found: list[Found] = []
        try:
            found = self.searcher(self.worker.settings).search(seeds, known, PER_QUERY)
        except RuntimeError as failure:
            error = str(failure) or "la búsqueda no respondió"
        reason = f"Para tu ánimo: {NAMES[name]}"
        items = [
            Suggestion(
                id=f"mood:{normalize(f.url)}",
                kind=SuggestionKind.RELATED,
                title=f.title,
                url=f.url,
                site=f.site,
                thumbnail_url=f.thumbnail,
                duration_s=f.duration_s,
                reason=reason,
            )
            for f in found[:MAX_MOOD]
        ]
        return SuggestionList(
            items=items, refreshed_at=datetime.now(UTC), related_error=error
        )
