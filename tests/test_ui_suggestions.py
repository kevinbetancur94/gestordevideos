"""Vista Sugerencias: lista, botón por fila y conexión con la API falsa."""

import pytest
from PySide6.QtWidgets import QApplication, QPushButton
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from core.api_schema import Suggestion, SuggestionKind
from ui import fonts, nav, shell
from ui.suggestions_controller import SuggestionsController
from ui.views.suggestions import SuggestionsView
from ui.widgets.library_delegate import BADGE, META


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


def test_empty_then_filled_into_shelves_and_activation_downloads(
    view: SuggestionsView,
) -> None:
    assert view.empty.isVisible() and not view.shelves_body.isVisible()
    sent = tip(9, SuggestionKind.RECOMMENDED)
    retry = tip(8, SuggestionKind.RETRY)
    view.show_list([tip(1), tip(2), sent, retry], "estado")
    assert view.shelves_body.isVisible() and view.status.text() == "estado"
    assert view.related.model.rowCount() == 2
    assert view.recommended.model.rowCount() == 1 and view.tips.model.rowCount() == 1
    assert not view.recent.isVisibleTo(view)  # sin biblioteca no hay fila
    meta = view.related.model.item(0).data(META)
    assert "Parecido a: Algo" in meta and "1:15" in meta
    assert view.related.model.item(0).text() == "Video 1"
    got: list[str] = []
    view.download.connect(got.append)
    view.related.list.activated.emit(view.related.model.index(1, 0))
    assert got == ["related:2"]
    view.mark_queued("related:2")
    assert view.related.model.item(1).data(BADGE) == strings.UI_SUGGEST_QUEUED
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
    qtbot.waitUntil(
        lambda: window.suggestions.related.model.rowCount() == 2, timeout=5000
    )
    assert strings.UI_SUGGEST_NEVER in window.suggestions.status.text()
    assert window.suggestions.button.isEnabled()
    first = next(iter(link.items))
    shelf = window.suggestions.related
    shelf.list.activated.emit(shelf.model.index(shelf.ids().index(first), 0))
    qtbot.waitUntil(
        lambda: (
            shelf.model.item(shelf.ids().index(first)).data(BADGE)
            == strings.UI_SUGGEST_QUEUED
        ),
        timeout=5000,
    )
    qtbot.waitUntil(lambda: bool(window.model.visible()), timeout=5000)
    window.suggestions.button.click()  # buscar de nuevo
    qtbot.waitUntil(lambda: window.suggestions.button.isEnabled(), timeout=5000)


