"""Tarjeta de descarga, mapa de errores y modelo."""

from collections.abc import Iterator
from itertools import combinations

import pytest
import shiboken6
from card_samples import PROGRESS, STATES, download, failed
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

import strings
from core.api_schema import Download, DownloadEvent, ProgressEvent, RemovedEvent
from core.contracts import ErrorCode, JobState
from ui import fonts, shell
from ui.anim import AnimatedWidget, AnimationClock
from ui.state import DownloadListModel, Filter
from ui.widgets.download_card import DownloadCard
from ui.widgets.error_actions import Action, actions_for

EVERY = [*STATES.values(), *(failed(code) for code in ErrorCode)]


@pytest.fixture(autouse=True)
def _style(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield


def card_for(qtbot: QtBot, item: Download, width: int = 800) -> DownloadCard:
    card = DownloadCard(AnimationClock(QApplication.instance()))
    qtbot.addWidget(card)
    card.update_from(item, [1.0, 3.0, 2.0])
    card.resize(width, 112)
    card.show()
    card.toolbar.reveal(True)
    QApplication.processEvents()
    return card


def problems(card: DownloadCard) -> list[str]:
    found = []
    for parent in [card, *card.findChildren(QWidget)]:
        children = [
            c for c in parent.children() if isinstance(c, QWidget) and c.isVisible()
        ]
        for child in children:
            name = type(child).__name__
            if not parent.rect().contains(child.geometry()):
                found.append(f"{name} fuera de {type(parent).__name__}")
            need = child.minimumSizeHint()
            if child.width() < need.width():
                found.append(f"{name} recortado: {child.width()} < {need.width()}")
        for one, two in combinations(children, 2):
            if one.geometry().intersects(two.geometry()):
                found.append(f"{type(one).__name__} solapa {type(two).__name__}")
    return found


@pytest.mark.parametrize("width", [588, 800, 1200])
def test_geometry(qtbot: QtBot, width: int) -> None:
    for item in EVERY:
        card = card_for(qtbot, item, width)
        label = item.error.code if item.error else (item.state, item.is_live)
        assert card.sizeHint().height() == card.height() == 112
        assert card.width() == width, label
        assert not problems(card), (label, problems(card))
        card.hide()


EXPECTED = {
    ErrorCode.LOGIN_REQUIRED: [Action.IMPORT_COOKIES, Action.LOGIN_IN_CAPTURE],
    ErrorCode.FORBIDDEN_REFERER: [Action.EDIT_HEADERS],
    ErrorCode.TOKEN_EXPIRED: [Action.RERESOLVE],
    ErrorCode.DRM: [],
    ErrorCode.FFMPEG_MISSING: [Action.SHOW_INSTRUCTIONS],
    ErrorCode.DISK_FULL: [Action.CHANGE_FOLDER],
    ErrorCode.EXTRACTOR_OUTDATED: [Action.UPDATE_YTDLP],
    ErrorCode.INTEGRITY_FAILED: [Action.RETRY, Action.KEEP_PARTIAL],
}


@pytest.mark.parametrize("code", EXPECTED)
def test_error_actions(qtbot: QtBot, code: ErrorCode) -> None:
    card = card_for(qtbot, failed(code))
    wanted = [*EXPECTED[code], Action.LOG, Action.DISMISS]
    assert list(card.errors.buttons) == wanted
    sent: list[tuple[str, str]] = []
    card.triggered.connect(lambda id, action: sent.append((id, action)))
    card.errors.buttons[Action.DISMISS].click()
    assert sent == [("f", "dismiss")]
    assert card.message.full == strings.UI_ERRORS[code]


def test_every_code_has_text_and_actions() -> None:
    for code in ErrorCode:
        assert strings.UI_ERRORS[code] and actions_for(code)[-1] is Action.DISMISS


def test_variants(qtbot: QtBot) -> None:
    card = card_for(qtbot, STATES["descargando"])
    assert card.spark.isVisible() and card.percent.text() == "63%"
    assert card.status.text() == "12.4 MB/s · ETA 3:12"
    assert card.toolbar.wanted == (Action.PAUSE, Action.CANCEL)
    card.update_from(STATES["en-vivo"])
    assert card.rec.isVisible() and card.stop.isVisible()
    assert card.status.text() == "1:02:05 · 260 MB"
    assert not card.bar.isVisible() and not card.spark.isVisible()
    card.update_from(STATES["completada"])
    assert card.toolbar.wanted == (Action.OPEN_FOLDER, Action.PLAY)
    assert card.percent.text() == "100%" and not card.rec.isVisible()


def test_actions_hidden_until_hover_or_focus(qtbot: QtBot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    other = QLineEdit()
    card = DownloadCard(AnimationClock(QApplication.instance()))
    layout.addWidget(other)
    layout.addWidget(card)
    card.update_from(STATES["descargando"])
    host.resize(800, 200)
    host.show()
    host.activateWindow()
    other.setFocus()
    card.toolbar.reveal(False)
    QApplication.processEvents()
    button = card.toolbar.buttons[Action.PAUSE]
    width = card.title.width()
    assert not button.isVisible()
    card.setFocus()
    QApplication.processEvents()
    assert button.isVisible() and card.title.width() == width
    button.setFocus()  # el foco pasa a un botón: siguen a la vista
    QApplication.processEvents()
    assert button.isVisible()
    other.setFocus()
    qtbot.waitUntil(lambda: card.toolbar.revealed == card.underMouse())


def test_title_is_plain_text(qtbot: QtBot) -> None:
    card = card_for(qtbot, download(title="<b>no soy HTML</b>"))
    assert card.title.text() == "<b>no soy HTML</b>"


def test_model_filters_and_counts(qapp: QApplication) -> None:
    model = DownloadListModel()
    model.load(
        [
            download("a"),
            download("b", state=JobState.QUEUED, paused=True),
            download("c", state=JobState.COMPLETED),
            failed(ErrorCode.NETWORK, "d"),
            failed(ErrorCode.NETWORK, "e").model_copy(update={"dismissed": True}),
            download("g", state=JobState.CANCELED),
        ]
    )
    counts = model.counts()
    assert [counts[f] for f in Filter] == [4, 1, 1, 1, 1]
    model.clear_completed()
    assert model.counts()[Filter.COMPLETED] == 0
    model.apply(RemovedEvent(id="d"))
    assert model.get("d") is None


def test_model_keeps_only_recent_completed(qapp: QApplication) -> None:
    model = DownloadListModel()
    model.load(download(str(n), state=JobState.COMPLETED) for n in range(30))
    assert len(model.visible()) == 20


def test_model_groups_progress_and_samples_once_per_second(qtbot: QtBot) -> None:
    now = [0.0]
    model = DownloadListModel(now=lambda: now[0])
    model.load([download("a", progress=None)])
    seen: list[str] = []
    model.changed.connect(seen.append)
    for step in range(10):
        now[0] = step * 0.25
        model.apply(ProgressEvent(id="a", progress=PROGRESS))
    assert seen == []
    qtbot.waitUntil(lambda: seen == ["a"], timeout=2000)
    assert len(model.samples("a")) == 3
    assert model.total_speed() == 12_400_000 and model.active_count() == 1
    # Un cambio de estado avisa al momento y conserva el último progreso.
    model.apply(DownloadEvent(download=download("a", progress=None)))
    current = model.get("a")
    assert seen == ["a", "a"] and current and current.progress == PROGRESS


def test_widget_outliving_the_clock_is_harmless(qtbot: QtBot) -> None:
    clock = AnimationClock()
    widget = AnimatedWidget(clock)
    widget.show()
    with qtbot.capture_exceptions() as errors:
        shiboken6.delete(clock)
        shiboken6.delete(widget)
        QApplication.processEvents()
    assert not errors
