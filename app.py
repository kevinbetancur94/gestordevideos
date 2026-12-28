"""Arranque de la interfaz: `python -m app` (o `--smoke-ui` para comprobarla)."""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from api.security import load_credentials
from core.storage.paths import user_paths
from core.suggest import sources as feeds
from ui import app_update, fonts, shell, smoke, thumbs
from ui.api_client import ApiClient, ApiConfig
from ui.api_events import EventStream
from ui.clipboard_watcher import ClipboardWatcher
from ui.controller import Controller
from ui.first_run_controller import FirstRunController
from ui.history_controller import HistoryController
from ui.home_controller import HomeController
from ui.launcher import SERVE_FLAG, ApiProcess, answers
from ui.library_controller import LibraryController
from ui.settings_controller import SettingsController
from ui.suggestions_controller import SuggestionsController
from ui.tastes_controller import TastesController


def _offscreen_fonts() -> None:
    """En Windows, `offscreen` avisa si no encuentra una carpeta de fuentes."""
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        os.environ.setdefault("QT_QPA_FONTDIR", str(fonts.ASSETS / "fonts"))


def _ensure_streams() -> None:
    """Sin consola (Windows) no hay stdout/stderr, y uvicorn y print los usan."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115


def main(argv: list[str] | None = None) -> int:
    _ensure_streams()
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == [SERVE_FLAG]:  # ejecutable empaquetado: hace de servidor de la API
        from api.__main__ import main as serve

        return serve(args[1:])
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-ui", action="store_true")
    parser.add_argument("--api", help="URL de una API ya en marcha")
    options = parser.parse_args(argv)
    _offscreen_fonts()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    assert isinstance(app, QApplication)
    fonts.load()
    shell.setup(app)
    ini = QSettings.Format.IniFormat
    if options.smoke_ui:
        with tempfile.TemporaryDirectory() as folder:
            store = QSettings(str(Path(folder) / "smoke.ini"), ini)
            problems = smoke.run(app, store)
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1 if problems else 0
    paths = user_paths()
    feeds.seed_defaults(paths.base / feeds.FILE)
    config = paths.settings.parent
    token, port = load_credentials(paths.api)
    url = (options.api or f"http://127.0.0.1:{port}").rstrip("/")
    server = ApiProcess(config / "api.log")
    thumbs.loader.log_path = config / "miniaturas-fallos.log"
    thumbs.loader.cache_dir = config / "miniaturas-cache"
    if not options.api and not answers(url, token):
        server.start()
    window = shell.Shell(QSettings(str(config / "ventana.ini"), ini))
    api = ApiConfig(url, token)
    controller = Controller(window, ApiClient(api), EventStream(api, window))
    suggestions = SuggestionsController(window.suggestions, controller)
    controller.helpers = [  # sin esta referencia Python las soltaría
        HistoryController(window.history, controller),
        LibraryController(window.library, controller),
        suggestions,
        HomeController(window.suggestions, controller, suggestions),
        TastesController(window.suggestions, controller),
        SettingsController(window.settings, controller),
        FirstRunController(controller),
        ClipboardWatcher(controller),
    ]
    app_update.check_on_start(controller)
    window.show()
    controller.start()
    try:
        return app.exec()
    finally:
        controller.stop()
        server.stop()


if __name__ == "__main__":
    sys.exit(main())
