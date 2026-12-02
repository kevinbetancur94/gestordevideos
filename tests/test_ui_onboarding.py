"""Primer arranque: estado guardado, herramientas y recorrido de los tres pasos."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

import strings
from core.api_schema import Health
from ui import first_run, fonts, shell, theme
from ui.first_run import Tools
from ui.views.onboarding import FOLDER, LEGAL, TOOLS, OnboardingView


def store(path: Path) -> QSettings:
    return QSettings(str(path / "ventana.ini"), QSettings.Format.IniFormat)


def test_first_run_is_needed_until_the_legal_notice_is_accepted(tmp_path: Path) -> None:
    first = store(tmp_path)
    assert first_run.needs_onboarding(first)
    first_run.mark_done(first)
    assert not first_run.needs_onboarding(first)
    assert not first_run.needs_onboarding(store(tmp_path))  # sobrevive al reinicio


def test_an_older_or_broken_acceptance_asks_again(tmp_path: Path) -> None:
    old = store(tmp_path)
    old.setValue(first_run.LEGAL_KEY, first_run.LEGAL_VERSION - 1)
    assert first_run.needs_onboarding(old)
    old.setValue(first_run.LEGAL_KEY, "no es un número")
    assert first_run.needs_onboarding(old)


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        ("win32", strings.UI_OB_INSTALL_WIN),
        ("darwin", strings.UI_OB_INSTALL_MAC),
        ("linux", strings.UI_OB_INSTALL_LINUX),
    ],
)
def test_install_hint_follows_the_platform(platform: str, expected: str) -> None:
    assert first_run.install_hint(platform) == expected


def test_tools_ok_and_missing() -> None:
    assert Tools("6.1", "6.1").ok
    both = Tools(None, None)
    assert not both.ok and both.missing == ["ffmpeg", "ffprobe"]
    assert Tools("6.1", None).missing == ["ffprobe"]


def test_tools_come_from_the_health_report() -> None:
    health = Health(
        app_version="1",
        ytdlp_version="2026.11.23",
        ffmpeg_version="6.1",
        ffprobe_version=None,
        js_runtime=None,
        free_bytes=1,
    )
    assert first_run.tools_of(health) == Tools("6.1", None)


@pytest.fixture(autouse=True)
def _style(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield
    theme.set_theme(theme.DARK)


def make(qtbot: QtBot, picked: str = "", platform: str = "win32") -> OnboardingView:
    view = OnboardingView(choose_folder=lambda start: picked, platform=platform)
    qtbot.addWidget(view)
    view.resize(900, 700)
    view.show()
    return view


def test_starts_on_the_legal_notice_and_needs_explicit_acceptance(qtbot: QtBot) -> None:
    view = make(qtbot)
    assert view.step == LEGAL
    assert view.legal_text.text() == strings.LEGAL
    assert view.step_label.text() == strings.UI_OB_STEP.format(n=1, total=3)
    assert view.step_label.font().family() == fonts.mono(12).family()
    assert not view.back.isVisible()
    assert not view.accept.isChecked() and not view.next.isEnabled()
    view.next.click()  # un clic en un botón apagado no avanza
    assert view.step == LEGAL
    view.accept.setChecked(True)
    assert view.next.isEnabled()
    view.accept.setChecked(False)
    assert not view.next.isEnabled()


def reach_tools(qtbot: QtBot, view: OnboardingView) -> list[int]:
    asked: list[int] = []
    view.recheck.connect(lambda: asked.append(1))
    view.accept.setChecked(True)
    view.next.click()
    return asked


def test_tools_step_asks_for_a_check_and_blocks_until_both_exist(qtbot: QtBot) -> None:
    view = make(qtbot)
    asked = reach_tools(qtbot, view)
    assert view.step == TOOLS and asked == [1]
    assert view.rows["ffmpeg"].text() == strings.UI_OB_CHECKING
    assert not view.next.isEnabled()
    view.show_tools(Tools(None, "6.1"))
    assert view.rows["ffmpeg"].text() == strings.UI_OB_TOOL_MISSING
    assert view.rows["ffprobe"].text() == "6.1"
    assert view.hint.isVisible() and view.hint.text() == strings.UI_OB_INSTALL_WIN
    assert view.restart.isVisible() and view.recheck_button.isVisible()
    assert not view.next.isEnabled()
    assert view.rows["ffmpeg"].property("tone") == "warning"
    assert view.rows["ffprobe"].property("tone") != "warning"


def test_recheck_goes_back_to_checking_and_a_found_pair_unblocks(qtbot: QtBot) -> None:
    view = make(qtbot, platform="linux")
    asked = reach_tools(qtbot, view)
    view.show_tools(Tools(None, None))
    assert view.hint.text() == strings.UI_OB_INSTALL_LINUX
    view.recheck_button.click()
    assert asked == [1, 1]
    assert view.rows["ffprobe"].text() == strings.UI_OB_CHECKING
    view.show_tools(Tools("6.1", "6.1"))
    assert not view.hint.isVisible() and not view.recheck_button.isVisible()
    assert view.next.isEnabled()


def test_folder_step_finishes_with_the_chosen_folder(
    qtbot: QtBot, tmp_path: Path
) -> None:
    view = make(qtbot, picked=str(tmp_path))
    view.set_folder("/por/defecto")
    reach_tools(qtbot, view)
    view.show_tools(Tools("6.1", "6.1"))
    view.next.click()
    assert view.step == FOLDER
    assert view.next.text() == strings.UI_OB_FINISH
    assert view.folder_label.text() == "/por/defecto"
    done: list[str] = []
    view.finished.connect(done.append)
    view.change.click()
    assert view.folder_label.text() == str(tmp_path)
    view.next.click()
    assert done == [str(tmp_path)]


def test_cancelling_the_folder_picker_keeps_the_current_one(qtbot: QtBot) -> None:
    view = make(qtbot, picked="")
    view.set_folder("/actual")
    view.pages.setCurrentIndex(FOLDER)
    view.change.click()
    assert view.folder == "/actual"


def test_finish_is_blocked_without_a_folder(qtbot: QtBot) -> None:
    view = make(qtbot)
    done: list[str] = []
    view.finished.connect(done.append)
    view._go(FOLDER)
    assert not view.next.isEnabled()
    view.next.click()
    assert not done


def test_back_returns_and_keeps_the_acceptance(qtbot: QtBot) -> None:
    view = make(qtbot)
    reach_tools(qtbot, view)
    assert view.back.isVisible()
    view.back.click()
    assert view.step == LEGAL and view.accept.isChecked() and view.next.isEnabled()
