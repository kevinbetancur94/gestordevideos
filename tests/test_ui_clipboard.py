"""Portapapeles inteligente: ofrece analizar enlaces copiados fuera de la app."""

from PySide6.QtGui import QGuiApplication
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from ui.clipboard_watcher import ClipboardWatcher


def make(app_: App, active: bool = False) -> ClipboardWatcher:  # noqa: F811
    _, controller, _ = app_
    watcher = ClipboardWatcher(controller, is_active=lambda: active)
    watcher.enabled = True
    return watcher


def copy(text: str) -> None:
    QGuiApplication.clipboard().setText(text)


def test_one_link_shows_a_floating_offer_once(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    watcher = make(app_)
    copy("mira esto https://www.example.com/watch?v=1 ok")
    qtbot.waitUntil(watcher.popup.isVisible, timeout=3000)
    assert watcher.popup.label.text() == strings.UI_CLIP_ONE.format(host="example.com")
    assert watcher.popup.action.text() == strings.UI_CLIP_ANALYZE
    assert not watcher.popup.isActiveWindow()  # no roba el foco
    watcher.popup.action.click()
    assert not watcher.popup.isVisible()
    assert app_[0].downloads.bar.field.text() == "https://www.example.com/watch?v=1"
    copy("https://www.example.com/watch?v=1")  # el mismo enlace no se repite
    qtbot.wait(150)
    assert not watcher.popup.isVisible()


def test_many_links_offer_to_add_all(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    watcher = make(app_)
    copy("https://a.com/1\nhttps://b.com/2")
    qtbot.waitUntil(watcher.popup.isVisible, timeout=3000)
    assert watcher.popup.label.text() == strings.UI_CLIP_MANY.format(count=2)
    assert watcher.popup.action.text() == strings.UI_CLIP_ADD


def test_close_button_hides_the_offer(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    watcher = make(app_)
    copy("https://a.com/9")
    qtbot.waitUntil(watcher.popup.isVisible, timeout=3000)
    watcher.popup.close_button.click()
    assert not watcher.popup.isVisible()


def test_ignores_disabled_active_window_text_and_long_text(
    app_: App,  # noqa: F811
    qtbot: QtBot,
) -> None:
    watcher = make(app_)
    watcher.enabled = False
    copy("https://a.com/1")
    watcher.enabled, watcher.is_active = True, lambda: True
    copy("https://a.com/2")  # ventana en primer plano: copiado desde la propia app
    watcher.is_active = lambda: False
    copy("sin enlaces")
    copy("https://a.com/3 " + "x" * 3000)  # un texto largo no es un enlace
    qtbot.wait(200)
    assert not watcher.popup.isVisible()


def test_watching_is_on_by_default() -> None:
    from core.storage import config as store

    assert store.default_settings().clipboard_monitor is True
