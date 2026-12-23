"""Gustos: catálogo, API (guardar y compartir), diálogo y primer arranque."""

from pathlib import Path

from fastapi.testclient import TestClient
from pytestqt.qtbot import QtBot
from test_api import V1
from test_queue import clip  # noqa: F401  (fixture: video de prueba)
from test_suggest import parts  # noqa: F401  (fixture: API real y cliente)
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from core import tastes
from core.api_schema import DeviceTastesList, Tastes
from ui import fonts, nav
from ui.tastes_controller import TastesController
from ui.widgets.taste_dialog import TasteDialog


def test_clean_drops_unknown_and_adult_tags_without_confirmation() -> None:
    raw = [" Erotico ", "accion", "accion", "inventada", "terror"]
    assert tastes.clean(raw, adult=True) == ["erotico", "accion", "terror"]
    assert tastes.clean(raw, adult=False) == ["accion", "terror"]
    assert tastes.clean(["Porno", "gay", "fetiche"], adult=True) == ["porno"]
    assert tastes.clean(["porno"], adult=False) == []
    assert set(strings.UI_TASTE_LABELS) == set(tastes.ALL)  # todas tienen nombre


def put(client: TestClient, **changes: object) -> None:
    settings = client.get(f"{V1}/settings").json() | changes
    assert client.put(f"{V1}/settings", json=settings).status_code == 200


def save(client: TestClient, **fields: object) -> Tastes:
    response = client.put(f"{V1}/tastes", json=fields)
    assert response.status_code == 200, response.text
    return Tastes.model_validate(response.json())


def test_tastes_roundtrip_and_adult_tags_need_the_confirmation(
    parts: tuple[TestClient, object, object],  # noqa: F811
) -> None:
    client: TestClient = parts[0]
    assert client.get(f"{V1}/tastes").json()["answered"] is False
    kept = save(client, tags=["erotico", "accion"], adult=False)
    assert kept.answered and kept.tags == ["accion"]
    kept = save(client, tags=["erotico", "accion"], adult=True)
    assert kept.tags == ["erotico", "accion"]
    assert client.get(f"{V1}/tastes").json()["tags"] == ["erotico", "accion"]


def test_main_sees_only_what_other_pcs_agreed_to_share(
    parts: tuple[TestClient, object, object],  # noqa: F811
    tmp_path: Path,
) -> None:
    client: TestClient = parts[0]
    sync = tmp_path / "sync"
    sync.mkdir()
    put(client, sync_dir=str(sync), sync_main=False, device_name="Portatil")
    save(client, tags=["terror", "sensual"], adult=True, share=False)
    assert not list(sync.glob("gustos-*.json"))  # sin permiso no sale nada
    save(client, tags=["terror", "sensual"], adult=True, share=True)
    assert [p.name for p in sync.glob("gustos-*.json")] == ["gustos-Portatil.json"]
    assert client.get(f"{V1}/tastes/others").json()["items"] == []  # no es el principal
    put(client, sync_main=True, device_name="Principal")
    seen = DeviceTastesList.model_validate(client.get(f"{V1}/tastes/others").json())
    assert [(i.device, i.tags) for i in seen.items] == [
        ("Portatil", ["terror", "sensual"])
    ]
    put(client, sync_main=False, device_name="Portatil")
    save(client, tags=["terror"], adult=True, share=False)  # retira lo compartido
    assert not list(sync.glob("gustos-*.json"))


def test_dialog_gates_adult_options_and_skip_counts_as_answered(
    qtbot: QtBot,
) -> None:
    fonts.load()
    dialog = TasteDialog(Tastes(), can_share=True)
    qtbot.addWidget(dialog)
    assert not dialog.adult_group.isEnabled()
    dialog.boxes["accion"].setChecked(True)
    dialog.boxes["erotico"].setChecked(True)
    dialog.boxes["porno"].setChecked(True)
    result = dialog.result_tastes(saved=True)
    assert result.tags == ["accion"] and result.answered and result.share
    dialog.adult.setChecked(True)
    assert dialog.adult_group.isEnabled()
    assert dialog.result_tastes(saved=True).tags == ["erotico", "porno", "accion"]
    skipped = dialog.result_tastes(saved=False)
    assert skipped == Tastes(answered=True)


def test_first_run_asks_once_and_the_button_asks_again(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, dialogs = app_
    dialogs.tastes_answer = Tastes(answered=True, tags=["accion"], share=True)
    keep = TastesController(window.suggestions, controller)
    assert controller.settings is not None
    controller.settings_changed.emit(controller.settings)
    qtbot.waitUntil(lambda: len(dialogs.tastes_asked) == 1, timeout=5000)
    assert dialogs.tastes_asked[0][0].answered is False
    qtbot.waitUntil(  # la respuesta del guardado no debe llegar tras cerrar la prueba
        lambda: any(
            t.label.text() == strings.UI_TASTE_SAVED for t in window.toasts.shown
        ),
        timeout=5000,
    )
    controller.settings_changed.emit(controller.settings)  # no vuelve a preguntar solo
    window.suggestions.tastes_button.click()
    qtbot.waitUntil(lambda: len(dialogs.tastes_asked) == 2, timeout=5000)
    assert dialogs.tastes_asked[1][0].tags == ["accion"]  # parte de lo guardado
    qtbot.wait(500)  # deja terminar el segundo guardado antes de cerrar
    assert keep.settings is not None


def test_main_pc_sees_the_shared_tastes_in_suggestions(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, _ = app_
    keep = TastesController(window.suggestions, controller)
    keep._asked = True  # aquí no se prueba el primer arranque: evita respuestas tardías
    qtbot.waitUntil(lambda: controller.settings is not None, timeout=10000)
    assert controller.settings is not None
    main = controller.settings.model_copy(update={"sync_main": True, "sync_dir": "/s"})
    controller.settings_changed.emit(main)
    window.sidebar.select(nav.SUGGESTIONS)
    qtbot.waitUntil(
        lambda: "Portátil" in window.suggestions.others.text(), timeout=5000
    )
    assert not window.suggestions.others.isVisibleTo(window.suggestions)
    assert "Erótico" in window.suggestions.others.text() and keep.settings is main
