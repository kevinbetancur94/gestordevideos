"""Une la ventana con la API: carga, eventos, acciones y barra de estado."""

from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

import strings
from core.api_schema import (
    CreateResult,
    DownloadList,
    Health,
    Settings,
)
from core.contracts import DownloadSpec, JobState, MediaInfo, RequestContext
from ui import batch_actions, retry_actions, thumbs, ytdlp_actions
from ui.api_client import ApiClient, ApiFailure
from ui.api_events import EventStream
from ui.dialogs import Dialogs
from ui.discreet import discreet
from ui.shell import Shell
from ui.state import Filter
from ui.widgets.error_actions import Action

HEALTH_MS = 15_000
BATCH = 500  # máximo de altas por petición según el contrato
HISTORY = 10_000  # tope de la API al buscar repetidas
# Solo se «reproducen» archivos de medios: nunca se abre un ejecutable.
PLAYABLE = {".mp4", ".mkv", ".webm", ".mov", ".m4a", ".mp3", ".opus", ".ogg"}


class Controller(QObject):
    """La única pieza de la interfaz que conoce a la vez vista y API."""

    health_changed = Signal(object)
    settings_changed = Signal(object)

    def __init__(
        self,
        window: Shell,
        client: ApiClient,
        events: EventStream,
        dialogs: Dialogs | None = None,
    ) -> None:
        super().__init__(window)
        self.window, self.client, self.events = window, client, events
        self.dialogs = dialogs or Dialogs(window)
        self.model = window.model
        self.settings: Settings | None = None
        self.health: Health | None = None
        self.online = False
        self.helpers: list[object] = []
        self._missed: list[object] | None = None  # eventos durante una carga
        self._timer = QTimer(self)
        self._timer.setInterval(HEALTH_MS)
        self._timer.timeout.connect(self._ask_health)
        events.connected.connect(self._connected)
        window.tray.pause_all.connect(self.pause_all)
        events.disconnected.connect(self._disconnected)
        events.received.connect(self._received)
        self.panel = window.downloads.panel
        self._analysis = 0  # para ignorar respuestas que llegan tarde
        window.downloads.analyze.connect(self.analyze)
        self.panel.download.connect(self._download)
        self.panel.canceled.connect(self._restore)
        self.panel.closed.connect(self._forget_analysis)
        window.downloads.bulk.connect(self.bulk)
        window.downloads.action.connect(self.act)
        window.downloads.clear_completed.connect(self.clear_completed)
        window.downloads.clear_failed.connect(self.clear_failed)
        window.downloads.retry_failed.connect(self.retry_failed)
        window.downloads.batch.connect(lambda value: batch_actions.run(self, value))
        self.model.changed.connect(self._status)
        self.model.listed.connect(self._status)

    def start(self) -> None:
        self._status()
        self.events.start()

    def stop(self) -> None:
        self._timer.stop()
        self.events.stop()
        self.client.close()

    # --- conexión y datos

    def _connected(self) -> None:
        self.online = True
        self._missed = []
        self.client.downloads(self._loaded, self._failed)
        self.client.settings(self._got_settings, self._failed)
        self._ask_health()
        self._timer.start()

    def _disconnected(self) -> None:
        self.online = False
        self._timer.stop()
        self.window.toasts.show(strings.UI_TOAST_OFFLINE)
        self._status()

    def _loaded(self, page: DownloadList) -> None:
        missed, self._missed = self._missed or [], None
        self.model.load(page.items)
        for event in missed:  # pueden ser más nuevos que la lista recibida
            self.model.apply(event)

    def _received(self, event: object) -> None:
        if self._missed is not None:
            self._missed.append(event)
        download = getattr(event, "download", None)
        before = self.model.get(download.id) if download else None
        self.model.apply(event)
        done = JobState.COMPLETED
        if before and download and before.state is not done is download.state:
            self.window.toasts.show(strings.UI_TOAST_DONE)
        if before and download and before.state is not download.state:
            self._notify(download.state)

    def _notify(self, state: JobState) -> None:
        """Aviso del sistema, sin título ni sitio, y solo si no estás mirando la app."""
        wanted = {
            JobState.COMPLETED: strings.UI_NOTIFY_DONE,
            JobState.FAILED: strings.UI_NOTIFY_FAILED,
        }
        enabled = self.settings is None or self.settings.notifications
        if state in wanted and enabled and not self.window.isActiveWindow():
            self.window.tray.notify(wanted[state])

    def _ask_health(self) -> None:
        self.client.health(self._got_health, self._failed)

    def _got_health(self, health: Health) -> None:
        self.health = health
        self._status()
        self.health_changed.emit(health)

    def _got_settings(self, settings: Settings) -> None:
        self.settings = settings
        discreet.set_level(settings.discreet_level)
        thumbs.loader.set_disk_cache(settings.cache_thumbnails)
        self.window.close_to_tray = settings.close_to_tray
        self.settings_changed.emit(settings)
        self.window.status.low_space_bytes = int(settings.low_disk_gb * 10**9)
        self._status()

    def _status(self, *_: object) -> None:
        health = self.health
        self.window.status.update_values(
            self.model.total_speed(),
            self.model.active_count(),
            self.settings.max_concurrent if self.settings else 0,
            health.free_bytes if health else None,
            health.ytdlp_version if health else None,
        )
        if not self.online:
            self.window.status.ytdlp.setText(strings.UI_STATUS_OFFLINE)

    def pause_all(self) -> None:
        """«Pausar todo» de la bandeja: las que descargan o esperan turno."""
        for item in self.model.visible(Filter.ACTIVE) + self.model.visible(
            Filter.QUEUED
        ):
            if not item.paused:
                self.client.pause(item.id, on_error=self._failed)

    def clear_completed(self) -> None:
        """Descarta todas las completadas en la API para que no vuelvan al reabrir."""
        self.client.dismiss_all(JobState.COMPLETED, on_error=self._failed)

    def clear_failed(self) -> None:
        """Descarta todas las fallidas de la vista Descargas (siguen en Historial)."""
        self.client.dismiss_all(JobState.FAILED, on_error=self._failed)

    def retry_failed(self) -> None:
        """Reintenta todas las descargas fallidas visibles."""
        for item in self.model.visible(Filter.FAILED):
            self.client.retry(item.id, on_error=self._failed)

    def _failed(self, failure: ApiFailure) -> None:
        if failure.offline:
            self.window.toasts.show(strings.UI_TOAST_OFFLINE)
        else:
            reason = failure.detail or strings.UI_ERRORS[failure.code]
            self.window.toasts.show(strings.UI_TOAST_ERROR.format(reason=reason))

    # --- altas y acciones

    def analyze(self, url: str) -> None:
        self._analysis += 1
        ticket = self._analysis
        self.panel.show_loading(url)

        def done(info: MediaInfo) -> None:
            if ticket == self._analysis:
                folder = self.settings.download_dir if self.settings else ""
                self.panel.show_info(url, info, folder)

        def failed(failure: ApiFailure) -> None:
            if ticket != self._analysis:
                return
            if failure.offline:
                self.panel.dismiss()
                self._failed(failure)
            else:
                self.panel.show_error(url, failure.code)

        self.client.analyze(url, RequestContext(), done, failed)

    def _forget_analysis(self) -> None:
        self._analysis += 1

    def _restore(self, url: str) -> None:
        field = self.window.downloads.bar.field
        if url and not field.text():
            field.setText(url)

    def _download(self, spec: DownloadSpec) -> None:
        self.client.create([spec], self._created, self._failed_add([spec.url]))

    def bulk(self, links: list[str]) -> None:
        """Enseña lo pegado, con lo ya descargado marcado, antes de encolar."""

        def ask(known: set[str]) -> None:
            known |= {d.url for d in self.model.visible()}
            if self.dialogs.confirm_bulk(links, known):
                self.add(links)
            else:
                self._restore(" ".join(links))

        # El diálogo se abre fuera de la respuesta de red: bloquea hasta cerrarlo.
        def found(page: DownloadList) -> None:
            known = {d.url for d in page.items}
            QTimer.singleShot(0, self, lambda: ask(known))

        def failed(failure: ApiFailure) -> None:
            if failure.offline:
                self._restore(" ".join(links))
                self._failed(failure)
            else:  # sin historial se pregunta igual, solo con lo de la lista
                QTimer.singleShot(0, self, lambda: ask(set()))

        self.client.history(found, failed, limit=HISTORY)

    def add(self, links: list[str]) -> None:
        for start in range(0, len(links), BATCH):
            batch = links[start : start + BATCH]
            specs = [DownloadSpec(url=link) for link in batch]
            self.client.create(specs, self._created, self._failed_add(batch))

    def _failed_add(self, links: list[str]):  # type: ignore[no-untyped-def]
        def report(failure: ApiFailure) -> None:
            field = self.window.downloads.bar.field
            field.setText(" ".join([field.text(), *links]).strip())  # no se pierden
            self._failed(failure)

        return report

    def _created(self, result: CreateResult) -> None:
        new = [d for d in result.created if self.model.get(d.id) is None]
        for download in new:  # el evento puede haber llegado antes, y más nuevo
            self.model.insert(download)
        if result.skipped_urls:
            count = len(result.skipped_urls)
            self.window.toasts.show(strings.UI_TOAST_SKIPPED.format(count=count))

    def act(self, id: str, value: str) -> None:
        action = Action(value)
        download = self.model.get(id)
        if download is None:
            return
        client, failed = self.client, self._failed
        simple = {
            Action.PAUSE: client.pause,
            Action.RESUME: client.resume,
            Action.RETRY: client.retry,
            Action.RERESOLVE: client.retry,
            Action.STOP: client.stop,
            Action.DISMISS: client.dismiss,
            Action.KEEP_PARTIAL: client.dismiss,  # descartar no borra el parcial
        }
        if action in simple:
            simple[action](id, on_error=failed)
        elif action is Action.CANCEL:
            if self.dialogs.confirm_cancel(download.title or download.url):
                client.cancel(id, on_error=failed)
        elif action in (Action.OPEN_FOLDER, Action.PLAY):
            self._open(download.path, action)
        elif action is Action.IMPORT_COOKIES:
            self._import_cookies(id)
        elif action is Action.SHOW_INSTRUCTIONS and download.error:
            self.dialogs.inform(strings.UI_INSTRUCTIONS[download.error.code])
        elif action is Action.LOG:
            self._show_log(id)
        elif action is Action.CHANGE_FOLDER:
            retry_actions.change_folder(self, id)
        elif action is Action.EDIT_HEADERS:
            retry_actions.edit_headers(self, id, download.url)
        elif action is Action.UPDATE_YTDLP:
            ytdlp_actions.update(self, id)
        else:
            self.window.toasts.show(strings.UI_TOAST_PENDING)

    def _open(self, saved: str | None, action: Action) -> None:
        path = Path(saved) if saved else None
        if path is None or not path.is_file():
            self.window.toasts.show(strings.UI_TOAST_NO_FILE)
        elif action is Action.OPEN_FOLDER:
            self.dialogs.open_local(path.parent)
        elif path.suffix.lower() in PLAYABLE:
            self.dialogs.open_local(path)

    def _show_log(self, id: str) -> None:
        def show(content: str) -> None:
            QTimer.singleShot(0, self, lambda: self.dialogs.show_log(content))

        self.client.log(id, show, self._failed)

    def _import_cookies(self, id: str) -> None:
        content = self.dialogs.pick_cookies()
        if content is None:
            return

        def retry(_: object) -> None:
            self.window.toasts.show(strings.UI_TOAST_COOKIES)
            self.client.retry(id, on_error=self._failed)

        self.client.import_cookies(content, retry, self._failed)
