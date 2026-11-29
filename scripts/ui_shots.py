"""Guarda capturas de la interfaz en `docs/ui-shots/` para revisarlas.

QT_SCALE_FACTOR=2 python scripts/ui_shots.py
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from card_samples import STATES, failed  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from core.api_schema import Download  # noqa: E402
from core.contracts import ErrorCode  # noqa: E402
from ui import fonts, shell  # noqa: E402
from ui.anim import AnimationClock  # noqa: E402
from ui.widgets.download_card import DownloadCard  # noqa: E402

NAMES = ("descargas", "capturar", "historial", "ajustes")


SPEEDS = [4, 6, 5, 9, 11, 10, 12, 9, 13, 12.4]


def cards(path: Path, items: list[Download], width: int) -> None:
    """Una columna de tarjetas; la primera, con el foco y sus acciones."""
    board = QMainWindow()  # toma el fondo del tema
    body = QWidget()
    board.setCentralWidget(body)
    layout = QVBoxLayout(body)
    clock = AnimationClock(board)
    made = []
    for item in items:
        card = DownloadCard(clock)
        card.update_from(item, [v * 1e6 for v in SPEEDS])
        layout.addWidget(card)
        made.append(card)
    board.resize(width, board.sizeHint().height())
    board.show()
    made[0].setFocus()
    QApplication.processEvents()
    board.grab().save(str(path))
    board.close()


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
    errors = [failed(code) for code in ErrorCode]
    for width in (588, 800):
        cards(out / f"2b-tarjetas-{width}.png", list(STATES.values()), width)
        cards(out / f"2b-errores-1-{width}.png", errors[:8], width)
        cards(out / f"2b-errores-2-{width}.png", errors[8:], width)
    return 0


if __name__ == "__main__":
    sys.exit(main())
