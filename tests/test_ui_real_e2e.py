"""Interfaz de extremo a extremo sobre la API real (motor simulado, sin red).

Cierra la 2e: la ventana, el controlador y los ayudantes hablan por red local con
`RealBackend`, la cola y la base de datos reales; solo el motor de descarga es falso.
"""

import shutil
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_api import TOKEN
from test_queue import FakeEngine, clip  # noqa: F401  (clip es un fixture)
from test_ui_api import free_port
from test_ui_app import Answers

from api.real import RealBackend
from api.server import create_app
from core.contracts import DownloadSpec, JobState
from core.storage import config
from core.storage.paths import Paths
from ui import fonts, nav, shell
from ui.api_client import ApiClient, ApiConfig
from ui.api_events import EventStream
from ui.capture_controller import CaptureController
from ui.controller import Controller
from ui.history_controller import HistoryController
from ui.settings_controller import SettingsController

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)


@pytest.fixture
def real_api(tmp_path: Path, clip: Path) -> Iterator[ApiConfig]:  # noqa: F811
    paths = Paths(tmp_path)
    settings = config.default_settings()
    settings.download_dir = str(tmp_path / "salida")
    config.save(settings, paths.settings)
    backend = RealBackend(
        paths,
        lambda s, j: FakeEngine(clip),
        resolver=lambda host: ["93.184.216.34"],
        tick_s=0.02,
    )
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(backend, TOKEN),
            host="127.0.0.1",
            port=port,
            log_level="warning",
            timeout_graceful_shutdown=1,
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "el servidor no arrancó"
        time.sleep(0.02)
    yield ApiConfig(f"http://127.0.0.1:{port}", TOKEN)
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def app(
    real_api: ApiConfig, qapp: QApplication, qtbot: QtBot, tmp_path: Path
) -> Iterator[tuple[shell.Shell, Controller]]:
    fonts.load()
    shell.setup(qapp)
    store = QSettings(str(tmp_path / "a.ini"), QSettings.Format.IniFormat)
    window = shell.Shell(store)
    qtbot.addWidget(window)
    controller = Controller(
        window, ApiClient(real_api), EventStream(real_api, window), Answers()
    )
    controller.helpers = [
        HistoryController(window.history, controller),
        SettingsController(window.settings, controller),
        CaptureController(window.capture, controller, tmp_path, lambda base: None),
    ]
    window.show()
    controller.start()
    qtbot.waitUntil(lambda: controller.health is not None, timeout=8000)
    yield window, controller
    controller.stop()


def paste(window: shell.Shell, qtbot: QtBot, url: str) -> None:
    window.downloads.bar.field.setText(url)
    window.downloads.bar.button.click()
    qtbot.waitUntil(window.downloads.panel.accept.isEnabled, timeout=8000)
    window.downloads.panel.accept.click()


def test_download_completes_and_reaches_history(
    app: tuple[shell.Shell, Controller], qtbot: QtBot
) -> None:
    window, _ = app
    paste(window, qtbot, "https://a.test/uno")

    def done() -> bool:
        return any(d.state is JobState.COMPLETED for d in window.model.visible())

    qtbot.waitUntil(done, timeout=20000)
    window.sidebar.select(2)
    qtbot.waitUntil(lambda: window.history.model.rowCount() == 1, timeout=8000)
    row = window.history.model.download_at(0)
    assert row is not None and row.state is JobState.COMPLETED and row.path
    assert Path(row.path).is_file()


def test_failure_shows_error_and_survives_a_new_window(
    app: tuple[shell.Shell, Controller], qtbot: QtBot
) -> None:
    window, controller = app
    controller.client.create(
        [DownloadSpec(url="https://a.test/drm")], lambda r: None, controller._failed
    )
    qtbot.waitUntil(
        lambda: any(d.state is JobState.FAILED for d in window.model.visible()),
        timeout=20000,
    )
    failed = next(d for d in window.model.visible() if d.state is JobState.FAILED)
    assert failed.error and failed.error.code == "drm"
    controller.client.downloads(  # una consulta nueva (como tras reiniciar la ventana)
        lambda page: window.model.load(page.items), controller._failed
    )
    qtbot.waitUntil(
        lambda: any(d.state is JobState.FAILED for d in window.model.visible()),
        timeout=8000,
    )


def test_settings_roundtrip_through_real_api(
    app: tuple[shell.Shell, Controller], qtbot: QtBot
) -> None:
    window, _ = app
    window.sidebar.select(nav.SETTINGS)
    qtbot.waitUntil(lambda: bool(window.settings.form.directory.text()), timeout=8000)
    assert window.settings.form.directory.text().endswith("salida")
