"""Vista Historial: tabla, filtros, detalle, menú y conexión con la API falsa."""

import time
from datetime import UTC, datetime, timedelta

import pytest
from card_samples import download, failed
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_ui_api import config  # noqa: F401  (fixture: API falsa en un hilo)
from test_ui_app import App, app_  # noqa: F401  (fixture: ventana)

import strings
from core.api_schema import Download
from core.contracts import ErrorCode, JobState
from ui import fonts, nav, shell
from ui.history_controller import HistoryController
from ui.history_model import COLUMNS
from ui.views.history import HistoryView
from ui.widgets.error_actions import Action


def rows(count: int) -> list[Download]:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return [
        download(
            f"h{n}",
            title=f"Video {n}",
            state=JobState.COMPLETED,
            path=f"/tmp/v{n}.mp4",
            created_at=start + timedelta(minutes=n),
            site=f"sitio{n % 3}.test",
            duration_s=61.0,
        )
        for n in range(count)
    ]


@pytest.fixture
def view(qapp: QApplication, qtbot: QtBot) -> HistoryView:
    fonts.load()
    shell.setup(qapp)
    widget = HistoryView()
    qtbot.addWidget(widget)
    widget.resize(1100, 600)
    widget.show()
    return widget


def test_empty_then_filled(view: HistoryView) -> None:
    assert view.empty.isVisible() and not view.table.isVisible()
    view.show_page(rows(3), 3, first=True)
    assert view.table.isVisible() and not view.empty.isVisible()
    assert view.count.text() == strings.UI_HISTORY_COUNT.format(shown=3, total=3)


def test_cells_use_dash_for_missing_values(view: HistoryView) -> None:
    item = download("x", state=JobState.CANCELED, size_bytes=None, duration_s=None)
    view.show_page([item], 1, first=True)
    model = view.model
    column = [key for key, _ in COLUMNS].index("size_bytes")
    assert model.index(0, column).data() == strings.UI_STATUS_UNKNOWN


def test_search_waits_and_emits_once(view: HistoryView, qtbot: QtBot) -> None:
    seen: list[str] = []
    view.query_changed.connect(lambda: seen.append(view.query().q))
    for text in ("a", "ab", "abc"):
        view.search.setText(text)
    qtbot.waitUntil(lambda: bool(seen), timeout=2000)
    qtbot.wait(400)
    assert seen == ["abc"]


def test_filters_build_the_query(view: HistoryView) -> None:
    view.show_page(rows(6), 6, first=True)
    assert view.sites.count() == 4  # todos + 3 sitios
    view.states.setCurrentIndex(2)  # fallidas
    assert view.query().state is JobState.FAILED
    view.sites.setCurrentIndex(1)
    assert view.query().site == "sitio0.test"
    assert view.no_match.isHidden()  # hay filas todavía
    view.show_page([], 0, first=True)
    assert view.no_match.isVisible() and view.empty.isHidden()


def test_sort_toggles(view: HistoryView) -> None:
    keys = [key for key, _ in COLUMNS]
    assert view.query().sort == "-created_at"
    view._sort_by(keys.index("title"))
    assert view.query().sort == "title"
    view._sort_by(keys.index("title"))
    assert view.query().sort == "-title"
    view._sort_by(keys.index("size_bytes"))
    assert view.query().sort == "-size_bytes"
    view._sort_by(keys.index("state"))  # no ordenable: no cambia
    assert view.query().sort == "-size_bytes"


def test_detail_shows_actions_for_each_error(view: HistoryView) -> None:
    codes = [ErrorCode.LOGIN_REQUIRED, ErrorCode.DISK_FULL, ErrorCode.DRM]
    view.show_page([failed(code, f"f{n}") for n, code in enumerate(codes)], 3, True)
    for row, code in enumerate(codes):
        view.table.selectRow(row)
        assert view.detail.isVisible()
        assert view.detail_error.text() == strings.UI_ERRORS[code]
        assert (
            Action.DISMISS in view.errors.buttons and Action.LOG in view.errors.buttons
        )
    view.show_page(rows(1), 1, first=True)
    view.table.selectRow(0)
    assert view.errors.isHidden()


