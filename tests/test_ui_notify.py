"""Avisos del sistema neutros y vaciado de la caché de miniaturas."""

import pytest
from card_samples import download
from PySide6.QtGui import QColor, QImage
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from core.api_schema import DownloadEvent
from core.contracts import JobState
from ui.settings_controller import SettingsController
from ui.thumbs import loader
from ui.widgets.thumbnail import Thumbnail

SECRET_TITLE = "Titulo muy privado"
SECRET_SITE = "sitio-privado.test"


def feed(controller: object, state: JobState) -> None:
    """Un evento de cambio de estado de una descarga ya conocida."""
    send = controller._received  # type: ignore[attr-defined]
    before = download(
        "n1", state=JobState.DOWNLOADING, title=SECRET_TITLE, site=SECRET_SITE
    )
    send(DownloadEvent(download=before))
    send(DownloadEvent(download=before.model_copy(update={"state": state})))


@pytest.fixture
def seen(app_: App, monkeypatch: pytest.MonkeyPatch) -> list[str]:  # noqa: F811
    window, controller, _ = app_
    controller.events.received.disconnect(
        controller._received
    )  # solo los eventos de la prueba
    messages: list[str] = []
    monkeypatch.setattr(window.tray, "notify", messages.append)
    monkeypatch.setattr(window, "isActiveWindow", lambda: False)
    return messages


def test_done_and_failed_are_neutral(app_: App, seen: list[str]) -> None:  # noqa: F811
    _, controller, _ = app_
    feed(controller, JobState.COMPLETED)
    feed(controller, JobState.FAILED)
    # Los dos ids repiten: el segundo evento ya parte de COMPLETED, no de DOWNLOADING.
    assert strings.UI_NOTIFY_DONE in seen
    text = " ".join(seen)
    assert SECRET_TITLE not in text and SECRET_SITE not in text


def test_failed_transition_notifies(app_: App, seen: list[str]) -> None:  # noqa: F811
    _, controller, _ = app_
    feed(controller, JobState.FAILED)
    assert seen == [strings.UI_NOTIFY_FAILED]


def test_other_transitions_do_not_notify(app_: App, seen: list[str]) -> None:  # noqa: F811
    _, controller, _ = app_
    feed(controller, JobState.PROCESSING)
    assert seen == []


def test_no_notice_when_window_is_active(app_: App, seen: list[str]) -> None:  # noqa: F811
    window, controller, _ = app_
    window.isActiveWindow = lambda: True  # type: ignore[method-assign]
    feed(controller, JobState.COMPLETED)
    assert seen == []


def test_no_notice_when_disabled(
    app_: App,  # noqa: F811
    seen: list[str],
    qtbot: QtBot,
) -> None:
    _, controller, _ = app_
    qtbot.waitUntil(lambda: controller.settings is not None, timeout=5000)
    assert controller.settings is not None
    controller.settings = controller.settings.model_copy(
        update={"notifications": False}
    )
    feed(controller, JobState.COMPLETED)
    assert seen == []


def test_clear_thumbnails_forgets_images(app_: App) -> None:  # noqa: F811
    window, controller, _ = app_
    link = SettingsController(window.settings, controller)
    image = QImage(8, 8, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    loader.images["http://x.test/c.jpg"] = image
    thumb = Thumbnail()
    thumb.set_url("http://x.test/c.jpg")
    assert thumb.shown() is not None and thumb._cache
    window.settings.clear_button.click()
    assert not loader.images and not thumb._cache
    assert link.view is window.settings
