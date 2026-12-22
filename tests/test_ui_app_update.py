"""Actualizar la app desde Ajustes y al abrir (la API falsa siempre ofrece una)."""

import pytest
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

from ui import app_update
from ui.settings_controller import SettingsController


def test_button_asks_and_declining_changes_nothing(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, dialogs = app_
    SettingsController(window.settings, controller)
    window.settings.app_button.click()
    qtbot.waitUntil(lambda: bool(dialogs.update_asked), timeout=5000)
    assert dialogs.update_asked == ["2099.01.01.1"]


def test_accepting_installs_and_quits(
    app_: App,  # noqa: F811
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, controller, dialogs = app_
    dialogs.update_answer = True
    quits: list[bool] = []
    monkeypatch.setattr(window, "quit", lambda: quits.append(True))
    monkeypatch.setattr(app_update, "QUIT_DELAY_MS", 10)
    app_update.check(controller, silent=False)
    qtbot.waitUntil(lambda: bool(quits), timeout=5000)


def test_check_on_start_runs_once(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, dialogs = app_
    app_update.remember_auto(window.store, False)
    app_update.check_on_start(controller)
    controller.events.connected.emit()
    qtbot.waitUntil(lambda: len(dialogs.update_asked) == 1, timeout=5000)
    controller.events.connected.emit()
    qtbot.wait(300)
    assert len(dialogs.update_asked) == 1


def test_busy_downloads_are_reported_in_the_question(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, dialogs = app_
    qtbot.waitUntil(
        lambda: window.model.busy_count() > 0, timeout=5000
    )  # la API falsa trae cola
    app_update.check(controller, silent=False)
    qtbot.waitUntil(lambda: bool(dialogs.update_busy), timeout=5000)
    assert dialogs.update_busy[0] > 0


def test_auto_update_waits_for_the_queue_and_installs(
    app_: App,  # noqa: F811
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, controller, dialogs = app_
    quits: list[bool] = []
    monkeypatch.setattr(window, "quit", lambda: quits.append(True))
    monkeypatch.setattr(app_update, "QUIT_DELAY_MS", 10)
    assert app_update.auto_enabled(window.store)  # por defecto
    busy = [True]
    monkeypatch.setattr(window.model, "busy_count", lambda: 3 if busy[0] else 0)
    qtbot.waitUntil(lambda: window.model.loaded, timeout=5000)
    app_update.check_on_start(controller)
    controller.events.connected.emit()
    qtbot.wait(500)
    assert not quits and not dialogs.update_asked  # hay descargas: no instala
    busy[0] = False
    window.model.listed.emit()  # la cola se vació
    qtbot.waitUntil(lambda: bool(quits), timeout=5000)
    assert not dialogs.update_asked  # sin preguntar


def test_auto_update_can_be_turned_off(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, dialogs = app_
    window.settings.auto_update.setChecked(False)
    assert not app_update.auto_enabled(window.store)
    window.settings.auto_update.setChecked(True)
    assert app_update.auto_enabled(window.store)


def test_source_builds_are_told_they_do_not_self_update() -> None:
    assert app_update.is_source_build("dev")
    assert not app_update.is_source_build("2026.12.22.78")
