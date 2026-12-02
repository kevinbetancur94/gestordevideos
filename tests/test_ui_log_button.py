"""Botón de registro de la tarjeta: solo icono, para que quepa a 588 px."""

import dataclasses
from collections.abc import Iterator

import pytest
from card_samples import failed
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_ui_card import card_for

import strings
from core.contracts import ErrorCode
from ui import fonts, shell, theme
from ui.widgets.error_actions import Action, ErrorActions

NARROWEST = 588
# Margen para tipografías más anchas (en Windows el mismo texto ocupó ~13 px más).
SLACK = 20


@pytest.fixture(autouse=True)
def _style(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield
    theme.set_theme(theme.DARK)


def test_card_log_button_is_icon_only_with_name_and_tooltip(qtbot: QtBot) -> None:
    card = card_for(qtbot, failed(ErrorCode.NETWORK, "n"))
    button = card.errors.buttons[Action.LOG]
    assert button.text() == ""
    assert button.toolTip() == button.accessibleName() == strings.UI_ACTION_LOG
    assert not button.icon().isNull()
    got: list[tuple[str, str]] = []
    card.triggered.connect(lambda id, action: got.append((id, action)))
    button.click()
    assert got == [("n", Action.LOG.value)]


def test_default_error_actions_keep_the_text_label(qtbot: QtBot) -> None:
    row = ErrorActions()
    qtbot.addWidget(row)
    row.set_code(ErrorCode.NETWORK)
    button = row.buttons[Action.LOG]
    assert button.text() == strings.UI_ACTION_LOG and button.icon().isNull()


@pytest.mark.parametrize("code", list(ErrorCode))
def test_every_error_card_leaves_room_at_the_narrowest_width(
    qtbot: QtBot, code: ErrorCode
) -> None:
    card = card_for(qtbot, failed(code, "x"), NARROWEST)
    assert card.minimumSizeHint().width() <= NARROWEST - SLACK, code


def test_the_icon_follows_the_theme(qtbot: QtBot) -> None:
    card = card_for(qtbot, failed(ErrorCode.NETWORK, "n"))
    button = card.errors.buttons[Action.LOG]

    def ink() -> set[str]:
        image = button.icon().pixmap(14, 14).toImage()
        return {
            image.pixelColor(x, y).name()
            for x in range(image.width())
            for y in range(image.height())
            if image.pixelColor(x, y).alpha() > 250
        }

    before = ink()
    theme.set_theme(dataclasses.replace(theme.DARK, text_primary="#10C0FF"))
    QApplication.processEvents()
    after = ink()
    assert before and after and before != after
