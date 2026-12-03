"""Guarda capturas de la interfaz en `docs/ui-shots/` para revisarlas.

QT_SCALE_FACTOR=2 python scripts/ui_shots.py
"""

import os
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from card_samples import STATES, download, failed  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from core.api_schema import Candidate, CookieDomain, Download, Settings  # noqa: E402
from core.contracts import ErrorCode, JobState, MediaInfo, Variant  # noqa: E402
from ui import (  # noqa: E402
    analysis,  # noqa: E402
    fonts,
    shell,
)
from ui.anim import AnimationClock  # noqa: E402
from ui.discreet import discreet  # noqa: E402
from ui.first_run import Tools  # noqa: E402
from ui.state import Filter  # noqa: E402
from ui.thumbs import loader  # noqa: E402
from ui.views.onboarding import OnboardingView  # noqa: E402
from ui.widgets.download_card import DownloadCard  # noqa: E402
from ui.widgets.quality_chip import QualityChip  # noqa: E402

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


def onboarding(out: Path) -> None:
    """Los tres pasos del primer arranque y el aviso de ffmpeg ausente."""
    window = QMainWindow()  # toma el fondo del tema
    view = OnboardingView(choose_folder=lambda start: start, platform="win32")
    window.setCentralWidget(view)
    window.resize(1024, 640)
    window.show()
    view.set_folder(str(Path.home() / "Downloads" / "Descargador"))
    QApplication.processEvents()
    window.grab().save(str(out / "2d-arranque-1-aviso.png"))
    view.accept.setChecked(True)
    view.next.click()
    view.show_tools(Tools(None, "6.1.1"))
    QApplication.processEvents()
    window.grab().save(str(out / "2d-arranque-2-falta-ffmpeg.png"))
    view.show_tools(Tools("6.1.1", "6.1.1"))
    view.next.click()
    QApplication.processEvents()
    window.grab().save(str(out / "2d-arranque-3-carpeta.png"))
    window.close()


def qualities(path: Path) -> None:
    """Chips de calidad: la mejor, normales, una elegida, sesión y DRM, y audio."""

    def video(id: str, height: int, **extra: object) -> Variant:
        base: dict[str, object] = {
            "id": id,
            "has_video": True,
            "has_audio": False,
            "height": height,
            "video_codec": "avc1.640028",
            "size_bytes": height * 110_000,
        }
        return Variant.model_validate(base | extra)

    audio = Variant.model_validate(
        {
            "id": "a",
            "has_video": False,
            "has_audio": True,
            "audio_codec": "mp4a.40.2",
            "bitrate_bps": 128_000,
            "size_bytes": 4_000_000,
        }
    )
    info = MediaInfo.model_validate(
        {
            "url": "https://fake.test/v",
            "engine": "ytdlp",
            "title": "Paseo",
            "variants": [
                video("4k", 2160, accessible=False),
                video("hi", 1080, fps=60.0),
                video("mid", 720),
                video("lo", 480, drm=True),
                audio,
            ],
        }
    )
    board = QMainWindow()
    body = QWidget()
    board.setCentralWidget(body)
    rows = QVBoxLayout(body)
    for choices in (analysis.video_choices(info), analysis.audio_choices(info)):
        line = QHBoxLayout()
        made = [QualityChip(choice) for choice in choices]
        for chip in made:
            line.addWidget(chip)
        line.addStretch()
        rows.addLayout(line)
        made[min(1, len(made) - 1)].setChecked(True)
    rows.addStretch()
    board.resize(760, 140)
    board.show()
    QApplication.processEvents()
    board.grab().save(str(path))
    board.close()


def sample_media() -> MediaInfo:
    """Un análisis con de todo: calidades, subtítulos y aviso de invitado."""
    heights = {"1080": 1080, "720": 720, "480": 480}
    return MediaInfo.model_validate(
        {
            "url": "https://fake.test/v",
            "engine": "ytdlp",
            "title": "Paseo por la montaña al amanecer, con un título bastante largo",
            "uploader": "Autora de prueba",
            "duration_s": 754.0,
            "subtitles": ["es", "en"],
            "guest_quality_limited": True,
            "variants": [
                {
                    "id": id,
                    "has_video": True,
                    "has_audio": True,
                    "height": height,
                    "video_codec": "avc1.640028",
                    "audio_codec": "mp4a.40.2",
                    "size_bytes": height * 110_000,
                }
                for id, height in heights.items()
            ],
        }
    )


def sample_image(index: int) -> QImage:
    """Imagen con detalle fino y colores propios, sin salir a la red."""
    image = QImage(320, 180, QImage.Format.Format_RGB32)
    image.fill(QColor.fromHsv(index * 47 % 360, 160, 120))
    painter = QPainter(image)
    for n in range(0, 320, 10):
        painter.setPen(QColor.fromHsv((index * 47 + 90) % 360, 200, 240))
        painter.drawLine(n, 0, 320 - n, 180)
    painter.end()
    return image


def sample_thumbnails(window: QWidget) -> None:
    """Imágenes con detalle fino y colores distintos, sin salir a la red."""
    for index, item in enumerate(window.model.visible()):  # type: ignore[attr-defined]
        url = f"http://muestra.test/{item.id}.jpg"
        image = sample_image(index)
        loader.images[url] = image
        item.thumbnail_url = url
    window.model.load(window.model.visible())  # type: ignore[attr-defined]


