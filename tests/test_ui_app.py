"""Vista Descargas conectada a la API falsa, y apagado de la API real."""

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)

import strings
from core.api_schema import Tastes
from core.contracts import DownloadSpec, JobState
from ui import fonts, nav, shell
from ui.api_client import ApiClient, ApiConfig
from ui.api_events import EventStream
from ui.api_http import spec_body
from ui.controller import Controller
from ui.dialogs import Dialogs
from ui.launcher import ApiProcess, answers
from ui.state import Filter
from ui.widgets.error_actions import Action
from ui.widgets.toast import Toasts


class Answers(Dialogs):
    """Responde sin abrir ventanas."""

    def __init__(self) -> None:
        self.yes = False
        self.asked: list[str] = []
        self.opened: list[Path] = []
        self.bulk_answer = True
        self.bulk_asked: tuple[list[str], set[str]] | None = None
        self.log: str | None = None
        self.delete_answer = True
        self.folder: str | None = None
        self.cookies_text: str | None = None
        self.deleted_asked: list[bool] = []
        self.cleared_asked: list[bool] = []
        self.update_asked: list[str] = []
        self.update_busy: list[int] = []
        self.tags_asked: list[list[str]] = []
        self.tags_answer: list[str] | None = None
        self.update_answer = False
        self.tastes_asked: list[tuple[Tastes, bool]] = []
        self.sources_asked: list[str] = []
        self.reports: list[str] = []
        self.disable_asked: list[int] = []
        self.disable_answer = False
        self.links_opened: list[str] = []
        self.cancel_all_asked: list[int] = []
        self.cancel_all_answer = True
        self.copied: list[str] = []
        self.sources_answer: str | None = None
        self.tastes_answer = Tastes(answered=True)

    def confirm_cancel_all(self, count: int) -> bool:
        self.cancel_all_asked.append(count)
        return self.cancel_all_answer

    def open_link(self, url: str) -> bool:
        self.links_opened.append(url)
        return True

    def copy_text(self, value: str) -> None:
        self.copied.append(value)

    def confirm_cancel(self, title: str) -> bool:
        self.asked.append(title)
        return self.yes

    def ask_tags(self, current: list[str]) -> list[str] | None:
        self.tags_asked.append(list(current))
        return self.tags_answer

    def ask_recommend_target(
        self, title: str, devices: list[str], default_note: str = ""
    ) -> tuple[str, str] | None:
        return "", default_note

    def show_text(self, title: str, text: str) -> None:
        self.reports.append(text)

    def confirm_disable_sources(self, count: int) -> bool:
        self.disable_asked.append(count)
        return self.disable_answer

    def ask_sources(self, current: str) -> str | None:
        self.sources_asked.append(current)
        return self.sources_answer

    def ask_tastes(self, current: Tastes, can_share: bool) -> Tastes:
        self.tastes_asked.append((current, can_share))
        return self.tastes_answer

    def confirm_update(
        self, current: str, latest: str, notes: str, busy: int = 0
    ) -> bool:
        self.update_asked.append(latest)
        self.update_busy.append(busy)
        return self.update_answer

    def confirm_clear(self, failed_only: bool) -> bool:
        self.cleared_asked.append(failed_only)
        return self.delete_answer

    def confirm_delete(self, title: str, with_file: bool) -> bool:
        self.deleted_asked.append(with_file)
        return self.delete_answer

    def pick_folder(self, current: str) -> str | None:
        return self.folder

    def pick_cookies(self) -> str | None:
        return self.cookies_text

    def open_local(self, path: Path) -> None:
        self.opened.append(path)

    def show_log(self, content: str) -> None:
        self.log = content

    def confirm_bulk(self, links: list[str], known: set[str]) -> bool:
        self.bulk_asked = (links, known)
        return self.bulk_answer


