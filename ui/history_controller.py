"""Conecta la vista Historial con la API: páginas, filtros, borrado y acciones."""

from PySide6.QtGui import QGuiApplication

import strings
from core.api_schema import (
    ClearResult,
    CreateResult,
    Download,
    DownloadList,
    RemovedEvent,
    Settings,
)
from core.contracts import DownloadSpec, DuplicatePolicy, JobState
from ui import nav
from ui.controller import Controller
from ui.views.history import HistoryView
from ui.widgets.error_actions import Action

PAGE = 200
HISTORY_VIEW = nav.HISTORY
DIRECT = (Action.RETRY, Action.RERESOLVE)


class HistoryController:
    """Pide el historial según la consulta y ejecuta las acciones de la vista."""

    def __init__(self, view: HistoryView, main: Controller) -> None:
        self.view, self.main = view, main
        self.client, self.dialogs = main.client, main.dialogs
        self._ticket = 0  # respuestas viejas no pisan consultas nuevas
        self._loading = False
        view.query_changed.connect(self.load)
        view.more.connect(self._more)
        view.action.connect(self.act)
        view.open_folder.connect(lambda id: self._open(id, Action.OPEN_FOLDER))
        view.play.connect(lambda id: self._open(id, Action.PLAY))
        view.redownload.connect(self._redownload)
        view.copy_url.connect(self._copy)
        view.delete.connect(self._delete)
        view.clear.connect(self._clear)
        main.events.connected.connect(self.load)
        main.settings_changed.connect(self._settings)
        main.window.sidebar.selected.connect(self._entered)

    def _settings(self, settings: Settings) -> None:
        multi = settings.sync_main and bool(settings.sync_dir)
        if multi != self.view.devices.isVisibleTo(self.view):
            self.view.set_multi_pc(multi)
            if self.main.online:
                self.load()

    def _entered(self, index: int) -> None:
        if index == HISTORY_VIEW and self.main.online:
            self.load()  # al entrar se ve lo último

    # --- datos

    def load(self) -> None:
        """Primera página con la consulta actual."""
        self._ticket += 1
        ticket = self._ticket
        self._loading = True
        q = self.view.query()

        def got(page: DownloadList) -> None:
            if ticket == self._ticket:
                self._loading = False
                self.view.show_page(page.items, page.total, first=True)

        self.client.history(
            got, self.main._failed, q.q, q.state, q.site, q.sort, 0, PAGE, q.device
        )

    def _more(self) -> None:
        if self._loading or not self.view.model.has_more():
            return
        self._loading = True
        ticket, q = self._ticket, self.view.query()

        def got(page: DownloadList) -> None:
            if ticket == self._ticket:
                self._loading = False
                self.view.show_page(page.items, page.total, first=False)

        offset = self.view.model.rowCount()
        self.client.history(
            got, self.main._failed, q.q, q.state, q.site, q.sort, offset, PAGE, q.device
        )

    # --- acciones

    def _find(self, id: str) -> Download | None:
        return next((d for d in self.view.model.items if d.id == id), None)

    def act(self, id: str, value: str) -> None:
        action = Action(value)
        if action in DIRECT:
            self.client.retry(id, on_error=self.main._failed)
        elif action is Action.LOG:
            self.main._show_log(id)
        elif self.main.model.get(id) is not None:
            self.main.act(id, value)
        else:
            self.main.window.toasts.show(strings.UI_TOAST_PENDING)

    def _open(self, id: str, action: Action) -> None:
        download = self._find(id)
        if download:
            self.main._open(download.path, action)

    def _redownload(self, id: str) -> None:
        download = self._find(id)
        if download is None:
            return
        spec = DownloadSpec(url=download.url, duplicate_policy=DuplicatePolicy.RENAME)

        def created(result: CreateResult) -> None:
            self.main._created(result)
            self.main.window.toasts.show(strings.UI_TOAST_REDOWNLOAD)

        self.client.create([spec], created, self.main._failed)

    def _copy(self, id: str) -> None:
        download = self._find(id)
        if download:
            QGuiApplication.clipboard().setText(download.url)
            self.main.window.toasts.show(strings.UI_TOAST_URL_COPIED)

    def _clear(self, failed_only: bool) -> None:
        if not self.dialogs.confirm_clear(failed_only):
            return
        state = JobState.FAILED if failed_only else None

        def done(result: ClearResult) -> None:
            self.load()  # las filas quitadas llegan también como eventos
            message = (
                strings.UI_TOAST_CLEARED.format(count=result.removed)
                if result.removed
                else strings.UI_TOAST_CLEARED_NONE
            )
            self.main.window.toasts.show(message)

        self.client.clear_history(done, self.main._failed, state=state)

    def _delete(self, id: str, with_file: bool) -> None:
        download = self._find(id)
        if download is None:
            return
        if not self.dialogs.confirm_delete(download.title or download.url, with_file):
            return

        def done(_: object) -> None:
            self.view.remove(id)
            self.main.model.apply(RemovedEvent(id=id))

        self.client.delete_history(id, done, self.main._failed, delete_file=with_file)
