"""Vista Sugerencias: lista, botón por fila y conexión con la API falsa."""

import pytest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from core.api_schema import Suggestion, SuggestionKind
from ui import fonts, nav, shell
from ui.suggestions_controller import SuggestionsController
from ui.views.suggestions import SuggestionsView


def tip(n: int, kind: SuggestionKind = SuggestionKind.RELATED) -> Suggestion:
    return Suggestion(
        id=f"{kind.value}:{n}",
        kind=kind,
        title=f"Video {n}",
        url=f"https://fake.test/normal/s{n}",
        site="fake",
        thumbnail_url=None,
        duration_s=75.0,
        reason="Parecido a: Algo",
    )


@pytest.fixture
def view(qapp: QApplication, qtbot: QtBot) -> SuggestionsView:
    fonts.load()
    shell.setup(qapp)
    widget = SuggestionsView()
    qtbot.addWidget(widget)
    widget.resize(900, 600)
    widget.show()
    return widget


def test_empty_then_filled_with_a_button_per_row(view: SuggestionsView) -> None:
    assert view.empty.isVisible() and not view.table.isVisible()
    view.show_list([tip(1), tip(2)], "estado")
    assert view.table.isVisible() and view.model.rowCount() == 2
    assert view.status.text() == "estado"
    text = view.model.item(0, 1).text()
    assert "Video 1" in text and "Parecido a: Algo" in text and "1:15" in text
    got: list[str] = []
    view.download.connect(got.append)
    view.buttons["related:2"].click()
    assert got == ["related:2"]
    view.mark_queued("related:2")
    assert not view.buttons["related:2"].isEnabled()
    assert view.buttons["related:2"].text() == strings.UI_SUGGEST_QUEUED
    view.show_list([], "")
    assert view.empty.isVisible()


def test_busy_disables_refresh(view: SuggestionsView) -> None:
    view.set_busy(True)
    assert not view.button.isEnabled() and view.status.text() == strings.UI_SUGGEST_BUSY
    view.set_busy(False)
    assert view.button.isEnabled()


def test_controller_loads_on_enter_and_downloads(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, _ = app_
    link = SuggestionsController(window.suggestions, controller)
    window.sidebar.select(nav.SUGGESTIONS)
    qtbot.waitUntil(lambda: window.suggestions.model.rowCount() == 2, timeout=5000)
    assert strings.UI_SUGGEST_NEVER in window.suggestions.status.text()
    assert window.suggestions.button.isEnabled()
    first = next(iter(link.items))
    window.suggestions.buttons[first].click()
    qtbot.waitUntil(
        lambda: not window.suggestions.buttons[first].isEnabled(), timeout=5000
    )
    qtbot.waitUntil(lambda: bool(window.model.visible()), timeout=5000)
    window.suggestions.button.click()  # buscar de nuevo
    qtbot.waitUntil(lambda: window.suggestions.button.isEnabled(), timeout=5000)
