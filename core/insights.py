"""Resumen semanal: de qué iban las descargas, por palabras en los títulos.

Todo es local: los títulos no salen del PC.
"""

import re
from collections import Counter
from datetime import datetime, timedelta

from core.api_schema import Download, TagCount, WeeklySummary
from core.contracts import JobState

TOP = 3
WORDS: dict[str, str] = {
    "accion": r"acci[oó]n|action|pelea|fight|combate",
    "terror": r"terror|horror|miedo|scary",
    "comedia": r"comedia|comedy|humor|funny",
    "ciencia_ficcion": r"ciencia ficci[oó]n|sci-?fi|science fiction",
    "drama": r"drama",
    "animacion": r"animaci[oó]n|animation|cartoon|animado",
    "musica": r"m[uú]sica|music|concierto|concert",
    "documentales": r"documental|documentary",
    "misterio": r"misterio|mystery",
    "suspenso": r"suspenso|suspense|thriller",
    "aventura": r"aventura|adventure",
    "erotico": r"er[oó]tic",
    "sensual": r"sensual|sexy",
    "pasional": r"pasi[oó]n|passion",
    "solo_adultos": r"\+18|18\+|adult",
    "porno": r"porn|xxx",
    "amateur": r"amateur",
    "parejas": r"pareja|couple",
    "lenceria": r"lencer[ií]a|lingerie",
    "lesbico": r"l[eé]sbic|lesbian",
    "maduras": r"madura|mature|milf",
    "pov": r"\bpov\b",
    "masajes": r"masaje|massage",
    "latinas": r"latina|latin",
    "rubias": r"rubia|blonde",
    "morenas": r"morena|brunette",
    "incesto": r"incest|step-?(?:mom|dad|sis|bro|son|daughter)",
}
_PATTERNS = {tag: re.compile(words, re.IGNORECASE) for tag, words in WORDS.items()}


def tags_in(title: str) -> list[str]:
    return [tag for tag, pattern in _PATTERNS.items() if pattern.search(title)]


def weekly(items: list[Download], now: datetime) -> WeeklySummary:
    """Completadas en los últimos 7 días; las etiquetas más frecuentes primero."""
    since = now - timedelta(days=7)
    recent = [
        d
        for d in items
        if d.state is JobState.COMPLETED and (d.finished_at or d.created_at) >= since
    ]
    counts: Counter[str] = Counter()
    for download in recent:
        counts.update(tags_in(download.title or ""))
    top = [TagCount(tag=t, count=n) for t, n in counts.most_common(TOP)]
    return WeeklySummary(total=len(recent), top=top)
