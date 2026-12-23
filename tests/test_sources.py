"""Fuentes de búsqueda: extracción de videos de una página, almacén y ánimos."""

import json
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
from api.real import RealBackend
from core.api_schema import (
    Source,
    SourceCheckList,
    SourceList,
    SuggestionKind,
    SuggestionList,
)
from core.suggest import listing
from core.suggest import sources as feeds
from core.suggest.related import Found
from ui import home
from ui.home_controller import HomeController
from ui.suggestions_controller import SuggestionsController


@pytest.fixture(autouse=True)
def _no_real_ytdlp(monkeypatch: pytest.MonkeyPatch) -> None:
    """El respaldo con yt-dlp no sale a la red en las pruebas."""

    def none(self: RealBackend, url: str, reason: str) -> list[Found]:
        raise RuntimeError("sin yt-dlp en las pruebas")

    monkeypatch.setattr(RealBackend, "list_page", none)


PAGE = """
<html><body>
<a href="/" title="Inicio"><img src="/logo.png" alt="logo"></a>
<a href="/categories/accion"><img src="/c.jpg" alt="Acción"></a>
<div class="item">
  <a href="/video/12345/una-escena" title="Una escena larga">
    <img data-src="//cdn.sitio.test/t1.jpg" src="data:image/gif;base64,AAA" alt="x">
    <span class="dur">12:34</span>
  </a>
</div>
<a href="/watch?viewkey=abc">
  <img src="/t2.jpg" alt="Otra escena"><span>1:02:03</span></a>
<a href="/video/12345/una-escena"><img src="/t1b.jpg" alt="Repetida"></a>
<a href="https://otro.test/video/9999/x">
  <img src="/t3.jpg" alt="Ajena"></a>
<a href="/video/777/sin-imagen">solo texto</a>
<a href="/video/888/tercera"><img src="/t4.jpg" alt="Tercera"></a>
</body></html>
"""
BASE = "https://sitio.test/buscar?q=accion"


def test_extract_picks_video_cards_dedupes_and_reads_duration_and_thumb() -> None:
    found = feeds.extract(PAGE, BASE, "ánimo", limit=10)
    assert [f.title for f in found] == [
        "Una escena larga",
        "Otra escena",
        "Tercera",
    ]  # sin logo, categoría, repetida, ajena ni enlaces sin imagen
    first = found[0]
    assert first.url == "https://sitio.test/video/12345/una-escena"
    assert first.thumbnail == "https://cdn.sitio.test/t1.jpg"
    assert first.duration_s == 12 * 60 + 34 and found[1].duration_s == 3723
    assert first.site == "sitio.test" and first.reason == "ánimo"
    assert len(feeds.extract(PAGE, BASE, "x", limit=2)) == 2
    assert feeds.extract("<html>nada</html>", BASE, "x") == []


def test_template_validation_and_url() -> None:
    assert feeds.valid("https://a.test/s?q={q}")
    assert not feeds.valid("https://a.test/s")  # sin {q}
    assert not feeds.valid("ftp://a.test/{q}")
    assert feeds.search_url("https://a.test/s?q={q}", "ciencia ficción") == (
        "https://a.test/s?q=ciencia+ficci%C3%B3n"
    )


def test_store_roundtrip_ignores_invalid_and_damaged(tmp_path: Path) -> None:
    store = feeds.SourceStore(tmp_path / feeds.FILE)
    assert store.read() == []
    saved = store.write(
        [
            Source(name=" Uno ", template="https://a.test/s?q={q}"),
            Source(name="Mala", template="https://a.test/sin"),
            Source(name="", template="https://b.test/{q}", enabled=False),
        ]
    )
    assert [s.name for s in saved] == ["Uno", "b.test"] and not saved[1].enabled
    assert store.read() == saved
    (tmp_path / feeds.FILE).write_text("{roto")
    assert store.read() == []