def test_action_signal_carries_id(view: HistoryView, qtbot: QtBot) -> None:
    view.show_page([failed(ErrorCode.NETWORK, "f9")], 1, first=True)
    view.table.selectRow(0)
    with qtbot.waitSignal(view.action) as signal:
        view.errors.buttons[Action.RETRY].click()
    assert signal.args == ["f9", Action.RETRY.value]


def test_context_menu_depends_on_state(view: HistoryView) -> None:
    view.show_page([*rows(1), failed(ErrorCode.NETWORK, "f1")], 2, first=True)
    for row, enabled in ((0, True), (1, False)):
        rect = view.table.visualRect(view.model.index(row, 0))
        view._menu(QPoint(rect.center().x(), rect.center().y()))
        menu = view.menu
        state = {a.text(): a.isEnabled() for a in menu.actions()}
        assert state[strings.UI_MENU_PLAY] is enabled
        assert state[strings.UI_MENU_DELETE_FILE] is enabled
        assert state[strings.UI_MENU_COPY_URL] and state[strings.UI_MENU_DELETE]
        menu.close()


def test_scrolling_asks_for_more(view: HistoryView, qtbot: QtBot) -> None:
    view.show_page(rows(200), 450, first=True)
    with qtbot.waitSignal(view.more, timeout=2000):
        bar = view.table.verticalScrollBar()
        bar.setValue(bar.maximum())
    view.show_page(rows(200), 450, first=False)
    assert view.model.rowCount() == 400


def test_five_thousand_rows_stay_fluid(view: HistoryView, qtbot: QtBot) -> None:
    start = time.perf_counter()
    view.show_page(rows(5000), 5000, first=True)
    view.table.selectRow(4999)
    view.table.scrollToBottom()
    QApplication.processEvents()
    view.table.grab()
    assert time.perf_counter() - start < 1.0
    assert view.model.rowCount() == 5000


def test_view_follows_theme(view: HistoryView) -> None:
    view.show_page(rows(2), 2, first=True)
    assert view.table.grab().toImage().pixelColor(30, 60).isValid()


# --- con la API falsa


