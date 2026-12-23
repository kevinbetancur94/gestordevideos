"""«Para ti»: resumen semanal, ánimos, sorpresa y sorpresas veladas."""

import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pytestqt.qtbot import QtBot
from test_api import V1
from test_queue import clip  # noqa: F401  (fixture: video de prueba)
from test_suggest import FakeSearch, finish_one, parts  # noqa: F401  (fixture)
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from core import insights, tastes
from core.api_schema import (
    Download,
    SuggestionKind,
    SuggestionList,
    TagCount,
    WeeklySummary,
)
from core.contracts import JobState
from core.suggest import moods
from core.suggest.related import Found
from ui import home, nav
from ui.home_controller import HomeController
from ui.suggestions_controller import SuggestionsController
from ui.widgets.for_you import ForYouPanel

NOW = datetime(2026, 12, 6, 12, tzinfo=UTC)


def done(
    title: str, days_ago: float = 1, state: JobState = JobState.COMPLETED
) -> Download:
    when = NOW - timedelta(days=days_ago)
    return Download(
        id=title,
        url=f"https://x.test/{title}",
        title=title,
        site="x",
        state=state,
        paused=False,
        dismissed=False,
        is_live=False,
        path=None,
        size_bytes=None,
        duration_s=None,
        quality=None,
        thumbnail_url=None,
        error=None,
        progress=None,
        created_at=when,
        finished_at=when,
    )


def test_weekly_counts_only_recent_completed_by_title_keywords() -> None:
    items = [
        done("Pelea de acción 1"),
        done("Action movie"),
        done("Thriller nocturno"),
        done("Acción vieja", days_ago=20),
        done("Acción fallida", state=JobState.FAILED),
        done("Sin género"),
    ]
    summary = insights.weekly(items, NOW)
    assert summary.total == 4
    assert [(t.tag, t.count) for t in summary.top] == [("accion", 2), ("suspenso", 1)]
    assert insights.weekly([], NOW) == WeeklySummary(total=0, top=[])
    assert set(insights.WORDS) == set(tastes.ALL)


def test_mood_picks_respect_the_adult_confirmation() -> None:
    rng = random.Random(1)
    chosen = ["erotico", "porno", "accion", "terror"]
    soft = moods.pick("soft", chosen, True, [], rng)
    assert set(soft) <= {"erotico", "accion", "terror"}
    intense = moods.pick("intense", chosen, True, [], rng)
    assert set(intense) <= {"erotico", "accion", "terror"}  # nunca lo explícito
    safe = moods.pick("intense", chosen, False, [], rng)
    assert set(safe) <= set(tastes.GENERAL)
    assert set(moods.pick("new", chosen, True, [], rng)).isdisjoint(chosen)
    assert moods.pick("same", chosen, True, ["terror", "porno"], rng)
    assert moods.pick("soft", [], False, [], rng)  # sin gustos: opciones por defecto
    for name in moods.POOLS:
        general = moods.pick(name, ["terror"], False, [], rng)
        assert general and set(general) <= set(tastes.GENERAL)
        assert set(moods.pick(name, [], True, [], rng)) <= set(tastes.ALL)
        if name != "forbidden":
            for _ in range(20):  # aunque haya marcado explícitos, no se usan
                got = moods.pick(name, list(tastes.ALL), True, ["porno"], rng)
                assert set(got).isdisjoint(tastes.EXPLICIT), name
    forbidden = moods.pick("forbidden", ["porno", "accion"], True, [], rng)
    assert forbidden == ["porno"]
    assert set(moods.pick("forbidden", [], True, [], rng)) <= set(tastes.EXPLICIT)


def test_api_weekly_and_mood(parts: tuple[TestClient, FakeSearch, object]) -> None:  # noqa: F811
    client, search, _ = parts
    search.results = [
        Found(f"V{n}", f"https://www.youtube.com/watch?v={n}", "youtube", None, 9, "x")
        for n in range(4)
    ]
    finish_one(client)
    weekly = WeeklySummary.model_validate(client.get(f"{V1}/summary/weekly").json())
    assert weekly.total == 1
    client.put(f"{V1}/tastes", json={"tags": ["accion"], "adult": False})
    answer = SuggestionList.model_validate(client.get(f"{V1}/moods/soft").json())
    assert answer.items and len(search.calls) == 1
    assert all(i.kind is SuggestionKind.SEARCH for i in answer.items)
    assert answer.items[0].reason.startswith("Categoría:")
    assert client.get(f"{V1}/moods/otro").status_code == 422


