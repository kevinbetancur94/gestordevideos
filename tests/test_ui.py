"""Interfaz 2a: tema, contraste, reloj, iconos y shell."""

import dataclasses
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from ui import fonts, icons, nav, shell, theme
from ui.anim import AnimatedWidget, AnimationClock

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def window(qapp: QApplication, qtbot: QtBot, tmp_path: Path) -> Iterator[shell.Shell]:
    fonts.load()
    shell.setup(qapp)
    store = QSettings(str(tmp_path / "v.ini"), QSettings.Format.IniFormat)
    window = shell.Shell(store)
    qtbot.addWidget(window)
    window.show()
    yield window
    theme.set_theme(theme.DARK)


def luminance(color: str) -> float:
    def channel(value: float) -> float:
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    parsed = QColor(color)
    red, green, blue = (
        channel(v) for v in (parsed.redF(), parsed.greenF(), parsed.blueF())
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, two: str) -> float:
    high, low = sorted((luminance(one), luminance(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_contrast() -> None:
    colors = theme.DARK
    for background in (colors.bg_base, colors.bg_surface, colors.bg_elevated):
        assert contrast(colors.text_primary, background) >= 4.5
        assert contrast(colors.text_secondary, background) >= 4.5
        assert contrast(colors.text_muted, background) >= 3
    assert contrast(colors.accent, colors.bg_surface) >= 4.5


def pixel(widget: QWidget, x: int, y: int) -> str:
    image = widget.grab().toImage()
    ratio = image.devicePixelRatio()
    return image.pixelColor(QPoint(int(x * ratio), int(y * ratio))).name().upper()


def test_theme_change_repaints_without_rebuilding(window: shell.Shell) -> None:
    views, button = window.views, window.sidebar.buttons[0]
    middle = button.height() // 2
    assert pixel(button, 1, middle) == theme.DARK.accent
    assert pixel(window, 200, 100) == theme.DARK.bg_base
    assert pixel(window.sidebar, 2, 500) == theme.DARK.bg_surface
    other = dataclasses.replace(
        theme.DARK, bg_base="#F0F0F0", bg_surface="#E0E0E0", accent="#00D290"
    )
    theme.set_theme(other)
    QApplication.processEvents()
    assert window.views is views and window.sidebar.buttons[0] is button
    assert pixel(button, 1, middle) == other.accent
    assert pixel(window, 200, 100) == other.bg_base
    assert pixel(window.sidebar, 2, 500) == other.bg_surface


def test_navigation(window: shell.Shell) -> None:
    window.sidebar.buttons[2].click()
    assert window.views.currentIndex() == 2
    window.sidebar.select(nav.SETTINGS)
    assert window.views.currentIndex() == nav.SETTINGS
    assert window.sidebar.buttons[nav.SETTINGS].isChecked()
    window.sidebar.buttons[1].set_badge(2)
    assert "2" in window.sidebar.buttons[1].accessibleName()


def test_geometry_is_remembered(window: shell.Shell, qtbot: QtBot) -> None:
    # La pantalla offscreen mide 800x800 y Qt recorta el ancho al restaurar.
    window.resize(1024, 700)
    window.close()
    again = shell.Shell(window.store)
    qtbot.addWidget(again)
    assert (again.width(), again.height()) == (1024, 700)


def test_low_space_is_flagged(window: shell.Shell) -> None:
    window.status.update_values(free_bytes=4 * 10**9)
    assert window.status.free.property("level") == "warning"
    window.status.update_values(free_bytes=50 * 10**9)
    assert window.status.free.property("level") == ""


def test_clock_only_runs_with_visible_animation(qtbot: QtBot) -> None:
    clock = AnimationClock()
    widget = AnimatedWidget(clock)
    qtbot.addWidget(widget)
    assert not clock.is_running()
    widget.show()
    assert clock.is_running()
    widget.set_animating(False)
    assert not clock.is_running()
    widget.set_animating(True)
    clock.set_paused(True)
    assert not clock.is_running()
    clock.set_paused(False)
    widget.hide()
    assert not clock.is_running()


def test_icons_take_color_and_scale(qapp: QApplication) -> None:
    image = icons.pixmap("download", "#00FF00", 24, 1.5)
    assert image.width() == 36 and image.devicePixelRatio() == 1.5
    data = image.toImage()
    colors = {
        data.pixelColor(x, y).name()
        for x in range(36)
        for y in range(36)
        if data.pixelColor(x, y).alpha() == 255
    }
    assert colors == {"#00ff00"}


def test_fonts_and_fallback(qapp: QApplication, tmp_path: Path) -> None:
    assert {"Inter", "JetBrains Mono"} <= fonts.load()
    assert fonts.load(tmp_path) == set()


@pytest.mark.parametrize("factor", ["1.0", "1.25", "1.5"])
def test_smoke(factor: str, tmp_path: Path) -> None:
    env = os.environ | {"QT_QPA_PLATFORM": "offscreen", "QT_SCALE_FACTOR": factor}
    done = subprocess.run(
        [sys.executable, "-m", "app", "--smoke-ui"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    assert done.stderr == ""
