"""Biblioteca: etiquetas (almacén y API) y vista."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pytestqt.qtbot import QtBot
from test_api import V1
from test_queue import clip  # noqa: F401  (fixture: video de prueba)
from test_suggest import download, parts  # noqa: F401  (fixture: API real y cliente)
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from core import tags
from core.contracts import JobState
from core.tags import TagStore
from ui import nav
from ui.library_controller import LibraryController
from ui.views.library import LibraryView


def test_clean_normalizes_and_limits() -> None:
    assert tags.clean([" #Rock ", "rock", "  Mi   lista ", "", "x" * 40]) == [
        "rock",
        "mi lista",
        "x" * tags.MAX_LEN,
    ]
    assert len(tags.clean([str(n) for n in range(20)])) == tags.MAX_TAGS


def test_store_roundtrip_survives_damage_and_forgets(tmp_path: Path) -> None:
    store = TagStore(tmp_path / "t.json")
    assert store.all() == {}
    assert store.set("a", ["Uno", "dos"]) == ["uno", "dos"]
    store.set("b", ["tres"])
    assert TagStore(tmp_path / "t.json").all() == {"a": ["uno", "dos"], "b": ["tres"]}
    store.forget("a")
    assert store.all() == {"b": ["tres"]}
    (tmp_path / "t.json").write_text("[1, 2")  # dañado
    assert store.all() == {}
    (tmp_path / "t.json").write_text('{"a": "no-lista", "b": ["Ok", 3]}')
    assert store.all() == {"b": ["ok"]}


def test_tags_endpoints_and_cleanup_on_delete(parts) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    from test_suggest import finish_one

    client: TestClient = parts[0]
    finish_one(client)
    job = client.get(f"{V1}/history").json()["items"][0]["id"]
    put = client.put(f"{V1}/tags/{job}", json={"tags": ["Música", "música", " #Rock"]})
    assert put.status_code == 200 and put.json() == {"tags": ["música", "rock"]}
    assert client.get(f"{V1}/tags").json() == {"tags": {job: ["música", "rock"]}}
    assert client.put(f"{V1}/tags/no-existe", json={"tags": ["x"]}).status_code == 404
    client.put(f"{V1}/tags/{job}", json={"tags": []})
    assert client.get(f"{V1}/tags").json() == {"tags": {}}
    client.put(f"{V1}/tags/{job}", json={"tags": ["otra"]})
    # Quitarla del historial deja el video (y sus etiquetas) en la biblioteca.
    assert client.delete(f"{V1}/history/{job}").status_code == 204
    assert client.get(f"{V1}/tags").json() == {"tags": {job: ["otra"]}}
    assert client.delete(f"{V1}/history/{job}?delete_file=true").status_code == 204
    assert client.get(f"{V1}/tags").json() == {"tags": {}}


def make_view(qtbot: QtBot, tmp_path: Path) -> LibraryView:
    view = LibraryView()
    qtbot.addWidget(view)
    view.resize(1000, 600)
    view.show()
    video = tmp_path / "v.mp4"
    video.write_text("x")
    items = [
        download(
            "1",
            "https://youtube.com/1",
            JobState.COMPLETED,
            "Gatos graciosos",
            str(video),
        ),
        download(
            "2", "https://vimeo.com/2", JobState.COMPLETED, "Receta de pan", str(video)
        ),
        download(
            "3",
            "https://youtube.com/3",
            JobState.COMPLETED,
            "Borrado",
            str(tmp_path / "no.mp4"),
        ),
    ]
    items[1] = items[1].model_copy(update={"site": "vimeo"})
    view.set_items(items, {"1": ["mascotas", "humor"], "2": ["cocina"]})
    return view


def test_filters_by_text_site_and_tag(qtbot: QtBot, tmp_path: Path) -> None:
    view = make_view(qtbot, tmp_path)
    assert view.model.rowCount() == 3
    assert view.count.text() == strings.UI_LIB_COUNT.format(shown=3, total=3)
    view.search.setText("pan")
    assert view.model.rowCount() == 1
    view.search.setText("vimeo")  # por sitio
    assert view.model.rowCount() == 1
    view.search.setText("humor")  # por etiqueta
    assert view.model.rowCount() == 1
    view.search.clear()
    view.chips.tag_buttons["cocina"].click()
    assert view.model.rowCount() == 1
    assert view.model.item(0).text() == "Receta de pan"
    view.search.setText("zzz")
    assert view.model.rowCount() == 0 and view.empty.isVisible()


def test_missing_file_is_marked_and_actions_emit(qtbot: QtBot, tmp_path: Path) -> None:
    from ui.widgets.library_delegate import META, MISSING

    view = make_view(qtbot, tmp_path)
    assert view.model.item(2).data(MISSING) is True
    assert view.model.item(2).data(META) == strings.UI_LIB_MISSING
    assert view.model.item(0).data(MISSING) is False
    got: list[str] = []
    view.play.connect(got.append)
    view.list.setCurrentIndex(view.model.index(0, 0))
    view._play(view.model.index(0, 0))
    assert got == ["1"]
    view.set_tags("1", [])  # quitar etiquetas actualiza el filtro
    assert "humor" not in view.chips.tag_buttons


def test_controller_loads_completed_and_edits_tags(
    app_: App,  # noqa: F811
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, controller, dialogs = app_
    keep = LibraryController(window.library, controller)  # sin referencia se descarta
    window.sidebar.select(nav.LIBRARY)

    def loaded() -> bool:
        if (
            not window.library.items
        ):  # la API falsa termina «normal» a los pocos segundos
            keep.load()
        return bool(window.library.items)

    qtbot.waitUntil(loaded, timeout=30000)
    assert all(d.state is JobState.COMPLETED for d in window.library.items)
    first = window.library.items[0].id
    dialogs.tags_answer = ["Prueba", "otra"]
    window.library.edit_tags.emit(first)
    qtbot.waitUntil(
        lambda: window.library.tags.get(first) == ["prueba", "otra"], timeout=5000
    )
    assert dialogs.tags_asked == [[]]
    window.library.open_link.emit(first)
    window.library.copy_link.emit(first)
    url = window.library.items[0].url
    assert dialogs.links_opened == [url] and dialogs.copied == [url]
    sent: list[str] = []
    monkeypatch.setattr(
        controller.client,
        "set_reaction",
        lambda req, ok, err=None: sent.append(req.value),
    )
    window.library.react.emit(first, "hot")
    assert sent == ["hot"]
    assert keep.view is window.library


def test_own_downloads_carry_the_pc_name_when_main_and_stay_in_the_library(
    parts: tuple[TestClient, object, object],  # noqa: F811
    tmp_path: Path,
) -> None:
    from test_suggest import finish_one

    from core.sync import share

    client: TestClient = parts[0]
    finish_one(client)
    settings = client.get(f"{V1}/settings").json()
    settings.update(sync_dir=str(tmp_path / "sync"), sync_main=True, device_name="")
    (tmp_path / "sync").mkdir()
    assert client.put(f"{V1}/settings", json=settings).status_code == 200
    items = client.get(f"{V1}/history", params={"state": "completed"}).json()["items"]
    own = share.device_name("")
    assert items and all(i["device"] == own for i in items)


def test_recent_chip_filters_by_date_and_all_resets(qtbot: QtBot) -> None:
    from datetime import UTC, datetime, timedelta

    from core.api_schema import Download
    from ui import fonts

    fonts.load()
    view = LibraryView()
    qtbot.addWidget(view)
    now = datetime.now(UTC)

    def item(id: str, days: int) -> Download:
        when = now - timedelta(days=days)
        return Download(
            id=id, url=f"https://x.test/{id}", title=id, site="x",
            state=JobState.COMPLETED, paused=False, dismissed=False, is_live=False,
            path=None, size_bytes=None, duration_s=None, quality=None,
            thumbnail_url=None, error=None, progress=None,
            created_at=when, finished_at=when,
        )  # fmt: skip

    view.set_items([item("nuevo", 1), item("viejo", 30)], {"nuevo": ["a"]})
    assert view.model.rowCount() == 2
    view.chips.recent_button.click()
    assert [view.model.item(r).text() for r in range(view.model.rowCount())] == [
        "nuevo"
    ]
    view.chips.tag_buttons["a"].click()
    assert view.model.rowCount() == 1  # reciente y con la etiqueta
    view.chips.all_button.click()
    view.chips.recent_button.click()
    assert view.model.rowCount() == 2


def test_relocate_relinks_files_that_moved_to_the_current_folder(
    tmp_path: Path,
) -> None:
    from datetime import UTC, datetime

    from core.api_schema import Download
    from ui import home

    def done(id: str) -> Download:
        now = datetime.now(UTC)
        return Download(
            id=id, url=f"https://x.test/{id}", title=id, site="x",
            state=JobState.COMPLETED, paused=False, dismissed=False, is_live=False,
            path=None, size_bytes=None, duration_s=None, quality=None,
            thumbnail_url=None, error=None, progress=None,
            created_at=now, finished_at=now,
        )  # fmt: skip

    new = tmp_path / "nueva" / "sub"
    new.mkdir(parents=True)
    (new / "Clip.MP4").write_bytes(b"x")
    stay = tmp_path / "queda.mp4"
    stay.write_bytes(b"x")
    moved = done("a").model_copy(update={"path": str(tmp_path / "vieja" / "clip.mp4")})
    kept = done("b").model_copy(update={"path": str(stay)})
    gone = done("c").model_copy(update={"path": str(tmp_path / "vieja" / "nada.mp4")})
    result = home.relocate([moved, kept, gone], str(tmp_path / "nueva"))
    assert result[0].path == str(new / "Clip.MP4")
    assert result[1].path == str(stay)
    assert result[2].path == gone.path  # no está en ningún sitio: se queda como falta
    assert home.relocate([kept], str(tmp_path / "nueva")) == [kept]
