"""Diálogos: se leen, copian y exportan; la confirmación está en español."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
from pytestqt.qtbot import QtBot

import strings
from ui import fonts, shell, theme
from ui.dialogs import Dialogs
from ui.widgets.text_dialogs import BulkDialog, LogDialog


@pytest.fixture(autouse=True)
def _style(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield
    theme.set_theme(theme.DARK)


def test_log_can_be_copied_and_saved(qtbot: QtBot, tmp_path: Path) -> None:
    dialog = LogDialog("línea 1\nERROR: algo")
    qtbot.addWidget(dialog)
    assert dialog.view.isReadOnly()
    dialog.copy.click()
    assert QGuiApplication.clipboard().text() == "línea 1\nERROR: algo"
    dialog.save(tmp_path / "r.txt")
    assert (tmp_path / "r.txt").read_text(encoding="utf-8").endswith("ERROR: algo")


def test_bulk_lists_and_marks_repeated(qtbot: QtBot) -> None:
    dialog = BulkDialog(["https://a.test/1", "https://a.test/2"], {"https://a.test/1"})
    qtbot.addWidget(dialog)
    assert dialog.items.item(0).text() == strings.UI_BULK_KNOWN.format(
        url="https://a.test/1"
    )
    assert dialog.items.item(1).text() == "https://a.test/2"
    assert dialog.summary.text() == strings.UI_BULK_SUMMARY.format(count=2, repeated=1)


@pytest.mark.parametrize("answer", [strings.UI_CONFIRM_YES, strings.UI_CONFIRM_NO])
def test_confirmation_is_dark_and_answers(
    qtbot: QtBot, qapp: QApplication, answer: str
) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    seen: list[QColor] = []

    def press() -> None:
        box = next(
            w
            for w in QApplication.topLevelWidgets()
            if isinstance(w, QMessageBox) and w.isVisible()
        )
        seen.append(box.grab().toImage().pixelColor(4, 4))
        next(b for b in box.buttons() if b.text() == answer).click()

    QTimer.singleShot(100, press)
    assert Dialogs(host).confirm_cancel("x") is (answer == strings.UI_CONFIRM_YES)
    assert seen[0].name() == QColor(theme.DARK.bg_surface).name()
