"""Widgets de la 2b: píldora, barra de progreso y sparkline."""

import dataclasses
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

import strings
from core.contracts import JobState
from ui import fonts, shell, theme
from ui.anim import AnimationClock
from ui.metrics import Metrics
from ui.widgets.progress_bar import ProgressBar
from ui.widgets.sparkline import Sparkline
from ui.widgets.status_pill import StatusPill, Tone, label_of, tone_of


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield
    theme.set_theme(theme.DARK)


def pixel(widget: QWidget, x: int, y: int) -> QColor:
    image = widget.grab().toImage()
    ratio = image.devicePixelRatio()
    return image.pixelColor(QPoint(int(x * ratio), int(y * ratio)))


def near(one: QColor, two: str, tolerance: int = 6) -> bool:
    other = QColor(two)
    return (
        abs(one.red() - other.red()) <= tolerance
        and abs(one.green() - other.green()) <= tolerance
        and abs(one.blue() - other.blue()) <= tolerance
    )


@pytest.mark.parametrize(
    ("state", "paused", "tone"),
    [
        (JobState.DOWNLOADING, False, Tone.ACTIVE),
        (JobState.RESOLVING, False, Tone.ACTIVE),
        (JobState.PROCESSING, False, Tone.PROCESSING),
        (JobState.COMPLETED, False, Tone.DONE),
        (JobState.FAILED, False, Tone.FAILED),
        (JobState.QUEUED, False, Tone.MUTED),
        (JobState.CANCELED, False, Tone.MUTED),
        (JobState.DOWNLOADING, True, Tone.MUTED),
    ],
)
def test_tone_follows_the_state_map(state: JobState, paused: bool, tone: Tone) -> None:
    assert tone_of(state, paused) is tone


def test_every_state_has_a_label_from_strings() -> None:
    texts = {label_of(state) for state in JobState}
    assert len(texts) == len(JobState)
    assert label_of(JobState.DOWNLOADING, paused=True) == strings.UI_STATE_PAUSED
    assert label_of(JobState.DOWNLOADING, live=True) == strings.UI_STATE_LIVE
    assert label_of(JobState.COMPLETED, live=True) == strings.UI_STATE_COMPLETED


def test_pill_fits_its_text_and_changes_color_with_the_theme(qtbot: QtBot) -> None:
    pill = StatusPill()
    qtbot.addWidget(pill)
    pill.set_state(JobState.FAILED)
    pill.show()
    assert pill.label == strings.UI_STATE_FAILED
    assert pill.height() == Metrics.PILL_H
    assert pill.width() >= pill.fontMetrics().horizontalAdvance(pill.label)
    before = pixel(pill, 1, pill.height() // 2)
    other = dataclasses.replace(theme.DARK, warning="#00AA33")
    theme.set_theme(other)
    QApplication.processEvents()
    assert pixel(pill, 1, pill.height() // 2) != before


def make_bar(qtbot: QtBot, width: int = 200) -> tuple[ProgressBar, AnimationClock]:
    clock = AnimationClock()
    bar = ProgressBar(clock)
    qtbot.addWidget(bar)
    bar.resize(width, Metrics.BAR_H)
    return bar, clock


def test_bar_is_six_pixels_and_paints_track_and_gradient(qtbot: QtBot) -> None:
    bar, _ = make_bar(qtbot)
    bar.set_progress(0.5, Tone.ACTIVE)
    bar.show()
    assert bar.height() == Metrics.BAR_H == 6
    middle = Metrics.BAR_H // 2
    assert near(pixel(bar, 150, middle), theme.DARK.border)
    left, right = pixel(bar, 6, middle), pixel(bar, 94, middle)
    assert left != right  # el degradado cambia de izquierda a derecha


def test_processing_is_flat_violet_without_glow(qtbot: QtBot) -> None:
    bar, clock = make_bar(qtbot)
    bar.set_progress(0.6, Tone.PROCESSING)
    bar.show()
    middle = Metrics.BAR_H // 2
    assert near(pixel(bar, 20, middle), theme.DARK.violet)
    assert near(pixel(bar, 100, middle), theme.DARK.violet)
    assert not clock.is_running()


def test_bar_changes_color_with_the_theme_without_rebuilding(qtbot: QtBot) -> None:
    bar, _ = make_bar(qtbot)
    bar.set_progress(1.0, Tone.DONE)
    bar.show()
    middle = Metrics.BAR_H // 2
    assert near(pixel(bar, 100, middle), theme.DARK.success)
    other = dataclasses.replace(theme.DARK, success="#2040FF")
    theme.set_theme(other)
    QApplication.processEvents()
    assert near(pixel(bar, 100, middle), other.success)


def test_clock_runs_only_while_the_glow_is_visible(qtbot: QtBot) -> None:
    bar, clock = make_bar(qtbot)
    assert not clock.is_running()
    bar.set_progress(0.4, Tone.ACTIVE)
    bar.show()
    assert clock.is_running()
    bar.set_progress(0.4, Tone.MUTED)
    assert not clock.is_running()
    bar.set_progress(0.4, Tone.ACTIVE)
    assert clock.is_running()
    bar.hide()
    assert not clock.is_running()
    bar.show()
    bar.set_progress(0.0, Tone.ACTIVE)  # aún no hay nada que recorrer
    assert not clock.is_running()
    bar.set_progress(None, Tone.ACTIVE)  # sin porcentaje: el tramo va y viene
    assert clock.is_running()


def test_bar_clamps_the_value(qtbot: QtBot) -> None:
    bar, _ = make_bar(qtbot)
    bar.set_progress(7, Tone.ACTIVE)
    assert bar.value == 1.0
    bar.set_progress(-1, Tone.ACTIVE)
    assert bar.value == 0.0


def accent_found(widget: QWidget, color: str) -> bool:
    image = widget.grab().toImage()
    for y in range(image.height()):
        for x in range(image.width()):
            if (
                near(image.pixelColor(x, y), color, 12)
                and image.pixelColor(x, y).alpha() > 250
            ):
                return True
    return False


def test_sparkline_geometry_and_samples(qtbot: QtBot) -> None:
    line = Sparkline()
    qtbot.addWidget(line)
    assert (line.width(), line.height()) == (80, 18)
    line.set_samples([float(n) for n in range(100)])
    assert len(line.samples) == Metrics.SPARK_SAMPLES == 60
    assert line.samples[-1] == 99.0
    line.set_samples([-5.0, 3.0])
    assert line.samples == [0.0, 3.0]


def test_sparkline_draws_only_with_two_samples_and_follows_the_theme(
    qtbot: QtBot,
) -> None:
    line = Sparkline()
    qtbot.addWidget(line)
    line.show()
    line.set_samples([5.0])
    assert not accent_found(line, theme.DARK.accent)
    line.set_samples([5.0] * 10)
    assert accent_found(line, theme.DARK.accent)
    other = dataclasses.replace(theme.DARK, accent="#10C0FF")
    theme.set_theme(other)
    QApplication.processEvents()
    assert accent_found(line, other.accent)
    assert not accent_found(line, theme.DARK.accent)
