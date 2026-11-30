"""Barra de comando y detección de URLs."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QDropEvent, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

import strings
from ui import fonts, shell, theme
from ui.metrics import Metrics
from ui.urls import extract_urls, is_valid_url, looks_valid, read_urls_file
from ui.widgets.command_bar import CommandBar


@pytest.fixture(autouse=True)
def _style(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield
    theme.set_theme(theme.DARK)


def test_extract_urls_keeps_order_drops_repeats_and_trailing_punctuation() -> None:
    text = "mira https://a.test/x, luego (https://b.test/y). Otra vez https://a.test/x"
    assert extract_urls(text) == ["https://a.test/x", "https://b.test/y"]
    assert extract_urls("ftp://a.test javascript:alert(1) hola") == []


@pytest.mark.parametrize(
    ("value", "valid"),
    [
        ("https://a.test/x?y=1", True),
        ("http://127.0.0.1:8080/", True),
        ("https://", False),
        ("a.test/x", False),
        ("https://a.test/x y", False),
        ("file:///etc/passwd", False),
        ("", False),
        ("http://[", False),
        ("https://[::1", False),
        ("https://[::1]/x", True),
    ],
)
def test_is_valid_url(value: str, valid: bool) -> None:
    assert is_valid_url(value) is valid


def test_half_typed_brackets_are_flagged_instead_of_raising(qtbot: QtBot) -> None:
    assert extract_urls("https://[ https://a.test/1") == ["https://a.test/1"]
    bar = make_bar(qtbot)
    with qtbot.capture_exceptions() as errors:
        bar.field.setText("http://[")
        bar.submit()
    assert not errors
    assert bar.field.property("invalid") is True


def test_looks_valid_accepts_empty_and_lists_but_not_mixed_text() -> None:
    assert looks_valid("")
    assert looks_valid("https://a.test/1\nhttps://b.test/2")
    assert not looks_valid("hola https://a.test/1")


def test_read_urls_file(tmp_path: Path) -> None:
    good = tmp_path / "lista.txt"
    good.write_text("https://a.test/1\nruido\nhttps://b.test/2\n", encoding="utf-8")
    assert read_urls_file(str(good)) == ["https://a.test/1", "https://b.test/2"]
    assert read_urls_file(str(tmp_path / "no-existe.txt")) == []
    huge = tmp_path / "enorme.txt"
    huge.write_bytes(b"https://a.test/1\n" * 100_000)
    assert read_urls_file(str(huge)) == []


def make_bar(qtbot: QtBot) -> CommandBar:
    bar = CommandBar()
    qtbot.addWidget(bar)
    bar.resize(700, Metrics.COMMAND_H)
    bar.show()
    return bar


def test_placeholder_and_geometry(qtbot: QtBot) -> None:
    bar = make_bar(qtbot)
    assert bar.field.placeholderText() == strings.UI_COMMAND_PLACEHOLDER
    assert bar.field.height() == bar.button.height() == Metrics.COMMAND_H
    assert bar.button.text() == strings.UI_ANALYZE


def test_one_url_is_analyzed_and_the_field_clears(qtbot: QtBot) -> None:
    bar = make_bar(qtbot)
    with qtbot.waitSignal(bar.analyze) as caught:
        bar.field.setText("  https://a.test/video  ")
        QTest.keyClick(bar.field, Qt.Key.Key_Return)
    assert caught.args == ["https://a.test/video"]
    assert bar.field.text() == ""


def test_several_urls_go_to_bulk(qtbot: QtBot) -> None:
    bar = make_bar(qtbot)
    with qtbot.waitSignal(bar.bulk) as caught:
        bar.field.setText("https://a.test/1 https://b.test/2")
        bar.button.click()
    assert caught.args == [["https://a.test/1", "https://b.test/2"]]


def test_invalid_text_is_flagged_and_not_sent(qtbot: QtBot) -> None:
    bar = make_bar(qtbot)
    sent: list[object] = []
    bar.analyze.connect(sent.append)
    bar.bulk.connect(sent.append)
    bar.field.setText("esto no es una url")
    assert bar.field.property("invalid") is True
    bar.button.click()
    assert not sent
    assert bar.field.text() == "esto no es una url"
    bar.field.clear()
    assert bar.field.property("invalid") is False


def border(bar: CommandBar) -> QColor:
    image = bar.field.grab().toImage()
    ratio = image.devicePixelRatio()
    return image.pixelColor(QPoint(1, int(bar.field.height() * ratio / 2)))


def test_invalid_border_is_amber_and_follows_the_theme(qtbot: QtBot) -> None:
    bar = make_bar(qtbot)
    bar.field.clearFocus()
    bar.field.setText("nada")
    got, want = border(bar), QColor(theme.DARK.warning)
    assert abs(got.red() - want.red()) < 12
    assert abs(got.green() - want.green()) < 12
    bar.field.clear()
    got = border(bar)
    assert abs(got.red() - QColor(theme.DARK.border).red()) < 12


def test_pasting_several_urls_opens_bulk_instead_of_inserting(qtbot: QtBot) -> None:
    bar = make_bar(qtbot)
    QGuiApplication.clipboard().setText("https://a.test/1\nhttps://b.test/2\n")
    bar.field.setFocus()
    with qtbot.waitSignal(bar.bulk) as caught:
        QTest.keyClick(bar.field, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    assert caught.args == [["https://a.test/1", "https://b.test/2"]]
    assert bar.field.text() == ""


def test_pasting_one_url_inserts_it(qtbot: QtBot) -> None:
    bar = make_bar(qtbot)
    QGuiApplication.clipboard().setText("https://a.test/1")
    bar.field.setFocus()
    QTest.keyClick(bar.field, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    assert bar.field.text() == "https://a.test/1"


def drop(bar: CommandBar, mime: QMimeData) -> None:
    event = QDropEvent(
        QPointF(5, 5),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    bar.field.dropEvent(event)


def test_dropping_a_txt_file_sends_its_urls(qtbot: QtBot, tmp_path: Path) -> None:
    bar = make_bar(qtbot)
    file = tmp_path / "urls.txt"
    file.write_text("https://a.test/1\nhttps://b.test/2\n", encoding="utf-8")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(file))])
    with qtbot.waitSignal(bar.bulk) as caught:
        drop(bar, mime)
    assert caught.args == [["https://a.test/1", "https://b.test/2"]]


def test_dropping_text_with_one_url_fills_the_field(qtbot: QtBot) -> None:
    bar = make_bar(qtbot)
    mime = QMimeData()
    mime.setText("mira esto: https://a.test/1")
    drop(bar, mime)
    assert bar.field.text() == "https://a.test/1"
    other = QMimeData()
    other.setText("sin enlaces")
    drop(bar, other)
    assert bar.field.property("invalid") is True


def test_focus_field_selects_everything(qtbot: QtBot) -> None:
    bar = make_bar(qtbot)
    bar.field.setText("https://a.test/1")
    bar.activateWindow()
    qtbot.waitActive(bar)
    bar.focus_field()
    qtbot.waitUntil(bar.field.hasFocus, timeout=2000)
    assert bar.field.selectedText() == "https://a.test/1"
