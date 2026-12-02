"""Bandeja y pánico (anexo §7, §13 y §14): ocultar, pausar todo, salir."""

from pathlib import Path

import pytest
from card_samples import download
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

import strings
from core.contracts import JobState
from ui import fonts, shell
from ui.controller import Controller


@pytest.fixture
def window(qapp: QApplication, qtbot: QtBot, tmp_path: Path) -> shell.Shell:
    fonts.load()
    shell.setup(qapp)
    store = QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat)
    widget = shell.Shell(store)
    qtbot.addWidget(widget)
    widget.tray.available = True  # el escritorio de pruebas no tiene bandeja
    widget.show()
    return widget


def test_tray_menu_and_neutral_tooltip(window: shell.Shell) -> None:
    labels = [action.text() for action in window.tray.menu.actions()]
    assert labels == [strings.UI_TRAY_SHOW, strings.UI_TRAY_PAUSE, strings.UI_TRAY_QUIT]
    assert window.tray.icon.toolTip() == strings.UI_WINDOW_TITLE
    assert window.windowTitle() == strings.UI_WINDOW_TITLE


def test_panic_shortcut_hides_and_stops_the_clock(
    window: shell.Shell, qtbot: QtBot
) -> None:
    QTest.keyClick(
        window,
        Qt.Key.Key_H,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=2000)
    assert not window.clock.is_running()
    window.tray.show_requested.emit()
    assert window.isVisible()


def test_panic_without_tray_minimizes_instead(window: shell.Shell) -> None:
    window.tray.available = False
    window.hide_away()
    assert window.isMinimized() and window.isVisible()


def test_close_goes_to_tray_only_when_enabled(
    window: shell.Shell, qtbot: QtBot
) -> None:
    window.close_to_tray = True
    window.close()
    assert not window.isVisible() and not window.quitting
    window.restore()
    assert window.isVisible()
    window.tray.quit_requested.emit()
    assert window.quitting and not window.isVisible()


def test_close_normally_when_disabled(window: shell.Shell) -> None:
    window.close()
    assert not window.isVisible()
    window.restore()
    assert window.isVisible()


def test_close_ignored_without_tray_available(window: shell.Shell) -> None:
    window.close_to_tray = True
    window.tray.available = False
    window.close()
    assert not window.isVisible()  # sin bandeja no se esconde: no habría cómo volver


def test_pause_all_pauses_running_and_queued(window: shell.Shell) -> None:
    class Stub:
        def __init__(self) -> None:
            self.paused: list[str] = []

        def pause(self, id: str, on_ok: object = None, on_error: object = None) -> None:
            self.paused.append(id)

    stub = Stub()
    controller = Controller.__new__(Controller)
    controller.window, controller.model = window, window.model
    controller.client = stub  # type: ignore[assignment]
    controller._failed = lambda failure: None  # type: ignore[method-assign]
    window.model.load(
        [
            download("run", state=JobState.DOWNLOADING),
            download("wait", state=JobState.QUEUED, progress=None),
            download("held", state=JobState.QUEUED, paused=True, progress=None),
            download("done", state=JobState.COMPLETED, progress=None),
        ]
    )
    controller.pause_all()
    assert sorted(stub.paused) == ["run", "wait"]
