"""Modo discreto (anexo §13 y §17): mosaico, oculto, cursor y descarga segura."""

import random
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from ui import fonts, shell, thumbs
from ui.discreet import discreet, mosaic
from ui.thumbs import ThumbLoader, allowed, loader
from ui.widgets.thumbnail import Thumbnail

SIZE = QSize(128, 72)


def noise(seed: int, width: int = 320, height: int = 180) -> QImage:
    """Imagen con detalle fino: cada píxel de un color distinto."""
    rng = random.Random(seed)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    for y in range(height):
        for x in range(width):
            image.setPixelColor(x, y, QColor(rng.randrange(256), rng.randrange(256), 7))
    return image


def blocks(image: QImage, row: int) -> int:
    """Tramos de color constante en una fila de píxeles."""
    pixels = [image.pixel(x, row) for x in range(image.width())]
    return 1 + sum(1 for a, b in zip(pixels, pixels[1:], strict=False) if a != b)


@pytest.fixture
def thumb(qapp: QApplication, qtbot: QtBot) -> Iterator[Thumbnail]:
    fonts.load()
    shell.setup(qapp)
    discreet.level = "mosaico"
    widget = Thumbnail()
    qtbot.addWidget(widget)
    widget.show()
    loader.images["http://x.test/a.jpg"] = noise(1)
    loader.images["http://x.test/b.jpg"] = noise(2)
    yield widget
    loader.images.pop("http://x.test/a.jpg", None)
    loader.images.pop("http://x.test/b.jpg", None)
    discreet.level = "mosaico"


def test_mosaic_has_at_most_32_blocks_per_row() -> None:
    result = mosaic(noise(3), SIZE)
    assert result.size() == SIZE
    assert all(blocks(result, row) <= 32 for row in range(result.height()))


def test_mosaic_hides_detail_but_keeps_colors(thumb: Thumbnail) -> None:
    thumb.set_url("http://x.test/a.jpg")
    shown = thumb.shown()
    assert shown is not None and blocks(shown, 10) <= 32


def test_hidden_level_is_identical_for_different_images(thumb: Thumbnail) -> None:
    discreet.set_level("oculto")
    thumb.set_url("http://x.test/a.jpg")
    first = thumb.grab().toImage()
    thumb.set_url("http://x.test/b.jpg")
    assert thumb.grab().toImage() == first


def test_sharp_only_with_cursor_or_focus(thumb: Thumbnail) -> None:
    thumb.set_url("http://x.test/a.jpg")
    hidden_then = thumb.grab().toImage()
    thumb.set_revealed(True)
    revealed = thumb.shown()
    assert revealed is not None and blocks(revealed, 10) > 32
    thumb.set_revealed(False)
    assert thumb.grab().toImage() == hidden_then
    discreet.set_level("oculto")
    thumb.set_revealed(True)
    assert thumb.shown() is not None  # también el oculto se muestra al señalarlo


def test_off_level_shows_the_image(thumb: Thumbnail) -> None:
    thumb.set_url("http://x.test/a.jpg")
    discreet.set_level("off")
    shown = thumb.shown()
    assert shown is not None and blocks(shown, 10) > 32


def test_unknown_level_is_ignored() -> None:
    before = discreet.level
    discreet.set_level("inventado")
    assert discreet.level == before


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://cdn.example.com/a.jpg", True),
        ("http://example.com/a.jpg", True),
        ("file:///etc/passwd", False),
        ("ftp://example.com/a.jpg", False),
        ("http://localhost/a.jpg", False),
        ("http://127.0.0.1/a.jpg", False),
        ("http://192.168.1.5/a.jpg", False),
        ("http://[::1]/a.jpg", False),
        ("http://[", False),
        ("", False),
    ],
)
def test_only_public_http_urls_are_fetched(url: str, ok: bool) -> None:
    assert allowed(url) is ok
    if not ok:
        assert thumbs.download(url) is None


def test_loader_fetches_once_and_signals(qtbot: QtBot, tmp_path: Path) -> None:
    calls: list[str] = []
    png = QImage(8, 8, QImage.Format.Format_RGB32)
    png.fill(QColor("red"))

    path = tmp_path / "p.png"
    assert png.save(str(path))
    data = path.read_bytes()

    def fetch(url: str) -> bytes | None:
        calls.append(url)
        return data

    own = ThumbLoader(fetch)
    assert own.get("http://x.test/p.png") is None
    assert own.get("http://x.test/p.png") is None  # segunda vez: no vuelve a pedir
    with qtbot.waitSignal(own.ready, timeout=3000):
        pass
    assert own.get("http://x.test/p.png") is not None
    assert calls == ["http://x.test/p.png"]


def test_failed_fetch_keeps_placeholder(qtbot: QtBot) -> None:
    own = ThumbLoader(lambda url: None)
    own.get("http://x.test/nada.png")
    qtbot.wait(300)
    assert own.get("http://x.test/nada.png") is None


# --- panel de análisis e Historial


def test_panel_thumbnail_follows_level_and_info(thumb: Thumbnail, qtbot: QtBot) -> None:
    from core.contracts import MediaInfo
    from ui.views.analysis_panel import AnalysisPanel

    panel = AnalysisPanel()
    qtbot.addWidget(panel)
    panel.resize(360, 700)
    panel.show_loading("http://x.test/v")
    assert panel.thumb.isHidden()
    info = MediaInfo(
        url="http://x.test/v",
        engine="ytdlp",
        title="Algo",
        thumbnails=["http://x.test/a.jpg"],
        variants=[],
    )
    panel.show_info("http://x.test/v", info, "/tmp")
    assert not panel.thumb.isHidden() and panel.thumb.url == "http://x.test/a.jpg"
    assert panel.thumb.height() == panel.thumb.heightForWidth(panel.thumb.width())
    shown = panel.thumb.shown()
    assert shown is not None and blocks(shown, 10) <= 32
    discreet.set_level("oculto")
    assert panel.thumb.shown() is None
    panel.thumb.set_revealed(True)
    assert panel.thumb.shown() is not None
    panel.show_loading("http://x.test/w")
    assert panel.thumb.isHidden() and panel.thumb.url is None


def test_history_column_hides_or_blurs_like_the_cards(
    thumb: Thumbnail, qtbot: QtBot
) -> None:
    from card_samples import download

    from ui.views.history import HistoryView

    view = HistoryView()
    qtbot.addWidget(view)
    view.resize(1100, 500)
    view.show()
    items = [
        download("a", thumbnail_url="http://x.test/a.jpg"),
        download("b", thumbnail_url="http://x.test/b.jpg"),
    ]
    view.show_page(items, 2, first=True)
    index = view.model.index(0, 0)
    assert index.data(Qt.ItemDataRole.UserRole) == "http://x.test/a.jpg"
    discreet.set_level("oculto")
    one = view.table.viewport().grab().toImage().copy(0, 0, 84, 48)
    items[0] = download("a", thumbnail_url="http://x.test/b.jpg")
    view.show_page(items, 2, first=True)
    two = view.table.viewport().grab().toImage().copy(0, 0, 84, 48)
    assert one == two  # oculto: dos imágenes distintas se ven igual