def test_history_loads_filters_and_deletes(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, dialogs = app_
    history = window.history
    link = HistoryController(history, controller)
    window.sidebar.select(nav.HISTORY)
    qtbot.waitUntil(
        lambda: history.model.total > 0 or history.empty.isVisible(), timeout=5000
    )
    # Crea una descarga para que haya algo y espera a que aparezca.
    window.downloads.bar.field.setText("https://fake.test/normal/hist1")
    window.downloads.bar.button.click()
    qtbot.waitUntil(window.downloads.panel.accept.isEnabled, timeout=5000)
    window.downloads.panel.accept.click()
    qtbot.waitUntil(lambda: bool(window.model.visible()), timeout=5000)
    window.sidebar.select(0)
    window.sidebar.select(nav.HISTORY)
    qtbot.waitUntil(lambda: history.model.rowCount() > 0, timeout=5000)
    history.search.setText("no-existe-esto")
    qtbot.waitUntil(lambda: history.model.rowCount() == 0, timeout=5000)
    assert history.no_match.isVisible()
    history.search.setText("")
    qtbot.waitUntil(lambda: history.model.rowCount() > 0, timeout=5000)

    id = history.model.items[0].id
    dialogs.delete_answer = False
    history.delete.emit(id, False)
    assert dialogs.deleted_asked == [False] and history.model.rowCount() > 0
    first = history.model.items[0]
    if first.state in (JobState.COMPLETED, JobState.FAILED, JobState.CANCELED):
        dialogs.delete_answer = True
        history.delete.emit(id, False)
        qtbot.waitUntil(
            lambda: all(d.id != id for d in history.model.items), timeout=5000
        )
    assert link.view is history


def test_copy_url_uses_clipboard(app_: App) -> None:  # noqa: F811
    window, controller, _ = app_
    link = HistoryController(window.history, controller)
    window.history.show_page(rows(1), 1, first=True)
    window.history.copy_url.emit("h0")
    assert QApplication.clipboard().text() == "https://fake.test/h0"
    assert link.view is window.history


def test_pc_column_and_filter_only_when_main_pc(view: HistoryView) -> None:
    from ui.views.history import _column

    column = _column("device")
    assert view.table.isColumnHidden(column) and not view.devices.isVisibleTo(view)
    view.set_multi_pc(True)
    assert not view.table.isColumnHidden(column) and view.devices.isVisibleTo(view)
    view.show_page([download("Casa:a1", device="Casa")], 1, first=True)
    assert [view.devices.itemText(i) for i in range(view.devices.count())] == [
        strings.UI_HISTORY_ALL_PCS,
        "Casa",
    ]
    view.devices.setCurrentIndex(1)
    assert view.query().device == "Casa"
    view.set_multi_pc(False)
    assert view.query().device is None and view.table.isColumnHidden(column)


def test_other_pc_rows_are_read_only(view: HistoryView) -> None:
    remote = download(
        "Casa:a1", state=JobState.COMPLETED, device="Casa", path=None, title="Ajeno"
    )
    view.show_page([remote], 1, first=True)
    rect = view.table.visualRect(view.model.index(0, 0))
    view._menu(QPoint(rect.center().x(), rect.center().y()))
    state = {a.text(): a.isEnabled() for a in view.menu.actions()}
    assert not state[strings.UI_MENU_PLAY] and not state[strings.UI_MENU_OPEN_FOLDER]
    assert not state[strings.UI_MENU_DELETE_FILE]
    assert state[strings.UI_MENU_COPY_URL] and state[strings.UI_MENU_REDOWNLOAD]
    assert state[strings.UI_MENU_DELETE]  # solo la quita de esta vista
    view.menu.close()
    view.show_page(
        [failed(ErrorCode.NETWORK, "Casa:f1").model_copy(update={"device": "Casa"})],
        1,
        first=True,
    )
    view.table.selectRow(0)
    assert not view.errors.isVisibleTo(view)  # reintentar no existe para lo ajeno


def test_clear_buttons_ask_and_remove_failed_then_all(app_: App, qtbot: QtBot) -> None:  # noqa: F811
    window, controller, dialogs = app_
    history = window.history
    keep = HistoryController(history, controller)
    window.sidebar.select(nav.HISTORY)
    qtbot.waitUntil(lambda: history.model.rowCount() > 3, timeout=5000)

    def failed() -> int:
        return sum(1 for d in history.model.items if d.state is JobState.FAILED)

    def wait_failed() -> bool:
        if failed() == 0:
            keep.load()  # la simulación tarda en fallar uno: se vuelve a pedir
        return failed() > 0

    qtbot.waitUntil(wait_failed, timeout=30000)
    dialogs.delete_answer = False
    history.clear_failed.click()
    assert dialogs.cleared_asked == [True] and failed() > 0  # dijo que no
    dialogs.delete_answer = True
    history.clear_failed.click()
    qtbot.waitUntil(lambda: failed() == 0, timeout=5000)
    assert history.model.rowCount() > 0  # lo completado sigue
    history.clear_all.click()
    assert dialogs.cleared_asked[-1] is False
    terminal = (JobState.COMPLETED, JobState.FAILED, JobState.CANCELED)
    qtbot.waitUntil(
        lambda: all(d.state not in terminal for d in history.model.items),
        timeout=5000,
    )  # lo que sigue en marcha o en cola no se quita
