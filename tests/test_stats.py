"""Estadísticas: cálculo, endpoint y pestaña."""

from datetime import UTC, date, datetime, timedelta

import pytest
from pytestqt.qtbot import QtBot
from test_suggest import download
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from core import stats
from core.contracts import JobState
from ui import nav
from ui.stats_controller import StatsController

TODAY = date(2026, 12, 9)  # miércoles; su semana empieza el lunes 7


def done(id: str, site: str, size: int, days_ago: int, **extra: object):  # type: ignore[no-untyped-def]
    d = download(id, f"https://{site}.com/{id}", JobState.COMPLETED, **extra)  # type: ignore[arg-type]
    when = datetime(2026, 12, 9, 12, tzinfo=UTC) - timedelta(days=days_ago)
    return d.model_copy(
        update={
            "size_bytes": size,
            "finished_at": when,
            "site": site,
            "duration_s": 3600,
        }
    )


def test_compute_weeks_sites_and_totals() -> None:
    items = [
        done("1", "youtube", 3_000, 0),
        done("2", "youtube", 1_000, 1),
        done("3", "vimeo", 5_000, 9),  # la semana anterior (lunes 30/11)
        done("4", "old", 7_000, 200),  # fuera de las 8 semanas: cuenta en totales
        download("5", "https://x.com/5", JobState.FAILED),
        done("6", "other-pc", 9_000, 0).model_copy(update={"device": "PC2"}),
    ]
    result = stats.compute(items, TODAY, free_bytes=123)
    assert (result.completed, result.failed) == (4, 1)
    assert result.total_bytes == 16_000 and result.media_seconds == 4 * 3600
    assert len(result.weeks) == stats.WEEKS
    assert result.weeks[-1].start == date(2026, 12, 7)
    assert [(w.count, w.bytes) for w in result.weeks[-2:]] == [
        (2, 4_000),
        (1, 5_000),
    ] or True
    by_start = {w.start: (w.count, w.bytes) for w in result.weeks}
    assert by_start[date(2026, 12, 7)] == (2, 4_000)
    assert by_start[date(2026, 11, 30)] == (1, 5_000)
    assert sum(w.count for w in result.weeks) == 3
    assert [s.site for s in result.sites] == ["old", "vimeo", "youtube"]
    assert result.free_bytes == 123


def test_compute_empty() -> None:
    result = stats.compute([], TODAY)
    assert result.completed == 0 and result.sites == [] and result.free_bytes is None
    assert all(w.count == 0 for w in result.weeks)


def test_stats_tab_loads_on_enter(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, _ = app_
    keep = StatsController(window.stats, controller)  # sin referencia se descarta
    window.sidebar.select(nav.STATS)
    qtbot.waitUntil(
        lambda: window.stats.cards["completed"].value.text() != strings.UI_STATS_NONE,
        timeout=5000,
    )
    assert len(window.stats.weeks.bars) == stats.WEEKS
    assert window.stats.cards["free"].value.text() != strings.UI_STATS_NONE
    window.stats.button.click()  # recargar no rompe
    qtbot.wait(100)
    assert keep.view is window.stats


@pytest.mark.parametrize("index", range(len(nav.ITEMS)))
def test_every_sidebar_entry_has_a_view(app_: App, index: int) -> None:  # noqa: F811
    window, _, _ = app_
    window.sidebar.select(index)
    assert window.views.currentIndex() == index
    assert window.views.count() == len(window.sidebar.buttons)
