"""Estadísticas de lo descargado en este PC, calculadas desde el historial."""

from collections import Counter
from datetime import date, datetime, timedelta

from core.api_schema import Download, SiteStat, Stats, WeekStat
from core.contracts import JobState

WEEKS = 8
TOP_SITES = 6


def week_start(day: date) -> date:
    """El lunes de esa semana."""
    return day - timedelta(days=day.weekday())


def compute(
    downloads: list[Download], today: date, free_bytes: int | None = None
) -> Stats:
    """Totales, últimas `WEEKS` semanas (con ceros) y los sitios más usados.

    Cuenta solo descargas de este PC; el tamaño y la fecha son los de la descarga
    completada (`finished_at`, o `created_at` si falta).
    """
    mine = [d for d in downloads if not d.device]
    done = [d for d in mine if d.state is JobState.COMPLETED]
    this_week = week_start(today)
    starts = [this_week - timedelta(weeks=n) for n in range(WEEKS - 1, -1, -1)]
    count: Counter[date] = Counter()
    size: Counter[date] = Counter()
    site_count: Counter[str] = Counter()
    site_size: Counter[str] = Counter()
    for d in done:
        when: datetime = d.finished_at or d.created_at
        start = week_start(when.astimezone().date())
        count[start] += 1
        size[start] += d.size_bytes or 0
        site = d.site or "otro"
        site_count[site] += 1
        site_size[site] += d.size_bytes or 0
    ranked = sorted(site_count, key=lambda s: (-site_size[s], -site_count[s], s))
    return Stats(
        completed=len(done),
        failed=sum(1 for d in mine if d.state is JobState.FAILED),
        total_bytes=sum(d.size_bytes or 0 for d in done),
        media_seconds=sum(d.duration_s or 0 for d in done),
        weeks=[WeekStat(start=s, count=count[s], bytes=size[s]) for s in starts],
        sites=[
            SiteStat(site=s, count=site_count[s], bytes=site_size[s])
            for s in ranked[:TOP_SITES]
        ],
        free_bytes=free_bytes,
    )