def test_greeting_depends_on_the_hour_and_week_line() -> None:
    assert home.greeting(3) == strings.UI_HOME_GREET_NIGHT
    assert home.greeting(9) == strings.UI_HOME_GREET_MORNING
    assert home.greeting(15) == strings.UI_HOME_GREET_AFTERNOON
    assert home.greeting(22) == strings.UI_HOME_GREET_EVENING
    top = [TagCount(tag="accion", count=2), TagCount(tag="suspenso", count=1)]
    line = home.week_line(WeeklySummary(total=3, top=top))
    assert line is not None and "acción · suspenso" in line
    assert home.week_line(WeeklySummary(total=0, top=[])) is None


def test_panel_buttons_emit(qtbot: QtBot) -> None:
    from ui import fonts

    fonts.load()
    panel = ForYouPanel()
    qtbot.addWidget(panel)
    panel.show()
    got: list[str] = []
    panel.mood.connect(got.append)
    panel.moods["intense"].click()
    panel.set_week("algo")
    panel.more.click()
    assert got == ["intense", "same"] and panel.week_row.isVisible()
    panel.set_teaser(2)
    assert panel.teaser_row.isVisible() and "2" in panel.teaser.text()
    panel.set_teaser(0)
    assert not panel.teaser_row.isVisible()


def test_home_flow_mood_veiled_recommendations_and_surprise(
    app_: App,  # noqa: F811
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    window, controller, _ = app_
    suggestions = SuggestionsController(window.suggestions, controller)
    keep = HomeController(window.suggestions, controller, suggestions)
    window.sidebar.select(nav.SUGGESTIONS)
    qtbot.waitUntil(lambda: window.suggestions.home.week_row.isVisible(), timeout=5000)
    window.suggestions.home.moods["soft"].click()
    qtbot.waitUntil(
        lambda: strings.UI_HOME_MOOD_STATUS in window.suggestions.status.text(),
        timeout=5000,
    )
    qtbot.waitUntil(lambda: window.suggestions.home.moods["soft"].isEnabled())
    # recomendaciones del principal: veladas hasta «Descubrir»
    base = suggestions.items or {}
    sample = next(iter(base.values()))
    sent = sample.model_copy(
        update={"id": "recommended:1", "kind": SuggestionKind.RECOMMENDED}
    )
    answer = SuggestionList(items=[sample, sent], refreshed_at=None)
    suggestions.show(answer, "x")
    assert window.suggestions.results.model.rowCount() == 1
    assert not window.suggestions.recommended.isVisibleTo(window.suggestions)
    assert window.suggestions.home.teaser_row.isVisibleTo(window.suggestions)
    window.suggestions.home.reveal_button.click()
    assert window.suggestions.results.model.rowCount() == 1
    assert window.suggestions.recommended.model.rowCount() == 1
    home = window.suggestions.home
    assert home.teaser_row.isVisibleTo(window.suggestions)  # sigue: ahora para taparlas
    assert home.hide_button.isVisibleTo(window.suggestions)
    assert not home.reveal_button.isVisibleTo(window.suggestions)
    assert "1" in home.teaser.text()
    home.hide_button.click()  # volver a ocultar
    assert window.suggestions.recommended.model.rowCount() == 0
    assert not window.suggestions.recommended.isVisibleTo(window.suggestions)
    assert home.reveal_button.isVisibleTo(window.suggestions)
    assert not home.hide_button.isVisibleTo(window.suggestions)
    home.reveal_button.click()
    assert window.suggestions.recommended.model.rowCount() == 1
    # sorpréndeme: sin archivos avisa; con archivos abre uno distinto cada vez
    from core.api_schema import DownloadList

    opened: list[str] = []
    monkeypatch.setattr(controller, "_open", lambda path, action: opened.append(path))
    files = []
    for name in ("a", "b"):
        video = tmp_path / f"{name}.mp4"
        video.write_bytes(b"x")
        files.append(done(name).model_copy(update={"path": str(video)}))
    keep.pick(DownloadList(items=[done("sin-archivo")], total=1))
    assert opened == []
    page = DownloadList(items=files, total=2)
    keep.pick(page)
    keep.pick(page)
    assert len(opened) == 2 and opened[0] != opened[1]
    window.suggestions.home.surprise_button.click()  # camino real con la API falsa
    qtbot.wait(500)


def test_search_bar_shows_results_in_their_own_shelf(
    app_: App,  # noqa: F811
    qtbot: QtBot,
) -> None:
    window, controller, _ = app_
    suggestions = SuggestionsController(window.suggestions, controller)
    keep = HomeController(window.suggestions, controller, suggestions)
    assert keep.view is window.suggestions
    window.sidebar.select(nav.SUGGESTIONS)
    home_panel = window.suggestions.home
    qtbot.waitUntil(lambda: home_panel.week_row.isVisible(), timeout=5000)
    home_panel.search_field.setText("   ")
    home_panel.search_button.click()  # vacío: no pide nada
    assert not window.suggestions.results.isVisibleTo(window.suggestions)
    home_panel.search_field.setText("  una   frase ")
    home_panel.search_button.click()
    qtbot.waitUntil(
        lambda: (
            strings.UI_SEARCH_STATUS.format(q="una frase")
            in window.suggestions.status.text()
        ),
        timeout=5000,
    )
    qtbot.waitUntil(lambda: home_panel.search_button.isEnabled())
    assert window.suggestions.results.model.rowCount() == 1
    assert window.suggestions.related.model.rowCount() == 0
    assert window.suggestions.results.isVisibleTo(window.suggestions)
    assert [key for key, _ in window.suggestions.results.action_list] == [
        "download",
        "analyze",
        "similar",
        "open",
        "copy",
        "hot",
        "cold",
    ]


def test_videos_in_scans_subfolders_and_skips_hidden_and_other_files(
    tmp_path: Path,
) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / ".parciales").mkdir()
    for name in ("a.mp4", "sub/b.MKV", ".parciales/c.mp4", "nota.txt", "sub/.d.mp4"):
        (tmp_path / name).write_bytes(b"x")
    found = {p.relative_to(tmp_path).as_posix() for p in home.videos_in(str(tmp_path))}
    assert found == {"a.mp4", "sub/b.MKV"}
    assert home.videos_in(str(tmp_path / "no-existe")) == []


