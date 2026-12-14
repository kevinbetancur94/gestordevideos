"""El primer arranque dentro de la ventana: aparece una vez y guarda la carpeta."""

from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

from ui import first_run, nav
from ui.first_run_controller import FirstRunController


def test_first_run_walks_through_and_saves(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, _ = app_
    link = FirstRunController(controller)
    view = window.onboarding
    assert link.active and window.pages.currentIndex() == 1
    qtbot.waitUntil(lambda: bool(view.folder), timeout=5000)

    view.accept.setChecked(True)
    view.next.click()
    qtbot.waitUntil(lambda: view.tools is not None and view.tools.ok, timeout=5000)
    view.next.click()
    view._pick = lambda: None  # type: ignore[method-assign]
    view.set_folder("/tmp/primer-arranque")
    view._refresh()
    view.next.click()
    qtbot.waitUntil(lambda: window.pages.currentIndex() == 0, timeout=5000)
    assert (
        controller.settings
        and controller.settings.download_dir == "/tmp/primer-arranque"
    )
    assert not first_run.needs_onboarding(window.store) and not link.active


def test_already_accepted_does_not_show(app_: App) -> None:  # noqa: F811
    window, controller, _ = app_
    first_run.mark_done(window.store)
    link = FirstRunController(controller)
    assert not link.active and window.pages.currentIndex() == 0


def test_paste_shortcut_ignored_during_onboarding(app_: App) -> None:  # noqa: F811
    window, controller, _ = app_
    FirstRunController(controller)
    window.downloads.bar.field.setText("")
    window.sidebar.select(nav.HISTORY)
    window._paste()
    assert window.views.currentIndex() == nav.HISTORY  # no saltó a Descargas
