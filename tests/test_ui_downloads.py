"""Vista Descargas: tarjetas, chips, límite, limpieza y teclado."""

import dataclasses
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from card_samples import PROGRESS, download, failed
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

import strings
from core.api_schema import Download, DownloadEvent, ProgressEvent, RemovedEvent
from core.contracts import ErrorCode, JobState
from ui import fonts, shell, theme
from ui.anim import AnimationClock
from ui.metrics import Metrics
from ui.state import DownloadListModel, Filter
from ui.views.downloads import DownloadsView
from ui.widgets.download_card import DownloadCard

NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _style(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield
    theme.set_theme(theme.DARK)


def at(minutes: int) -> datetime:
    return NOW + timedelta(minutes=minutes)


def make(qtbot: QtBot) -> tuple[DownloadsView, DownloadListModel]:
    model = DownloadListModel()
    view = DownloadsView(model, AnimationClock())
    qtbot.addWidget(view)
    view.resize(1000, 700)
    view.show()
    return view, model


def shown_ids(view: DownloadsView) -> list[str]:
    """Ids de las tarjetas en el orden en que están en el diseño."""
    found = []
    for index in range(view.rows.count()):
        item = view.rows.itemAt(index)
        widget = item.widget() if item else None
        if isinstance(widget, DownloadCard):
            found.append(widget.id)
    return found


def sample() -> list[Download]:
    return [
        download("run", created_at=at(1)),
        download("wait", state=JobState.QUEUED, progress=None, created_at=at(2)),
        download("off", state=JobState.QUEUED, paused=True, created_at=at(3)),
        download("done", state=JobState.COMPLETED, progress=None, created_at=at(4)),
        failed(ErrorCode.NETWORK, "bad").model_copy(update={"created_at": at(5)}),
        download("gone", state=JobState.CANCELED, progress=None, created_at=at(6)),
        download("hid", dismissed=True, created_at=at(7)),
    ]


def test_empty_view_shows_the_empty_state(qtbot: QtBot) -> None:
    view, _ = make(qtbot)
    assert view.empty.isVisible() and not view.scroller.isVisible()
    assert view.empty.title.text() == strings.UI_EMPTY_DOWNLOADS
    assert not view.clear.isVisible()
    assert all(chip.count == 0 for chip in view.chips.chips.values())


def test_lists_only_what_belongs_newest_first(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load(sample())
    assert not view.empty.isVisible() and view.scroller.isVisible()
    assert set(view.cards) == {"run", "wait", "off", "done", "bad"}
    assert shown_ids(view) == ["bad", "done", "off", "wait", "run"]
    counts = {f: c.count for f, c in view.chips.chips.items()}
    assert counts == {
        Filter.ALL: 5,
        Filter.ACTIVE: 1,
        Filter.QUEUED: 2,
        Filter.COMPLETED: 1,
        Filter.FAILED: 1,
    }
    assert view.clear.isVisible()


def test_chips_filter_the_list_and_reset_the_page(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load(sample())
    view.chips.chips[Filter.QUEUED].click()
    assert set(view.cards) == {"wait", "off"}
    view.chips.chips[Filter.FAILED].click()
    assert set(view.cards) == {"bad"}
    view.chips.chips[Filter.ALL].click()
    assert len(view.cards) == 5
    assert view.filter is Filter.ALL


def test_progress_updates_one_card_after_the_flush(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load([download("run")])
    card = view.cards["run"]
    assert card.percent.text() == "63%"
    half = PROGRESS.model_copy(update={"downloaded_bytes": 206_000_000})
    model.apply(ProgressEvent(id="run", progress=half))
    assert card.percent.text() == "63%"  # aún no avisó: se agrupa
    qtbot.waitUntil(lambda: card.percent.text() == "50%", timeout=2000)


def test_state_events_add_move_and_remove_cards(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load([download("a", created_at=at(1))])
    model.apply(DownloadEvent(download=download("b", created_at=at(2))))
    assert set(view.cards) == {"a", "b"}
    finished = download("a", state=JobState.COMPLETED, progress=None, created_at=at(1))
    model.apply(DownloadEvent(download=finished))
    assert view.chips.chips[Filter.COMPLETED].count == 1
    model.apply(RemovedEvent(id="b"))
    assert set(view.cards) == {"a"}


def test_paged_list_and_show_more(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load([download(f"d{n:03}", created_at=at(n)) for n in range(60)])
    assert len(view.cards) == Metrics.LIST_PAGE == 50
    assert view.more.isVisible()
    assert view.more.text() == strings.UI_SHOW_MORE.format(count=10)
    view.more.click()
    assert len(view.cards) == 60
    assert not view.more.isVisible()


def test_clear_completed_hides_them_but_keeps_other_cards(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load(sample())
    assert view.clear_failed_btn.isVisible()
    cleared: list[bool] = []
    view.clear_failed.connect(lambda: cleared.append(True))
    view.clear_failed_btn.click()
    assert cleared == [True]
    view.clear.click()
    assert "done" not in view.cards and "run" in view.cards
    assert not view.clear.isVisible()
    assert view.chips.chips[Filter.COMPLETED].count == 0


def test_card_actions_and_command_bar_pass_through(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load([download("run")])
    sent: list[tuple[str, str]] = []
    view.action.connect(lambda id, name: sent.append((id, name)))
    view.cards["run"].triggered.emit("run", "pause")
    assert sent == [("run", "pause")]
    with qtbot.waitSignal(view.analyze) as caught:
        view.bar.field.setText("https://a.test/1")
        view.bar.submit()
    assert caught.args == ["https://a.test/1"]


def focus(view: DownloadsView, qtbot: QtBot, id: str) -> None:
    view.activateWindow()
    qtbot.waitActive(view)
    view.cards[id].setFocus()
    qtbot.waitUntil(view.cards[id].hasFocus, timeout=2000)


def test_space_toggles_pause_and_delete_cancels(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load([download("run"), download("off", state=JobState.QUEUED, paused=True)])
    sent: list[tuple[str, str]] = []
    view.action.connect(lambda id, name: sent.append((id, name)))
    focus(view, qtbot, "run")
    QTest.keyClick(view.cards["run"], Qt.Key.Key_Space)
    QTest.keyClick(view.cards["run"], Qt.Key.Key_Delete)
    focus(view, qtbot, "off")
    QTest.keyClick(view.cards["off"], Qt.Key.Key_Space)
    assert sent == [("run", "pause"), ("run", "cancel"), ("off", "resume")]


def test_keys_do_nothing_on_a_completed_card(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load([download("done", state=JobState.COMPLETED, progress=None)])
    sent: list[object] = []
    view.action.connect(lambda *args: sent.append(args))
    focus(view, qtbot, "done")
    QTest.keyClick(view.cards["done"], Qt.Key.Key_Space)
    QTest.keyClick(view.cards["done"], Qt.Key.Key_Delete)
    assert not sent


def pixel(widget: QWidget, x: int, y: int) -> QColor:
    image = widget.grab().toImage()
    ratio = image.devicePixelRatio()
    return QColor(image.pixelColor(QPoint(int(x * ratio), int(y * ratio))))


def test_selected_chip_is_filled_and_follows_the_theme(qtbot: QtBot) -> None:
    view, _ = make(qtbot)
    chip = view.chips.chips[Filter.ALL]
    other = view.chips.chips[Filter.FAILED]
    inside = (chip.width() // 2, Metrics.CHIP_H - 4)
    assert pixel(chip, *inside).name().lower() == theme.DARK.bg_elevated.lower()
    assert pixel(other, *inside).name().lower() != theme.DARK.bg_elevated.lower()
    changed = dataclasses.replace(theme.DARK, bg_elevated="#223344")
    theme.set_theme(changed)
    QApplication.processEvents()
    assert pixel(chip, *inside).name().lower() == "#223344"


def test_chip_names_are_accessible_with_their_count(qtbot: QtBot) -> None:
    view, model = make(qtbot)
    model.load(sample())
    name = view.chips.chips[Filter.QUEUED].accessibleName()
    assert name == strings.UI_FILTER_NAME.format(name=strings.UI_FILTER_QUEUED, count=2)
