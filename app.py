"""Arranque de la interfaz: `python -m app` (o `--smoke-ui` para comprobarla)."""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from core.storage.paths import user_paths
from ui import fonts, shell, smoke


def _offscreen_fonts() -> None:
    """En Windows, `offscreen` avisa si no encuentra una carpeta de fuentes."""
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        os.environ.setdefault("QT_QPA_FONTDIR", str(fonts.ASSETS / "fonts"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-ui", action="store_true")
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
    config = user_paths().settings.parent
    window = shell.Shell(QSettings(str(config / "ventana.ini"), ini))
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