def test_surprise_plays_videos_found_in_the_current_download_folder(
    app_: App,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from core.api_schema import DownloadList

    window, controller, _ = app_
    suggestions = SuggestionsController(window.suggestions, controller)
    keep = HomeController(window.suggestions, controller, suggestions)
    assert controller.settings is not None
    folder = tmp_path / "nueva"
    folder.mkdir()
    monkeypatch.setattr(
        controller,
        "settings",
        controller.settings.model_copy(update={"download_dir": str(folder)}),
    )
    opened: list[str] = []
    monkeypatch.setattr(controller, "_open", lambda path, action: opened.append(path))
    empty = DownloadList(items=[], total=0)
    keep.pick(empty)  # carpeta sin videos y sin historial: avisa, no abre
    assert opened == []
    (folder / "mio.mp4").write_bytes(b"x")  # un video que no pasó por la app
    keep.pick(empty)
    assert opened == [str(folder / "mio.mp4")]


def test_empty_downloads_buttons_lead_to_suggestions_and_roulette(
    app_: App,  # noqa: F811
    qtbot: QtBot,
) -> None:
    window, _, _ = app_
    window.sidebar.select(nav.DOWNLOADS)
    window.downloads.open_suggestions.emit()
    assert window.views.currentIndex() == nav.SUGGESTIONS
    window.sidebar.select(nav.DOWNLOADS)
    window.downloads.open_roulette.emit()  # sin sugerencias cargadas: lo dice
    assert window.views.currentIndex() == nav.SUGGESTIONS
    assert strings.UI_ROULETTE_EMPTY in window.suggestions.status.text()


def test_sources_extract_skips_categories_gifs_and_placeholders() -> None:
    from core.suggest import sources

    html = (
        '<a href="/video?c=27" title="Categoría"><img src="https://c.test/cat.jpg"></a>'
        '<a href="/gif/12345" title="Gif"><img src="https://c.test/g.jpg"></a>'
        '<a href="/view_video.php?viewkey=abc123" title="Video Real">'
        '<img src="https://c.test/blank.gif" data-image="https://c.test/real.jpg"></a>'
    )
    found = sources.extract(html, "https://www.pornhub.com/video/search?search=x", "r")
    assert len(found) == 1
    assert found[0].title == "Video Real"
    assert found[0].thumbnail == "https://c.test/real.jpg"