@pytest.fixture
def app_(
    config: ApiConfig,  # noqa: F811
    qapp: QApplication,
    qtbot: QtBot,
    tmp_path: Path,
) -> Iterator[tuple[shell.Shell, Controller, Answers]]:
    fonts.load()
    shell.setup(qapp)
    store = QSettings(str(tmp_path / "a.ini"), QSettings.Format.IniFormat)
    window = shell.Shell(store)
    qtbot.addWidget(window)
    dialogs = Answers()
    events = EventStream(config, window)
    controller = Controller(window, ApiClient(config), events, dialogs)
    window.show()
    controller.start()
    qtbot.waitUntil(lambda: controller.health is not None, timeout=5000)
    yield window, controller, dialogs
    controller.stop()


App = tuple[shell.Shell, Controller, Answers]


def test_paste_link_and_download(app_: App, qtbot: QtBot) -> None:
    window, controller, dialogs = app_
    view = window.downloads
    url = f"https://fake.test/normal/{os.urandom(4).hex()}"
    view.bar.field.setText(url)
    view.bar.button.click()
    assert view.bar.field.text() == ""
    qtbot.waitUntil(view.panel.accept.isEnabled, timeout=5000)
    view.panel.accept.click()
    assert view.panel.isHidden()
    model = window.model

    def mine() -> str:
        return next((d.id for d in model.visible() if d.url == url), "")

    qtbot.waitUntil(lambda: bool(mine()), timeout=5000)
    id = mine()
    assert id in view.cards
    qtbot.waitUntil(
        lambda: (d := model.get(id)) is not None and d.state is JobState.DOWNLOADING,
        timeout=8000,
    )
    controller.act(id, Action.CANCEL.value)  # se responde que no
    assert dialogs.asked and (d := model.get(id)) and d.state is JobState.DOWNLOADING
    controller.act(id, Action.PAUSE.value)
    qtbot.waitUntil(lambda: (d := model.get(id)) is not None and d.paused, timeout=5000)
    dialogs.yes = True
    controller.act(id, Action.CANCEL.value)
    qtbot.waitUntil(lambda: id not in view.cards, timeout=5000)
    # La misma URL otra vez avisa de que ya estaba.
    view.bar.field.setText(url)
    view.bar.submit()
    qtbot.waitUntil(view.panel.accept.isEnabled, timeout=5000)
    view.panel.submit()
    skipped = strings.UI_TOAST_SKIPPED.format(count=1)
    qtbot.waitUntil(
        lambda: any(t.label.text() == skipped for t in window.toasts.shown),
        timeout=5000,
    )


def test_status_filters_and_missing_file(app_: App, qtbot: QtBot) -> None:
    window, controller, dialogs = app_
    qtbot.waitUntil(lambda: bool(window.model.visible()), timeout=5000)
    assert strings.UI_STATUS_OFFLINE not in window.status.ytdlp.text()
    view = window.downloads
    view.chips.chips[Filter.FAILED].click()
    failed = {d.id for d in window.model.visible(Filter.FAILED)}
    assert set(view.cards) <= failed
    assert view.chips.chips[Filter.FAILED].count == len(failed)
    controller._open(None, Action.PLAY)
    assert not dialogs.opened
    assert window.toasts.shown[-1].label.text() == strings.UI_TOAST_NO_FILE


def test_only_media_files_are_played(app_: App, tmp_path: Path) -> None:
    _, controller, dialogs = app_
    for name in ("video.mp4", "programa.exe"):
        (tmp_path / name).write_bytes(b"x")
        controller._open(str(tmp_path / name), Action.PLAY)
    assert dialogs.opened == [tmp_path / "video.mp4"]


def test_unset_fields_are_left_to_the_settings() -> None:
    assert "duplicate_policy" not in spec_body(DownloadSpec(url="https://a.test/x"))


