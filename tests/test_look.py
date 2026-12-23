"""Apariencia: colores de acento, transiciones y fila «reciente» del catálogo."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from ui import nav, palettes, shell, theme, transitions
from ui.home_controller import HomeController
from ui.suggestions_controller import SuggestionsController


@pytest.fixture(autouse=True)
def _restore_theme() -> object:
    yield
    palettes.apply(palettes.DEFAULT)


def test_every_accent_applies_and_unknown_falls_back() -> None:
    from test_ui import contrast

    for key, expected in theme.THEMES.items():
        assert palettes.apply(key) == key
        active = theme.active
        assert active == expected
        for background in (active.bg_base, active.bg_surface, active.bg_elevated):
            assert contrast(active.text_primary, background) >= 4.5
            assert contrast(active.text_secondary, background) >= 4.5
            assert contrast(active.text_muted, background) >= 3.0
        assert contrast(active.accent, active.bg_surface) >= 4.5
        assert contrast(active.on_accent, active.accent) >= 3.0
    assert palettes.apply("no-existe") == palettes.DEFAULT
    assert set(palettes.ACCENTS) == set(strings.UI_ACCENT_NAMES)


def test_choice_is_remembered_between_runs(
    qtbot: QtBot,
    config: object,  # noqa: F811
    qapp: object,
    tmp_path: Path,
) -> None:
    from ui import fonts

    fonts.load()
    shell.setup(qapp)  # type: ignore[arg-type]
    store = QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat)
    window = shell.Shell(store)
    qtbot.addWidget(window)
    assert window.settings.accent.currentData() == "rosa"
    window.settings.accent.setCurrentIndex(window.settings.accent.findData("vino"))
    assert theme.active.accent == palettes.ACCENTS["vino"][0]
    assert palettes.saved(store) == "vino"
    again = shell.Shell(QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(again)
    assert again.settings.accent.currentData() == "vino"
    assert theme.active.accent == palettes.ACCENTS["vino"][0]


def test_fade_adds_then_removes_the_effect(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transitions, "enabled", True)
    widget = QWidget()
    qtbot.addWidget(widget)
    widget.show()
    transitions.fade_in(widget, ms=30)
    assert widget.graphicsEffect() is not None
    qtbot.waitUntil(lambda: widget.graphicsEffect() is None, timeout=3000)
    transitions.fade_in(widget, ms=200)  # dos seguidos: el segundo reemplaza al primero
    transitions.fade_in(widget, ms=30)
    qtbot.waitUntil(lambda: widget.graphicsEffect() is None, timeout=3000)
    monkeypatch.setattr(transitions, "enabled", False)
    transitions.fade_in(widget, ms=30)
    assert widget.graphicsEffect() is None
    transitions.fade_in(None)  # sin widget no hace nada


def test_recent_row_lists_the_library_and_plays_a_card(
    app_: App,  # noqa: F811
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, controller, _ = app_
    suggestions = SuggestionsController(window.suggestions, controller)
    keep = HomeController(window.suggestions, controller, suggestions)
    opened: list[str | None] = []
    monkeypatch.setattr(controller, "_open", lambda path, action: opened.append(path))
    window.sidebar.select(nav.SUGGESTIONS)

    # la API falsa termina sola una descarga; se vuelve a pedir hasta que aparezca
    def filled() -> bool:
        if window.suggestions.recent.model.rowCount() == 0:
            window.sidebar.select(nav.DOWNLOADS)
            window.sidebar.select(nav.SUGGESTIONS)
        return window.suggestions.recent.model.rowCount() > 0

    qtbot.waitUntil(filled, timeout=30000)
    shelf = window.suggestions.recent
    assert shelf.isVisibleTo(window.suggestions)
    shelf.list.activated.emit(shelf.model.index(0, 0))
    assert len(opened) == 1 and keep.main is controller


def test_spicy_tone_only_when_asked(qtbot: QtBot) -> None:
    from ui import fonts, home
    from ui.views.suggestions import SuggestionsView

    fonts.load()
    view = SuggestionsView()
    qtbot.addWidget(view)
    neutral = view.recommended.heading.text()
    greeting = view.home.greeting.text()
    view.set_spicy(True)
    assert view.recommended.heading.text() == strings.UI_SPICY_SHELF_RECOMMENDED
    assert view.home.reveal_button.text() == strings.UI_SPICY_REVEAL
    assert home.greeting(23, True) == strings.UI_SPICY_GREET_EVENING
    view.set_spicy(False)
    assert view.recommended.heading.text() == neutral
    assert view.home.greeting.text() == greeting
