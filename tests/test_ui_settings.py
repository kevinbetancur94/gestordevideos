"""Vista Ajustes: formulario, cookies y conexión con la API falsa."""

import pytest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from core.api_schema import CookieDomain, Health, Settings
from ui import fonts, nav, shell
from ui.settings_controller import SettingsController
from ui.views.settings import SettingsView

BASE = Settings(download_dir="/tmp/descargas")


@pytest.fixture
def view(qapp: QApplication, qtbot: QtBot) -> SettingsView:
    fonts.load()
    shell.setup(qapp)
    widget = SettingsView()
    qtbot.addWidget(widget)
    widget.resize(1000, 700)
    widget.show()
    return widget


def test_fill_and_collect_roundtrip(view: SettingsView) -> None:
    custom = BASE.model_copy(
        update={
            "max_concurrent": 5,
            "rate_limit_bps": 2_500_000,
            "proxy": "socks5://127.0.0.1:9050",
            "duplicate_policy": "rename",
            "discreet_level": "oculto",
            "close_to_tray": True,
            "live_max_gb": 12.5,
        }
    )
    view.fill(custom)
    assert view.form.collect(BASE) == custom


def test_defaults_roundtrip_and_empty_limits(view: SettingsView) -> None:
    view.fill(BASE)
    result = view.form.collect(BASE)
    assert result == BASE and result.rate_limit_bps is None and result.proxy is None


def test_blank_template_keeps_previous(view: SettingsView) -> None:
    view.fill(BASE)
    view.form.template.setText("   ")
    assert view.form.collect(BASE).filename_template == BASE.filename_template


def test_cookie_list_and_delete_button(view: SettingsView, qtbot: QtBot) -> None:
    view.show_cookies([])
    assert view.domains.item(0).text() == strings.UI_SET_COOKIES_NONE
    view.show_cookies([CookieDomain(domain="a.test", count=3, expires_at=None)])
    assert not view.delete_button.isEnabled()
    view.domains.setCurrentRow(0)
    assert view.delete_button.isEnabled()
    with qtbot.waitSignal(view.delete_domain) as signal:
        view.delete_button.click()
    assert signal.args == ["a.test"]


def test_versions_show_missing_tools(view: SettingsView) -> None:
    health = Health(
        app_version="0.1",
        ytdlp_version="2026.11.23",
        ffmpeg_version=None,
        ffprobe_version="7.0",
        js_runtime=None,
        free_bytes=1,
    )
    view.show_versions(health)
    assert "2026.11.23" in view.about.text()
    assert strings.UI_SET_MISSING in view.about.text()


def test_save_reset_and_cookies_with_fake_api(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, dialogs = app_
    link = SettingsController(window.settings, controller)
    view = window.settings
    window.sidebar.select(nav.SETTINGS)
    qtbot.waitUntil(lambda: bool(view.form.directory.text()), timeout=5000)
    view.form.ints["max_concurrent"].setValue(7)
    dialogs.folder = "/tmp/otra-carpeta"
    view.form.choose.click()
    assert view.form.directory.text() == "/tmp/otra-carpeta"
    view.save_button.click()
    qtbot.waitUntil(
        lambda: (
            controller.settings is not None and controller.settings.max_concurrent == 7
        ),
        timeout=5000,
    )
    assert (
        controller.settings and controller.settings.download_dir == "/tmp/otra-carpeta"
    )
    view.reset_button.click()
    qtbot.waitUntil(
        lambda: (
            controller.settings is not None and controller.settings.max_concurrent == 3
        ),
        timeout=5000,
    )
    assert view.form.ints["max_concurrent"].value() == 3
    assert link.view is view


def test_template_preview(qapp: QApplication, qtbot: QtBot) -> None:
    from ui.widgets.settings_form import SettingsForm

    form = SettingsForm()
    qtbot.addWidget(form)
    form.template.setText("{sitio}/{titulo} [{id}]")
    assert "ejemplo.test/Un video de ejemplo [a1b2c3d4e5].mp4" in form.preview.text()
    form.template.setText("{nada}/{titulo}")
    assert form.preview.text().startswith(strings.UI_SET_TEMPLATE_BAD.split("{")[0])
    form.template.setText("../{titulo}")
    assert form.preview.text().startswith(strings.UI_SET_TEMPLATE_BAD.split("{")[0])


def test_ytdlp_buttons_call_the_api_and_report(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, _ = app_
    link = SettingsController(window.settings, controller)
    view = window.settings
    window.sidebar.select(nav.SETTINGS)
    view.update_button.click()
    qtbot.waitUntil(
        lambda: any(
            strings.UI_TOAST_YTDLP_UPDATED.format(after="2026.12.01") == t.label.text()
            for t in window.toasts.shown
        ),
        timeout=5000,
    )
    view.restore_button.click()
    qtbot.waitUntil(
        lambda: any(
            strings.UI_TOAST_YTDLP_RESTORED.format(after="2026.11.23") == t.label.text()
            for t in window.toasts.shown
        ),
        timeout=5000,
    )
    assert link is not None


def test_shared_history_fields_roundtrip(view: SettingsView) -> None:
    custom = BASE.model_copy(
        update={
            "device_name": "Portátil",
            "sync_dir": "/nube/historial",
            "sync_main": True,
        }
    )
    view.fill(custom)
    assert view.form.device.text() == "Portátil"
    assert view.form.sync_dir.text() == "/nube/historial"
    assert view.form.flags["sync_main"].isChecked()
    assert view.form.collect(BASE) == custom
    view.form.sync_clear.click()
    collected = view.form.collect(custom)
    assert collected.sync_dir is None
    view.fill(BASE)
    assert view.form.collect(BASE).sync_dir is None and not view.form.sync_dir.text()