def test_parse_and_format_sources_lines() -> None:
    text = (
        "Mi sitio | https://a.test/s?q={q}\n# Apagada | https://b.test/{q}\n"
        "https://c.test/{q}\nbasura | nada\n"
    )
    items = home.parse_sources(text)
    assert [(s.name, s.enabled) for s in items] == [
        ("Mi sitio", True),
        ("Apagada", False),
        ("", True),
    ]
    again = home.parse_sources(home.format_sources(items))
    assert again == items


def put_sources(client: TestClient, items: list[dict[str, object]]) -> SourceList:
    response = client.put(f"{V1}/sources", json=items)
    assert response.status_code == 200, response.text
    return SourceList.model_validate(response.json())


def test_mood_merges_source_results_and_survives_a_dead_site(
    parts: tuple[TestClient, FakeSearch, object],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, search, _ = parts
    finish_one(client)
    assert client.get(f"{V1}/sources").json()["items"] == []
    saved = put_sources(
        client,
        [
            {"name": "Viva", "template": "https://sitio.test/buscar?q={q}"},
            {"name": "Caida", "template": "https://caida.test/buscar?q={q}"},
            {"name": "Apagada", "template": "https://off.test/{q}", "enabled": False},
        ],
    )
    assert len(saved.items) == 3 and saved.limit == feeds.MAX_SOURCES
    asked: list[str] = []

    def fake_fetch(self: RealBackend, url: str) -> str:
        asked.append(url)
        if "caida.test" in url:
            raise OSError("sin red")
        return PAGE

    monkeypatch.setattr(RealBackend, "fetch_page", fake_fetch)
    client.put(f"{V1}/tastes", json={"tags": ["accion"], "adult": False})
    answer = SuggestionList.model_validate(client.get(f"{V1}/moods/soft").json())
    assert asked and not any("off.test" in u for u in asked)  # la apagada no se pide
    assert answer.items and answer.items[0].reason.endswith("· Viva")
    assert answer.items[0].title == "Una escena larga"
    from_site = [i for i in answer.items if "· Viva" in i.reason]
    assert from_site and all(i.url.startswith("https://sitio.test/") for i in from_site)
    assert any(i.site == "youtube" for i in answer.items)  # y lo de YouTube también
    assert answer.related_error is None  # una fuente caída no es un error global


def test_mood_reports_when_every_source_fails(
    parts: tuple[TestClient, FakeSearch, object],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, search, _ = parts
    search.results = []  # tampoco hay nada de YouTube
    put_sources(client, [{"name": "X", "template": "https://x.test/{q}"}])

    def boom(self: RealBackend, url: str) -> str:
        raise OSError("sin red")

    monkeypatch.setattr(RealBackend, "fetch_page", boom)
    answer = SuggestionList.model_validate(client.get(f"{V1}/moods/new").json())
    assert answer.items == [] and "fuentes" in (answer.related_error or "")


def test_sources_dialog_flow_saves_what_was_typed(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, dialogs = app_
    suggestions = SuggestionsController(window.suggestions, controller)
    keep = HomeController(window.suggestions, controller, suggestions)
    dialogs.sources_answer = "Mi sitio | https://a.test/s?q={q}\nbasura"
    window.settings.sources_button.click()
    qtbot.waitUntil(lambda: len(dialogs.sources_asked) == 1, timeout=5000)
    assert dialogs.sources_asked[0] == ""
    qtbot.waitUntil(  # el guardado responde con un aviso
        lambda: any("1" in t.label.text() for t in window.toasts.shown), timeout=5000
    )
    window.settings.sources_button.click()
    qtbot.waitUntil(lambda: len(dialogs.sources_asked) == 2, timeout=5000)
    assert "Mi sitio | https://a.test/s?q={q}" in dialogs.sources_asked[1]
    dialogs.sources_answer = None  # cancelar no cambia nada
    qtbot.wait(300)
    assert keep.main is controller


def test_extract_accepts_out_redirect_links_and_search_url_uses_plus() -> None:
    page = """
    <a href="/categorias"><img src="/c.jpg" alt="Categorías"></a>
    <a href="/out/n/abc123"><img src="/t.jpg" alt="Escena"><span>5:00</span></a>
    """
    found = feeds.extract(page, "https://porn.test/search?q=x", "motivo")
    assert [f.url for f in found] == ["https://porn.test/out/n/abc123"]
    assert feeds.search_url("https://spankbang.test/s/{q}/", "a b") == (
        "https://spankbang.test/s/a+b/"
    )


def test_check_reports_ok_empty_and_broken_sources(
    parts: tuple[TestClient, FakeSearch, object],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _, _ = parts
    put_sources(
        client,
        [
            {"name": "Viva", "template": "https://sitio.test/buscar?q={q}"},
            {"name": "Muro", "template": "https://muro.test/buscar?q={q}"},
            {"name": "Vacia", "template": "https://vacia.test/buscar?q={q}"},
            {"name": "Caida", "template": "https://caida.test/buscar?q={q}"},
            {"name": "Apagada", "template": "https://off.test/{q}", "enabled": False},
        ],
    )

    def fake_fetch(self: RealBackend, url: str) -> str:
        if "caida.test" in url:
            raise OSError("no se encontró el servidor")
        if "muro.test" in url:
            return "<html></html>"
        if "vacia.test" in url:
            return "<html><body>" + "texto " * 600 + "</body></html>"
        return PAGE

    monkeypatch.setattr(RealBackend, "fetch_page", fake_fetch)
    monkeypatch.setattr(RealBackend, "probe_download", lambda self, url: None)
    response = client.post(f"{V1}/sources/check")
    assert response.status_code == 200, response.text
    checks = {c.name: c for c in SourceCheckList.model_validate(response.json()).items}
    assert set(checks) == {"Viva", "Muro", "Vacia", "Caida"}  # la apagada no se prueba
    assert checks["Viva"].status == "ok" and checks["Viva"].count == 3
    assert checks["Muro"].status == "empty" and "casi vacía" in (
        checks["Muro"].detail or ""
    )
    assert checks["Vacia"].status == "empty" and "ningún video" in (
        checks["Vacia"].detail or ""
    )
    assert checks["Caida"].status == "error" and "servidor" in (
        checks["Caida"].detail or ""
    )


def test_report_lists_working_sources_first() -> None:
    from core.api_schema import SourceCheck

    text = home.format_report(
        [
            SourceCheck(
                name="Mala", template="https://m.test/{q}", status="error", detail="x"
            ),
            SourceCheck(
                name="Poca", template="https://p.test/{q}", status="ok", count=1
            ),
            SourceCheck(
                name="Buena", template="https://b.test/{q}", status="ok", count=5
            ),
        ]
    )
    lines = text.splitlines()
    assert lines[0].startswith("✔ Buena") and lines[1].startswith("✔ Poca")
    assert lines[2].startswith("✖ Mala")


def test_check_button_reports_and_can_disable_the_ones_that_failed(
    app_: App,  # noqa: F811
    qtbot: QtBot,
) -> None:
    window, controller, dialogs = app_
    suggestions = SuggestionsController(window.suggestions, controller)
    keep = HomeController(window.suggestions, controller, suggestions)
    dialogs.sources_answer = "Una | https://a.test/s?q={q}"
    window.settings.sources_button.click()
    qtbot.waitUntil(lambda: len(dialogs.sources_asked) == 1, timeout=5000)
    qtbot.waitUntil(
        lambda: any("1" in t.label.text() for t in window.toasts.shown), timeout=5000
    )
    window.settings.check_sources_button.click()
    qtbot.waitUntil(lambda: len(dialogs.reports) == 1, timeout=5000)
    assert dialogs.reports[0].startswith("✔ Una")
    assert dialogs.disable_asked == []  # todo sirvió: no se pregunta
    assert keep.main is controller


# Un sitio habitual: la imagen y el título son dos enlaces al mismo video.
SPLIT = """
<html><head><title>Resultados</title></head><body>
<div class="thumb-block">
  <div class="thumb"><a href="/video-ab12/escena_larga">
    <img data-src="https://cdn.sitio.test/a.jpg"></a></div>
  <div class="thumb-under"><p>
    <a href="/video-ab12/escena_larga" title="Escena larga completa">
    Escena larga</a></p><span class="duration">12:34</span>
    <a href="/video-ab12/escena_larga">12:34</a></div>
</div>
</body></html>
"""
LD = """
<html><head><title>Lista</title>
<script type="application/ld+json">
{"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
  {"@type": "VideoObject", "name": "Desde JSON", "url": "/watch/9981",
   "thumbnailUrl": ["/img/9981.jpg"], "duration": "PT3M5S"},
  {"@type": "VideoObject", "name": "Ajeno", "url": "https://otro.test/watch/1",
   "thumbnailUrl": "https://otro.test/1.jpg"}
]}
</script></head><body><p>lista cargada con script</p></body></html>
"""


def test_title_and_image_in_separate_links_are_joined() -> None:
    found = feeds.extract(SPLIT, BASE, "x")
    assert [f.title for f in found] == ["Escena larga completa"]  # no «12:34»
    assert found[0].thumbnail == "https://cdn.sitio.test/a.jpg"
    assert found[0].duration_s == 12 * 60 + 34


def test_json_ld_videos_are_used_when_the_html_has_no_cards() -> None:
    found = feeds.extract(LD, BASE, "x")
    assert [f.title for f in found] == ["Desde JSON"]  # el de otro sitio no
    assert found[0].url == "https://sitio.test/watch/9981"
    assert found[0].thumbnail == "https://sitio.test/img/9981.jpg"
    assert found[0].duration_s == 185


def test_page_diagnostics_name_gates_and_count_links() -> None:
    wall = "<html><head><title>Just a moment...</title></head><body></body></html>"
    assert feeds.looks_gated(wall) and not feeds.looks_gated(SPLIT)
    assert feeds.page_title(SPLIT) == "Resultados"
    assert feeds.page_stats(PAGE, BASE) == (8, 7)


def test_empty_page_is_saved_for_review_and_says_where(
    parts: tuple[TestClient, FakeSearch, object],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _, _ = parts
    put_sources(client, [{"name": "Rara / X", "template": "https://rara.test/{q}"}])
    page = (
        "<html><head><title>Hola</title></head><body>" + "x " * 2000 + "</body></html>"
    )
    monkeypatch.setattr(RealBackend, "fetch_page", lambda self, url: page)
    check = SourceCheckList.model_validate(client.post(f"{V1}/sources/check").json())
    detail = check.items[0].detail or ""
    assert check.items[0].status == "empty" and "«Hola»" in detail
    saved = Path(detail.rsplit(" en ", 1)[1])
    assert saved.is_file() and saved.name == "Rara_X.html"
    assert "<title>Hola</title>" in saved.read_text(encoding="utf-8")


LISTING = json.dumps(
    {
        "_type": "playlist",
        "entries": [
            {
                "title": "Uno",
                "url": "https://sitio.test/v/1",
                "thumbnail": "https://sitio.test/1.jpg",
                "duration": 61,
            },
            {"title": "Repetido", "url": "https://sitio.test/v/1"},
            {"title": "Sin enlace"},
            {"title": "Dos", "webpage_url": "https://sitio.test/v/2"},
        ],
    }
)


def test_listing_parses_what_ytdlp_returns() -> None:
    found = listing.parse_listing(LISTING, "https://www.sitio.test/s?q=x", "r", 5)
    assert [f.title for f in found] == ["Uno", "Dos"]
    assert found[0].duration_s == 61 and found[0].site == "sitio.test"
    assert listing.parse_listing("no es json", "https://a.test/", "r", 5) == []
    assert listing.parse_listing('{"id": "solo"}', "https://a.test/", "r", 5) == []
    assert listing.walled(OSError("HTTP Error 403: Forbidden"))
    assert not listing.walled(OSError("ConnectError"))


def test_mood_and_check_fall_back_to_ytdlp_when_html_is_not_enough(
    parts: tuple[TestClient, FakeSearch, object],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, search, _ = parts
    search.results = []
    put_sources(
        client,
        [
            {"name": "Vacia", "template": "https://vacia.test/{q}"},
            {"name": "Muro", "template": "https://muro.test/{q}"},
        ],
    )

    def fetch(self: RealBackend, url: str) -> str:
        if "muro.test" in url:
            raise OSError("HTTP 403")
        return "<html><body>cargado con script</body></html>"

    def listed(self: RealBackend, url: str, reason: str) -> list[Found]:
        host = "vacia" if "vacia.test" in url else "muro"
        return [
            Found(f"De {host}", f"https://{host}.test/v/1", host, None, None, reason)
        ]

    monkeypatch.setattr(RealBackend, "fetch_page", fetch)
    monkeypatch.setattr(RealBackend, "list_page", listed)
    monkeypatch.setattr(RealBackend, "probe_download", lambda self, url: None)
    checks = {
        c.name: c
        for c in SourceCheckList.model_validate(
            client.post(f"{V1}/sources/check").json()
        ).items
    }
    assert all(c.status == "ok" and c.count == 1 for c in checks.values())
    assert "yt-dlp" in (checks["Muro"].detail or "")
    client.put(f"{V1}/tastes", json={"tags": ["accion"], "adult": False})
    answer = SuggestionList.model_validate(client.get(f"{V1}/moods/soft").json())
    assert {i.title for i in answer.items} >= {"De vacia", "De muro"}
    assert answer.related_error is None


def test_check_marks_source_as_error_when_ytdlp_cannot_download(
    parts: tuple[TestClient, FakeSearch, object],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _, _ = parts
    put_sources(client, [{"name": "SoloBusca", "template": "https://sitio.test/{q}"}])
    monkeypatch.setattr(RealBackend, "fetch_page", lambda self, url: PAGE)
    monkeypatch.setattr(
        RealBackend, "probe_download", lambda self, url: "Unsupported URL"
    )
    check = SourceCheckList.model_validate(client.post(f"{V1}/sources/check").json())
    assert check.items[0].status == "error"
    assert check.items[0].count == 3
    detail = check.items[0].detail or ""
    assert "no puede descargarlos" in detail and "Unsupported URL" in detail


def test_search_keeps_adult_and_general_sources_apart(
    parts: tuple[TestClient, FakeSearch, object],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, search, _ = parts
    finish_one(client)
    put_sources(
        client,
        [
            {"name": "Peli", "template": "https://cine.test/b?q={q}"},
            {"name": "Hot", "template": "https://hot.test/b?q={q}", "adult": True},
            # sin marcar, pero el dominio lo delata: se marca solo
            {"name": "XV", "template": "https://www.xvideos.com/?k={q}"},
        ],
    )
    assert [s["adult"] for s in client.get(f"{V1}/sources").json()["items"]] == [
        False,
        True,
        True,
    ]
    asked: list[str] = []

    def fake_fetch(self: RealBackend, url: str) -> str:
        asked.append(url)
        return PAGE

    monkeypatch.setattr(RealBackend, "fetch_page", fake_fetch)

    def ask(adult: bool) -> SuggestionList:
        asked.clear()
        reply = client.get(f"{V1}/search", params={"q": "una  frase", "adult": adult})
        return SuggestionList.model_validate(reply.json())

    client.put(f"{V1}/tastes", json={"tags": [], "adult": False})
    plain = ask(False)  # sin mayoría de edad: solo las generales y YouTube
    assert asked == ["https://cine.test/b?q=una+frase"]
    assert all(i.kind is SuggestionKind.SEARCH for i in plain.items)
    assert search.calls and search.calls[-1] == ["una frase"]
    calls = len(search.calls)
    ask(True)  # pedir +18 sin tenerlo confirmado no cambia nada
    assert asked == ["https://cine.test/b?q=una+frase"]
    assert len(search.calls) == calls + 1

    client.put(f"{V1}/tastes", json={"tags": [], "adult": True})
    assert ask(False).items  # sin pedir +18: nunca toca un sitio de adultos
    assert asked == ["https://cine.test/b?q=una+frase"]
    calls = len(search.calls)
    explicit = ask(True)  # con +18: solo esas fuentes, y YouTube no se consulta
    assert sorted(asked) == [
        "https://hot.test/b?q=una+frase",
        "https://www.xvideos.com/?k=una+frase",
    ]
    assert len(search.calls) == calls
    assert explicit.items and explicit.items[0].reason.startswith(
        "Tu búsqueda: una frase"
    )
    put_sources(client, [{"name": "Peli", "template": "https://cine.test/b?q={q}"}])
    nothing = ask(True)
    assert nothing.related_error == strings.UI_SEARCH_NO_ADULT_SOURCES
    assert asked == []
    assert client.get(f"{V1}/search", params={"q": ""}).status_code == 422


def test_only_forbidden_mood_asks_adult_sources_and_only_them(
    parts: tuple[TestClient, FakeSearch, object],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, search, _ = parts
    finish_one(client)
    put_sources(
        client,
        [
            {"name": "Peli", "template": "https://cine.test/b?q={q}"},
            {"name": "Hot", "template": "https://hot.test/b?q={q}", "adult": True},
        ],
    )
    asked: list[str] = []

    def fake_fetch(self: RealBackend, url: str) -> str:
        asked.append(url)
        return PAGE

    monkeypatch.setattr(RealBackend, "fetch_page", fake_fetch)
    client.put(f"{V1}/tastes", json={"tags": ["porno", "comedia"], "adult": True})
    for name in ("soft", "intense", "wild", "direct", "laugh", "new", "night"):
        asked.clear()
        client.get(f"{V1}/moods/{name}")
        assert asked and all("cine.test" in u for u in asked), name
    asked.clear()
    calls = len(search.calls)
    explicit = SuggestionList.model_validate(client.get(f"{V1}/moods/forbidden").json())
    assert asked and all("hot.test" in u for u in asked)
    assert len(search.calls) == calls  # y YouTube no se consulta con lo explícito
    assert explicit.items and explicit.related_error is None
    client.put(f"{V1}/tastes", json={"tags": ["porno"], "adult": False})
    asked.clear()
    client.get(f"{V1}/moods/forbidden")  # sin mayoría de edad: nada +18
    assert asked and all("cine.test" in u for u in asked)
    client.put(f"{V1}/tastes", json={"tags": ["porno"], "adult": True})
    put_sources(client, [{"name": "Peli", "template": "https://cine.test/b?q={q}"}])
    empty = SuggestionList.model_validate(client.get(f"{V1}/moods/forbidden").json())
    assert empty.related_error == strings.UI_SEARCH_NO_ADULT_SOURCES


def test_adult_flag_round_trips_in_the_sources_text_and_old_files_are_marked(
    tmp_path: Path,
) -> None:
    text = (
        "Cine | https://cine.test/{q}\nHot | https://hot.test/{q} | +18\n"
        "# Apagada | https://off.test/{q} | 18+\nhttps://www.pornhub.com/s?q={q}\n"
    )
    items = home.parse_sources(text)
    assert [s.adult for s in items] == [False, True, True, False]
    assert home.format_sources(items).splitlines()[1].endswith(" | +18")
    assert home.parse_sources(home.format_sources(items)) == items
    store = feeds.SourceStore(tmp_path / feeds.FILE)
    saved = store.write(items)
    assert [s.adult for s in saved] == [False, True, True, True]  # pornhub: por dominio
    (tmp_path / feeds.FILE).write_text(  # archivo de antes: sin la clave «adult»
        json.dumps(
            {
                "items": [
                    {"name": "XV", "template": "https://www.xvideos.com/?k={q}"},
                    {"name": "Cine", "template": "https://cine.test/{q}"},
                ]
            }
        )
    )
    assert [s.adult for s in store.read()] == [True, False]
    assert not feeds.looks_adult("https://essex.example/{q}")


def test_extract_reads_background_thumbnails_and_check_word_varies() -> None:
    html = """
    <div class="card">
      <a href="/amatsuki/">
        <div class="pic" data-setbg="https://cdn.test/a.jpg"></div>
      </a>
      <h5><a href="/amatsuki/">Amatsuki</a></h5>
      <a href="/naruto/">
        <div style="background-image: url('https://cdn.test/b.jpg')"></div>
        <span>Naruto</span>
      </a>
    </div>
    """
    found = feeds.extract(html, "https://anime.test/buscar/love", "r")
    assert [f.title for f in found] == ["Amatsuki", "Naruto"]
    assert [f.thumbnail for f in found] == [
        "https://cdn.test/a.jpg",
        "https://cdn.test/b.jpg",
    ]
    general = Source(name="Anime", template="https://anime.test/{q}", adult=False)
    adult = Source(name="Hot", template="https://hot.test/{q}", adult=True)
    assert feeds.check_word(general) == feeds.CHECK_WORD_GENERAL
    assert feeds.check_word(adult) == feeds.CHECK_WORD
    assert listing.walled(OSError("HTTP 410"))
    parsed = home.parse_sources("Uno | https://a.test/{q} | Adulto")
    assert parsed and parsed[0].adult is True


def test_search_can_target_single_source_or_youtube_and_respects_budget(
    parts: tuple[TestClient, FakeSearch, object],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    client, search, _ = parts
    finish_one(client)
    put_sources(
        client,
        [
            {"name": "Cine", "template": "https://cine.test/b?q={q}"},
            {"name": "HotA", "template": "https://hota.test/b?q={q}", "adult": True},
            {"name": "HotB", "template": "https://hotb.test/b?q={q}", "adult": True},
        ],
    )
    client.put(f"{V1}/tastes", json={"tags": ["accion"], "adult": True})
    asked: list[str] = []

    def fake_fetch(self: RealBackend, url: str) -> str:
        asked.append(url)
        if "hotb.test" in url:
            time.sleep(1.5)
        return '<a href="/video/1" title="Clip"><img src="/1.jpg"><span>Clip</span></a>'

    monkeypatch.setattr(RealBackend, "fetch_page", fake_fetch)
    monkeypatch.setattr("api.real_home.SOURCE_BUDGET_S", 0.3)

    # Solo YouTube: no toca ninguna fuente HTML
    asked.clear()
    yt = SuggestionList.model_validate(
        client.get(f"{V1}/search?q=matrix&source=youtube").json()
    )
    assert not asked and yt.items

    # Una fuente +18 concreta: solo consulta HotA
    asked.clear()
    one = SuggestionList.model_validate(
        client.get(f"{V1}/search?q=algo&adult=true&source=HotA").json()
    )
    assert len(asked) == 1 and "hota.test" in asked[0] and one.items

    # Presupuesto global: HotB tarda 1.5s, pero HotA responde y no bloquea
    asked.clear()
    started = time.monotonic()
    fast = SuggestionList.model_validate(
        client.get(f"{V1}/search?q=algo&adult=true").json()
    )
    assert time.monotonic() - started < 1.2
    assert any("hota.test" in i.url for i in fast.items)


def test_visual_sources_dialog_edits_adds_and_switches_to_text(
    qtbot: QtBot,
) -> None:
    from ui.widgets.sources_dialog import SourcesDialog

    dialog = SourcesDialog(
        "Cine | https://cine.test/{q}\n# Apagada | https://hot.test/{q} | +18\n"
    )
    qtbot.addWidget(dialog)
    dialog.url_input.setText("no-es-url")
    dialog.add_button.click()
    assert not dialog.error_label.isHidden()
    dialog.name_input.setText("Nueva")
    dialog.url_input.setText("https://nueva.test/s?q={q}")
    dialog.adult_input.setChecked(True)
    dialog.add_button.click()
    assert dialog.error_label.isHidden()
    assert len(dialog._items) == 3 and dialog._items[2].adult is True
    dialog._set_enabled(0, False)
    dialog.mode_button.click()  # pasa a texto
    assert "# Cine | https://cine.test/{q}" in dialog.result_text()
    assert "Nueva | https://nueva.test/s?q={q} | +18" in dialog.result_text()
    dialog.mode_button.click()  # vuelve a lista visual
    dialog._remove(1)
    assert len(home.parse_sources(dialog.result_text())) == 2
