"""Guarda capturas de la interfaz en `docs/ui-shots/` para revisarlas.

QT_SCALE_FACTOR=2 python scripts/ui_shots.py
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ui import fonts, shell  # noqa: E402

NAMES = ("descargas", "capturar", "historial", "ajustes")


def main() -> int:
    app = QApplication([])
    fonts.load()
    shell.setup(app)
    out = ROOT / "docs" / "ui-shots"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        store = QSettings(str(Path(folder) / "a.ini"), QSettings.Format.IniFormat)
        window = shell.Shell(store)
        # Valores de muestra: la conexión con la API llega en la 2b.
        window.status.update_values(14_200_000, 2, 3, 184 * 10**9, "2026.11.23")
        window.show()

        def shot(name: str, width: int, height: int) -> None:
            window.resize(width, height)
            app.processEvents()
            window.grab().save(str(out / f"{name}.png"))

        for index, name in enumerate(NAMES):
            window.sidebar.select(index)
            shot(f"2a-{name}", 1280, 800)
        window.sidebar.select(0)
        window.sidebar.buttons[1].set_badge(3)
        window.status.update_values(0, 0, 3, 3 * 10**9, "2026.11.23")
        window.sidebar.buttons[2].setFocus()
        shot("2a-minimo-poco-espacio-insignia-foco", 1024, 640)
    return 0


if __name__ == "__main__":
    sys.exit(main())
