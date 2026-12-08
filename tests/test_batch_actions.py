"""Botón «Todas las descargas»: a quién se aplica cada acción y la confirmación."""

import pytest
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

from ui import batch_actions
from ui.batch_actions import Batch


def _busy(window: object) -> list:  # type: ignore[type-arg]
    return window.model.busy()  # type: ignore[attr-defined, no-any-return]


def test_targets_split_by_paused_and_live(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, _, _ = app_
    qtbot.waitUntil(lambda: len(_busy(window)) >= 2, timeout=5000)
    busy = _busy(window)
    paused = [d.model_copy(update={"paused": True}) for d in busy]
    assert batch_actions.targets(Batch.PAUSE, paused) == []
    assert len(batch_actions.targets(Batch.RESUME, paused)) == len(busy)
    assert batch_actions.targets(Batch.CANCEL, busy) == busy
    assert all(batch_actions.live(d) for d in batch_actions.targets(Batch.STOP, busy))


def test_button_shows_only_with_busy_downloads(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, _, _ = app_
    qtbot.waitUntil(lambda: bool(_busy(window)), timeout=5000)
    window.downloads._counters()
    assert not window.downloads.batch_button.isHidden()


def test_cancel_all_asks_first(
    app_: App,  # noqa: F811
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, controller, dialogs = app_
    qtbot.waitUntil(lambda: bool(_busy(window)), timeout=5000)
    called: list[str] = []
    monkeypatch.setattr(controller.client, "cancel", lambda id, **_: called.append(id))
    dialogs.cancel_all_answer = False
    window.downloads.batch.emit("cancel")
    assert dialogs.cancel_all_asked and not called
    dialogs.cancel_all_answer = True
    window.downloads.batch.emit("cancel")
    assert sorted(called) == sorted(d.id for d in _busy(window))


def test_pause_all_calls_pause_for_each_unpaused(
    app_: App,  # noqa: F811
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, controller, _ = app_
    qtbot.waitUntil(lambda: bool(_busy(window)), timeout=5000)
    called: list[str] = []
    monkeypatch.setattr(controller.client, "pause", lambda id, **_: called.append(id))
    window.downloads.batch.emit("pause")
    assert sorted(called) == sorted(d.id for d in _busy(window) if not d.paused)