def test_context_menu_opens_and_copies_the_link(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, _ = app_
    link = SuggestionsController(window.suggestions, controller)
    window.sidebar.select(nav.SUGGESTIONS)
    qtbot.waitUntil(
        lambda: window.suggestions.related.model.rowCount() == 2, timeout=5000
    )
    first = next(iter(link.items))
    shelf = window.suggestions.related
    url = link.items[first].url
    menu = shelf.menu_for(first)
    labels = [a.text() for a in menu.actions()]
    assert labels == [
        strings.UI_MENU_DOWNLOAD,
        strings.UI_ACT_QUALITY,
        strings.UI_ACT_SIMILAR,
        strings.UI_MENU_OPEN,
        strings.UI_MENU_COPY,
        strings.UI_MENU_HOT,
        strings.UI_MENU_COLD,
    ]
    menu.actions()[3].trigger()
    menu.actions()[4].trigger()
    menu.actions()[6].trigger()  # «No me prendió»: la tarjeta sale de la lista
    qtbot.waitUntil(lambda: first not in shelf.ids(), timeout=5000)
    answers = controller.dialogs
    assert answers.links_opened == [url]  # type: ignore[attr-defined]
    assert answers.copied == [url]  # type: ignore[attr-defined]
    assert any(
        t.label.text() == strings.UI_TOAST_LINK_COPIED for t in window.toasts.shown
    )


def test_selecting_a_card_shows_buttons_below_it(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, _ = app_
    link = SuggestionsController(window.suggestions, controller)
    window.sidebar.select(nav.SUGGESTIONS)
    qtbot.waitUntil(
        lambda: window.suggestions.related.model.rowCount() == 2, timeout=5000
    )
    shelf = window.suggestions.related
    assert not shelf.bar.isVisibleTo(shelf)  # sin tarjeta elegida no hay botones
    first = shelf.ids()[0]
    shelf.list.setCurrentIndex(shelf.model.index(0, 0))
    assert shelf.bar.isVisibleTo(shelf) and shelf.selected_id() == first
    assert link.items[first].title in shelf.picked.text()
    buttons = shelf.buttons.findChildren(QPushButton)
    assert [b.text() for b in buttons] == [
        strings.UI_ACT_DOWNLOAD,
        strings.UI_ACT_QUALITY,
        strings.UI_ACT_SIMILAR,
        strings.UI_ACT_WATCH,
        strings.UI_ACT_COPY,
        strings.UI_MENU_HOT,
        strings.UI_MENU_COLD,
    ]
    url = link.items[first].url
    buttons[3].click()  # «Ver en línea»
    buttons[4].click()  # «Copiar enlace»
    answers = controller.dialogs
    assert answers.links_opened == [url]  # type: ignore[attr-defined]
    assert answers.copied == [url]  # type: ignore[attr-defined]
    buttons[6].click()  # «No me prendió»: sale la tarjeta
    qtbot.waitUntil(lambda: first not in shelf.ids(), timeout=5000)
    assert shelf.selected_id() != first


def test_recommended_shelf_has_a_remove_button_that_drops_the_card(
    app_: App,  # noqa: F811
    qtbot: QtBot,
) -> None:
    from core.api_schema import SuggestionKind, SuggestionList

    window, controller, _ = app_
    link = SuggestionsController(window.suggestions, controller)
    window.sidebar.select(nav.SUGGESTIONS)
    qtbot.waitUntil(
        lambda: window.suggestions.related.model.rowCount() == 2, timeout=5000
    )
    sample = next(iter(link.items.values()))
    sent = sample.model_copy(
        update={"id": "recommended:r0", "kind": SuggestionKind.RECOMMENDED}
    )
    link.revealed = True
    link.show(SuggestionList(items=[sample, sent], refreshed_at=None), "x")
    shelf = window.suggestions.recommended
    assert shelf.ids() == ["recommended:r0"]
    shelf.list.setCurrentIndex(shelf.model.index(0, 0))
    buttons = shelf.buttons.findChildren(QPushButton)
    assert buttons[-1].text() == strings.UI_ACT_REMOVE
    assert strings.UI_ACT_REMOVE not in [
        b.text() for b in window.suggestions.related.buttons.findChildren(QPushButton)
    ]  # solo en lo que mandó el principal
    buttons[-1].click()
    qtbot.waitUntil(lambda: shelf.ids() == [], timeout=5000)
    assert not window.suggestions.home.teaser_row.isVisibleTo(window.suggestions)
    assert any(t.label.text() == strings.UI_RECO_REMOVED for t in window.toasts.shown)


def with_thumb(n: int, kind: SuggestionKind = SuggestionKind.RELATED) -> Suggestion:
    return tip(n, kind).model_copy(
        update={"thumbnail_url": f"http://muestra.test/{n}.jpg"}
    )


def test_hero_shows_first_video_with_thumbnail_and_cycles(
    view: SuggestionsView, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("ui.views.suggestions.random.randrange", lambda n: 0)
    assert view.hero.isHidden()  # sin sugerencias no hay portada
    items = [
        tip(0),  # sin miniatura: no sirve para la portada
        with_thumb(1),
        with_thumb(2, SuggestionKind.SEARCH),
        with_thumb(3, SuggestionKind.RECOMMENDED),
    ]
    view.show_list(items, "listo")
    # La búsqueda pesa más que lo enviado y que lo parecido.
    assert view.hero.card is not None and view.hero.card.id == "search:2"
    assert view.hero.isVisible()
    assert "Video 2" in view.hero.title.text()
    seen = []
    for _ in range(3):
        view.hero.next.click()
        assert view.hero.card is not None
        seen.append(view.hero.card.id)
    assert seen == ["recommended:3", "related:1", "search:2"]  # y da la vuelta
    downloads: list[str] = []
    opened: list[str] = []
    view.download.connect(downloads.append)
    view.open_link.connect(opened.append)
    view.hero.get.click()
    view.hero.watch.click()
    assert downloads == ["search:2"] and opened == ["search:2"]
    view.show_list([tip(5)], "sin miniaturas")
    assert view.hero.isHidden()


def test_hero_kicker_follows_the_spicy_tone(view: SuggestionsView) -> None:
    view.show_list([with_thumb(1)], "listo")
    assert view.hero.kicker.text() == strings.UI_HERO_KICKER
    view.set_spicy(True)
    assert view.hero.kicker.text() == strings.UI_HERO_KICKER_SPICY


def test_every_mood_has_its_own_colors_and_icon() -> None:
    from ui import theme
    from ui.widgets.for_you import MOODS

    keys = [key for key, _ in MOODS]
    assert set(keys) == set(theme.MOOD_COLORS) == set(strings.UI_MOOD_ICONS)
    assert len(set(theme.MOOD_COLORS.values())) == len(keys)  # ninguno repetido


def test_hero_does_not_always_start_with_the_same_video(
    view: SuggestionsView, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [with_thumb(n) for n in range(5)]
    starts = set()
    for pick in range(5):
        monkeypatch.setattr(
            "ui.views.suggestions.random.randrange", lambda n, pick=pick: pick % n
        )
        view.show_list(items, "listo")
        assert view.hero.card is not None
        starts.add(view.hero.card.id)
    assert len(starts) == 5


def test_hero_can_be_hidden_and_shown_again(view: SuggestionsView) -> None:
    view.show_list([with_thumb(1)], "listo")
    assert view.hero.isVisible()
    gone: list[bool] = []
    view.hero_hidden.connect(lambda: gone.append(True))
    view.hero.dismiss.click()
    assert view.hero.isHidden() and gone == [True]
    view.show_list([with_thumb(2)], "otra búsqueda")  # sigue oculta
    assert view.hero.isHidden()
    view.set_hero_enabled(True)
    assert view.hero.isVisible()


def test_roulette_picks_a_different_video_each_spin_and_acts_on_it(
    view: SuggestionsView, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ui.widgets import roulette

    monkeypatch.setattr(roulette, "SPIN_TICKS", 0)  # sin la animación de giro
    view.show_list([with_thumb(n) for n in range(4)], "listo")
    view.home.roulette_button.click()
    dialog = view.roulette
    assert dialog.card is not None
    first = dialog.card.id
    got: dict[str, list[str]] = {"download": [], "open": [], "react": []}
    dialog.download.connect(got["download"].append)
    dialog.open_link.connect(got["open"].append)
    dialog.react.connect(lambda id, value: got["react"].append(f"{id}:{value}"))
    for _ in range(6):
        dialog.spin.click()
        assert dialog.card is not None and dialog.card.id != first
        first = dialog.card.id
    dialog.get.click()
    dialog.watch.click()
    dialog.hot.click()
    assert got["download"] == got["open"] == [first]
    assert got["react"] == [f"{first}:hot"]
    dialog.cold.click()  # lo frío sale de la ruleta y gira a otro
    assert first not in [c.id for c in dialog.cards]
    assert dialog.card is not None and dialog.card.id != first
    dialog.close()


def test_roulette_without_suggestions_only_says_so(view: SuggestionsView) -> None:
    view.show_list([tip(0)], "listo")  # sin miniatura: no sirve
    view.home.roulette_button.click()
    assert strings.UI_ROULETTE_EMPTY in view.status.text()


def test_forbidden_mood_is_adult_only_and_stays_general_otherwise() -> None:
    import random

    from core.suggest import moods

    rng = random.Random(3)
    adult = moods.pick("forbidden", ["erotico", "amateur"], True, [], rng)
    assert set(adult) <= set(moods.POOLS["forbidden"]) and adult
    general = moods.pick("forbidden", ["erotico", "amateur"], False, [], rng)
    assert set(general) <= {"misterio"} | set(moods.FALLBACK)


def test_adult_search_toggle_is_only_for_adults_and_travels_with_the_search(
    view: SuggestionsView,
) -> None:
    sent: list[tuple[str, bool]] = []
    view.home.search.connect(lambda text, adult: sent.append((text, adult)))
    view.show()
    picker = view.home.source_picker
    assert picker.findData("a:") == -1  # sin mayoría de edad confirmada
    view.set_spicy(True)
    adult_idx = picker.findData("a:")
    assert adult_idx >= 0 and not view.home.is_adult_selected()  # general de fábrica
    view.home.search_field.setText("algo")
    view.home.search_button.click()
    picker.setCurrentIndex(adult_idx)
    view.home.search_button.click()
    assert sent == [("algo", False), ("algo", True)]
    view.set_spicy(False)  # al perder la confirmación desaparece y vuelve a general
    assert picker.findData("a:") == -1
    assert not view.home.is_adult_selected()


def test_related_and_tips_shelves_can_be_hidden_and_restored(
    view: SuggestionsView,
) -> None:
    view.show_list([with_thumb(1), tip(2, SuggestionKind.RETRY)], "listo")
    assert not view.related.isHidden() and not view.tips.isHidden()
    assert view.related.hide_button is not None and view.tips.hide_button is not None
    hidden: list[str] = []
    view.related_hidden.connect(lambda: hidden.append("related"))
    view.tips_hidden.connect(lambda: hidden.append("tips"))
    view.related.hide_button.click()
    view.tips.hide_button.click()
    assert view.related.isHidden() and view.tips.isHidden()
    assert hidden == ["related", "tips"]
    view.show_list([with_thumb(3), tip(4, SuggestionKind.RETRY)], "otra búsqueda")
    assert view.related.isHidden() and view.tips.isHidden()
    view.set_related_enabled(True)
    view.set_tips_enabled(True)
    assert not view.related.isHidden() and not view.tips.isHidden()


def test_source_picker_and_instant_result_filters(view: SuggestionsView) -> None:
    view.home.set_sources([("JKAnime", False), ("Eporner", True)])
    picker = view.home.source_picker
    assert picker.findData("a:Eporner") == -1
    view.set_spicy(True)
    assert view.home.selected_source() is None
    assert picker.findData("g:youtube") >= 0
    assert picker.findData("g:JKAnime") >= 0
    eporner_idx = picker.findData("a:Eporner")
    assert eporner_idx >= 0
    picker.setCurrentIndex(eporner_idx)
    assert view.home.is_adult_selected() and view.home.selected_source() == "Eporner"
    items = [
        Suggestion(
            id="s1",
            kind=SuggestionKind.SEARCH,
            title="Corto",
            url="https://a.test/1",
            site="a.test",
            thumbnail_url=None,
            duration_s=120.0,
            reason="r",
        ),
        Suggestion(
            id="s2",
            kind=SuggestionKind.SEARCH,
            title="Largo",
            url="https://b.test/2",
            site="b.test",
            thumbnail_url=None,
            duration_s=1800.0,
            reason="r",
        ),
    ]
    view.show_list(items, "listo")
    assert not view.results_filter.isHidden() and not view.filter_site.isHidden()
    assert view.results.ids() == ["s1", "s2"]
    view.filter_sort.setCurrentIndex(view.filter_sort.findData("long"))
    assert view.results.ids() == ["s2", "s1"]
    view.filter_duration.setCurrentIndex(view.filter_duration.findData("short"))
    assert view.results.ids() == ["s1"]
    view.filter_site.setCurrentIndex(view.filter_site.findData("b.test"))
    assert view.results.ids() == [] and not view.filter_empty.isHidden()


def test_quality_similar_actions_and_favorite_searches(view: SuggestionsView) -> None:
    from ui import home

    assert (
        home.query_from_title("Documental de Ciencia Espacial 4K HD Official Video")
        == "documental ciencia espacial"
    )
    view.show_list([with_thumb(1)], "listo")
    got: list[tuple[str, str]] = []
    view.analyze.connect(lambda id: got.append(("analyze", id)))
    view.similar.connect(lambda id: got.append(("similar", id)))
    view.related.chosen.emit("analyze", "related:1")
    view.related.chosen.emit("similar", "related:1")
    assert got == [("analyze", "related:1"), ("similar", "related:1")]

    view.set_spicy(True)
    saved: list[tuple[bool, list[str]]] = []
    ran: list[tuple[str, bool]] = []
    view.home.favorites_changed.connect(lambda a, items: saved.append((a, items)))
    view.home.search.connect(lambda q, a: ran.append((q, a)))
    view.home.search_field.setText("anime 2026")
    view.home.pin_button.click()
    assert saved == [(False, ["anime 2026"])] and not view.home.favs_bar.isHidden()
    picker = view.home.source_picker
    picker.setCurrentIndex(picker.findData("a:"))
    assert view.home.favs_bar.isHidden()
    view.home.search_field.setText("favorita18")
    view.home.pin_button.click()
    assert saved[-1] == (True, ["favorita18"]) and not view.home.favs_bar.isHidden()
    view.home._run_favorite("favorita18")
    assert ran == [("favorita18", True)]


def test_hidden_shelves_and_removed_cards_stay_out_of_roulette_and_hero(
    view: SuggestionsView,
) -> None:
    items = [
        with_thumb(1, SuggestionKind.RELATED),
        with_thumb(2, SuggestionKind.SEARCH),
        with_thumb(3, SuggestionKind.RETRY),
    ]
    view.show_list(items, "listo")
    assert {c.id for c in view._all} == {"related:1", "search:2", "retry:3"}
    view.set_related_enabled(False)
    assert {c.id for c in view._all} == {"search:2", "retry:3"}
    assert {c.id for c in view._pool} == {"search:2"}
    view.set_tips_enabled(False)
    assert {c.id for c in view._all} == {"search:2"}
    view.remove("search:2")
    assert view._all == [] and view._pool == []
    assert view.hero.isHidden()