def test_real_api_starts_and_stops_cleanly(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / name))
    from api.security import load_credentials
    from core.storage.paths import user_paths

    token, port = load_credentials(user_paths().api)
    url = f"http://127.0.0.1:{port}"
    if answers(url, token):
        pytest.skip("el puerto ya está en uso")
    server = ApiProcess(tmp_path / "api.log")
    server.start()
    process = server.process
    assert process
    try:
        qtbot.waitUntil(lambda: answers(url, token), timeout=20_000)
    finally:
        server.stop()
    assert isinstance(process, subprocess.Popen) and process.returncode == 0


def test_several_links_are_queued_and_kept_if_offline(app_: App, qtbot: QtBot) -> None:
    window, controller, _ = app_
    urls = [f"https://fake.test/normal/{os.urandom(4).hex()}" for _ in range(2)]
    window.downloads.bar.field.setText(" ".join(urls))
    window.downloads.bar.submit()
    qtbot.waitUntil(
        lambda: set(urls) <= {d.url for d in window.model.visible()}, timeout=5000
    )
    controller.client.close()
    controller.client = ApiClient(ApiConfig("http://127.0.0.1:9", "x"))
    window.downloads.bar.field.setText(" ".join(urls))
    window.downloads.bar.submit()
    qtbot.waitUntil(
        lambda: window.downloads.bar.field.text() == " ".join(urls), timeout=8000
    )


def test_ctrl_v_outside_the_field_pastes_and_analyzes(app_: App, qtbot: QtBot) -> None:
    window, _, _ = app_
    window.sidebar.select(nav.HISTORY)
    window.sidebar.buttons[nav.HISTORY].setFocus()
    QGuiApplication.clipboard().setText("https://fake.test/normal/pegada")
    window.activateWindow()
    qtbot.waitActive(window)
    QTest.keyClick(
        window.sidebar.buttons[nav.HISTORY],
        Qt.Key.Key_V,
        Qt.KeyboardModifier.ControlModifier,
    )
    assert window.views.currentIndex() == 0
    assert window.downloads.bar.field.text() == ""
    assert window.downloads.panel.url == "https://fake.test/normal/pegada"


def test_closing_with_toasts_on_screen_is_clean(qtbot: QtBot) -> None:
    host = QWidget()
    toasts = Toasts(host)
    toasts.show("uno")
    toasts.show("dos")
    with qtbot.capture_exceptions() as errors:
        host.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()
    assert not errors


def test_bulk_asks_first_and_marks_what_is_already_there(
    app_: App, qtbot: QtBot
) -> None:
    window, controller, answers = app_
    assert isinstance(answers, Answers)
    qtbot.waitUntil(lambda: bool(window.model.visible()) or True, timeout=1000)
    old = f"https://fake.test/normal/{os.urandom(4).hex()}"
    new = f"https://fake.test/normal/{os.urandom(4).hex()}"
    controller.add([old])
    qtbot.waitUntil(
        lambda: old in {d.url for d in window.model.visible()}, timeout=5000
    )

    answers.bulk_answer = False
    controller.bulk([old, new])
    field = window.downloads.bar.field
    qtbot.waitUntil(lambda: field.text() == f"{old} {new}", timeout=5000)
    assert answers.bulk_asked and answers.bulk_asked[0] == [old, new]
    assert old in answers.bulk_asked[1] and new not in answers.bulk_asked[1]
    assert new not in {d.url for d in window.model.visible()}

    answers.bulk_answer = True
    field.clear()
    controller.bulk([new])
    qtbot.waitUntil(
        lambda: new in {d.url for d in window.model.visible()}, timeout=5000
    )


def test_log_action_shows_the_download_log(app_: App, qtbot: QtBot) -> None:
    window, controller, answers = app_
    assert isinstance(answers, Answers)
    url = f"https://fake.test/normal/{os.urandom(4).hex()}"
    controller.add([url])
    qtbot.waitUntil(
        lambda: url in {d.url for d in window.model.visible()}, timeout=5000
    )
    id = next(d.id for d in window.model.visible() if d.url == url)
    controller.act(id, Action.LOG.value)
    qtbot.waitUntil(lambda: answers.log is not None, timeout=5000)
