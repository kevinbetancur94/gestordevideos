"""Atajos del historial local: lo que falló, se canceló o ya no está en disco."""

from collections.abc import Callable
from pathlib import Path

from core.api_schema import Download, Suggestion, SuggestionKind
from core.contracts import JobState
from core.suggest.related import normalize

LIMIT = 6
RETRY_REASON = {
    JobState.FAILED: "Falló la última vez",
    JobState.CANCELED: "Lo cancelaste",
}
MISSING_REASON = "El archivo ya no está en la carpeta"


def _view(d: Download, kind: SuggestionKind, reason: str) -> Suggestion:
    return Suggestion(
        id=f"{kind.value}:{d.id}",
        kind=kind,
        title=d.title or d.url,
        url=d.url,
        site=d.site,
        thumbnail_url=d.thumbnail_url,
        duration_s=d.duration_s,
        reason=reason,
    )


def from_history(
    downloads: list[Download],
    exists: Callable[[str], bool] = lambda path: Path(path).exists(),
) -> list[Suggestion]:
    """`downloads` va del más reciente al más antiguo; solo cuenta este PC.

    Una URL ya completada y con su archivo presente no se sugiere, y cada URL
    aparece una vez, con el motivo de su descarga más reciente.
    """
    done = {
        normalize(d.url)
        for d in downloads
        if d.state is JobState.COMPLETED and d.path and exists(d.path)
    }
    seen: set[str] = set()
    tips: list[Suggestion] = []
    for d in downloads:
        key = normalize(d.url)
        if d.device or d.dismissed or key in seen:
            continue
        seen.add(key)
        if key in done:
            continue
        if d.state in RETRY_REASON:
            tips.append(_view(d, SuggestionKind.RETRY, RETRY_REASON[d.state]))
        elif d.state is JobState.COMPLETED:
            tips.append(_view(d, SuggestionKind.MISSING, MISSING_REASON))
    return tips[:LIMIT]