def listing() -> list[Download]:
    """Una lista variada para la vista Descargas, la más reciente primero."""
    base = [
        download("a", title="Paseo por la montaña"),
        download("b", state=JobState.PROCESSING, title="Concierto en vivo 2026"),
        download(
            "c", state=JobState.QUEUED, progress=None, title="Documental de volcanes"
        ),
        download("d", state=JobState.QUEUED, paused=True, title="Entrevista completa"),
        failed(ErrorCode.LOGIN_REQUIRED, "e"),
        failed(ErrorCode.DISK_FULL, "f"),
        download(
            "g", state=JobState.COMPLETED, progress=None, title="Receta de arepas"
        ),
    ]
    return [
        item.model_copy(update={"created_at": item.created_at + timedelta(minutes=n)})
        for n, item in enumerate(reversed(base))
    ]


def history_rows() -> list[Download]:
    """Filas de muestra: completadas con ruta y fallidas de varios tipos."""
    rows = []
    for n in range(14):
        base = download(
            f"h{n}",
            title=f"Documental sobre volcanes, parte {n + 1}",
            site=("fake.test", "otro.test", "video.example")[n % 3],
            state=JobState.COMPLETED,
            path=f"C:/Videos/Descargas/volcanes-{n + 1}.mp4",
            duration_s=1800.0 + 61 * n,
            size_bytes=412_000_000 + n * 7_000_000,
            created_at=datetime(2026, 11, 30, 20, 0, tzinfo=UTC) - timedelta(hours=n),
        )
        rows.append(base)
    rows[1] = failed(ErrorCode.LOGIN_REQUIRED, "h1")
    rows[4] = failed(ErrorCode.DISK_FULL, "h4")
    return rows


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
            end = time.monotonic() + 0.3  # acomodar tarjetas y animar el panel
            while time.monotonic() < end:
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
        window.model.load(listing())
        window.sidebar.select(0)
        shot("2b-descargas-lista", 1280, 800)
        sample_thumbnails(window)
        for level, name in (
            ("mosaico", "mosaico"),
            ("oculto", "oculto"),
            ("off", "normal"),
        ):
            discreet.set_level(level)
            shot(f"2d-discreto-{name}", 1280, 800)
        discreet.set_level("mosaico")
        shot("2b-descargas-lista-minimo", 1024, 640)
        window.downloads.chips.chips[Filter.FAILED].click()
        shot("2b-descargas-fallidas", 1280, 800)
        panel = window.downloads.panel
        media = sample_media()
        media.thumbnails = ["http://muestra.test/panel.jpg"]
        loader.images["http://muestra.test/panel.jpg"] = sample_image(3)
        panel.show_info("https://fake.test/v", media, "C:/Videos/Descargas")
        panel.form.checks["es"].setChecked(True)
        shot("2b-panel", 1280, 800)
        shot("2b-panel-minimo", 1024, 640)
        panel.show_error("https://fake.test/v", ErrorCode.LOGIN_REQUIRED)
        shot("2b-panel-fallo", 1280, 800)
        panel.close_panel()
        window.downloads.bar.field.setText("esto no es una url")
        window.downloads.chips.chips[Filter.ALL].click()
        shot("2b-descargas-url-invalida", 1280, 800)
        history = window.history
        rows = history_rows()
        for index, row in enumerate(rows):
            row.thumbnail_url = f"http://muestra.test/h{index}.jpg"
            loader.images[row.thumbnail_url] = sample_image(index)
        history.show_page(rows, 120, first=True)
        window.sidebar.select(2)
        shot("2d-historial", 1280, 800)
        history.table.selectRow(1)
        shot("2d-historial-detalle-fallo", 1280, 800)
        shot("2d-historial-minimo", 1024, 640)
        history.states.setCurrentIndex(2)
        history.show_page([], 0, first=True)
        shot("2d-historial-sin-resultados", 1280, 800)
        cands = window.capture.panel
        now = datetime.now(UTC)
        for n, (status, height) in enumerate(
            (("valid", 1080), ("valid", 720), ("forbidden", None), ("drm", None))
        ):
            cands.show_candidate(
                Candidate(
                    id=f"c{n}",
                    url=f"https://cdn{n}.muestra.test/v/master.m3u8",
                    page_url="https://sitio.muestra.test/ver",
                    kind="hls",
                    status=status,
                    max_height=height,
                    bandwidth_bps=4_000_000 if height else None,
                    variant_count=3 if height else 0,
                    captured_at=now,
                    expires_at=now + timedelta(minutes=9) if n == 0 else None,
                ),
                announce=False,
            )
        window.sidebar.select(1)
        shot("2c-capturar", 1280, 800)
        shot("2c-capturar-minimo", 1024, 640)
        settings = window.settings
        settings.fill(
            Settings(download_dir="C:/Videos/Descargas", rate_limit_bps=2_500_000)
        )
        settings.show_cookies(
            [CookieDomain(domain=".fake.test", count=14, expires_at=None)]
        )
        window.sidebar.select(3)
        shot("2d-ajustes", 1280, 800)
        shot("2d-ajustes-minimo", 1024, 640)
    qualities(out / "2b-calidades.png")
    onboarding(out)
    errors = [failed(code) for code in ErrorCode]
    for width in (588, 800):
        cards(out / f"2b-tarjetas-{width}.png", list(STATES.values()), width)
        cards(out / f"2b-errores-1-{width}.png", errors[:8], width)
        cards(out / f"2b-errores-2-{width}.png", errors[8:], width)
    return 0


if __name__ == "__main__":
    sys.exit(main())
