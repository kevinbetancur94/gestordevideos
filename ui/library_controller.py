"""Conecta la Biblioteca con la API: cargar, reproducir y etiquetar."""

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal

import strings
from core import subtitles
from core.api_schema import (
    Download,
    DownloadList,
    ReactionSet,
    Recommend,
    RecommendationList,
    Settings,
    SyncCheck,
    TagMap,
    TagSet,
)
from core.contracts import JobState
from core.storage.paths import user_paths
from core.sync import share
from ui import home, nav
from ui.controller import Controller
from ui.suggestions_controller import can_recommend
from ui.views.library import LibraryView
from ui.widgets.error_actions import Action

LIMIT = 500


class _SubtitleSignals(QObject):
    progress = Signal(int, str)
    done = Signal(str)
    canceled = Signal()
    failed = Signal(str)


class LibraryController:
    """Al entrar en la pestaña pide lo completado y sus etiquetas."""

    def __init__(self, view: LibraryView, main: Controller) -> None:
        self.view, self.main = view, main
        self._ticket = 0
        self._devices: list[str] = []
        self._sub_busy = False
        self._sub_title = ""
        self._sub_cancel: threading.Event | None = None
        self._sub_signals = _SubtitleSignals(main.window)
        self._sub_signals.progress.connect(self._sub_progress)
        self._sub_signals.done.connect(self._sub_done)
        self._sub_signals.canceled.connect(self._sub_canceled)
        self._sub_signals.failed.connect(self._sub_failed)
        view.play.connect(lambda id: self._open(id, Action.PLAY))
        view.folder.connect(lambda id: self._open(id, Action.OPEN_FOLDER))
        view.subtitles.connect(self._generate_subtitles)
        view.cancel_subtitles.connect(self._cancel_subtitles)
        view.edit_tags.connect(self._edit_tags)
        view.recommend.connect(self._recommend)
        view.open_link.connect(self._open_link)
        view.react.connect(self._react)
        view.copy_link.connect(self._copy_link)
        view.delete.connect(self._delete)
        main.settings_changed.connect(self._settings)
        main.window.sidebar.selected.connect(self._entered)

    def _settings(self, settings: Settings) -> None:
        can = can_recommend(settings)
        self.view.can_recommend = can
        if can and self.main.online:
            self.main.client.sync_check(self._got_devices, lambda _: None)

    def _got_devices(self, check: SyncCheck) -> None:
        settings = self.main.settings
        own = share.file_stem(
            share.device_name(settings.device_name if settings else "")
        )
        names = [d.name for d in check.devices]
        if own and own not in names:
            names.insert(0, own)
        self._devices = names

    def _recommend(self, id: str) -> None:
        item = self._find(id)
        if item is None:
            return
        picked = self.main.dialogs.ask_recommend_target(
            item.title or item.url, self._devices
        )
        if picked is None:
            return
        target, note = picked
        request = Recommend(
            url=item.url,
            title=item.title,
            site=item.site,
            thumbnail_url=item.thumbnail_url,
            duration_s=item.duration_s,
            note=note or None,
            target=target or None,
        )

        def sent(result: RecommendationList) -> None:
            self.main.window.toasts.show(
                strings.UI_RECO_SENT.format(count=len(result.items), limit=result.limit)
            )

        self.main.client.recommend(request, sent, self.main._failed)

    def _entered(self, index: int) -> None:
        if index == nav.LIBRARY and self.main.online:
            self.load()

    def load(self) -> None:
        self._ticket += 1
        ticket = self._ticket

        def got_tags(found: list[Download], tags: TagMap) -> None:
            if ticket == self._ticket:
                self.view.set_items(found, tags.tags)

        def got_page(page: DownloadList) -> None:
            if ticket != self._ticket:
                return
            own = share.device_name(
                self.main.settings.device_name if self.main.settings else ""
            )
            mine = [d for d in page.items if d.device in (None, own)]
            folder = self.main.settings.download_dir if self.main.settings else ""
            mine = home.relocate(mine, folder)
            self.main.client.tags(lambda tags: got_tags(mine, tags), self.main._failed)

        self.main.client.history(
            got_page,
            self.main._failed,
            state=JobState.COMPLETED,
            sort="-created_at",
            limit=LIMIT,
            library=True,
        )

    def _find(self, id: str) -> Download | None:
        return next((d for d in self.view.items if d.id == id), None)

    def _open(self, id: str, action: Action) -> None:
        download = self._find(id)
        if download:
            self.main._open(download.path, action)

    def _open_link(self, id: str) -> None:
        download = self._find(id)
        if download:
            self.main.dialogs.open_link(download.url)

    def _react(self, id: str, value: str) -> None:
        download = self._find(id)
        if download is None:
            return
        request = ReactionSet(url=download.url, title=download.title or "", value=value)
        hot = value == "hot"
        self.main.client.set_reaction(
            request,
            lambda _: self.main.window.toasts.show(
                strings.UI_REACT_HOT if hot else strings.UI_REACT_COLD
            ),
            self.main._failed,
        )

    def _copy_link(self, id: str) -> None:
        download = self._find(id)
        if download:
            self.main.dialogs.copy_text(download.url)
            self.main.window.toasts.show(strings.UI_TOAST_LINK_COPIED)

    def _edit_tags(self, id: str) -> None:
        current = self.view.tags.get(id, [])
        chosen = self.main.dialogs.ask_tags(current)
        if chosen is None:
            return

        def saved(result: TagSet) -> None:
            self.view.set_tags(id, result.tags)

        self.main.client.set_tags(id, chosen, saved, self.main._failed)

    def _delete(self, id: str) -> None:
        download = self._find(id)
        if download is None:
            return
        if not self.main.dialogs.confirm_delete(
            download.title or download.url, with_file=True
        ):
            return

        def done(_: object) -> None:
            self.view.remove_item(id)
            self.main.window.toasts.show(strings.UI_LIB_DELETED)

        self.main.client.delete_history(id, done, self.main._failed, delete_file=True)

    def _generate_subtitles(self, id: str) -> None:
        if self._sub_busy:
            self.main.window.toasts.show(strings.UI_SUB_BUSY)
            return
        download = self._find(id)
        if download is None or not download.path or not Path(download.path).is_file():
            self.main.window.toasts.show(strings.UI_SUB_MISSING)
            return
        self._sub_busy = True
        self._sub_title = (download.title or Path(download.path).stem)[:80]
        cancel = threading.Event()
        self._sub_cancel = cancel
        video = Path(download.path)
        data_dir = user_paths().base
        self.view.show_subtitle_progress(self._sub_title, -1, strings.UI_SUB_START)

        def run() -> None:
            try:
                out = subtitles.generate_spanish_srt(
                    video,
                    data_dir,
                    on_progress=self._sub_signals.progress.emit,
                    cancel=cancel,
                )
                self._sub_signals.done.emit(out.name)
            except subtitles.SubtitleCanceled:
                self._sub_signals.canceled.emit()
            except Exception as exc:
                self._sub_signals.failed.emit(str(exc))

        threading.Thread(target=run, daemon=True).start()

    def _cancel_subtitles(self) -> None:
        if self._sub_cancel is not None:
            self._sub_cancel.set()

    def _sub_progress(self, percent: int, message: str) -> None:
        self.view.show_subtitle_progress(self._sub_title, percent, message)

    def _sub_done(self, filename: str) -> None:
        self._sub_busy = False
        self._sub_cancel = None
        self.view.hide_subtitle_progress()
        self.view.refresh_badges()
        self.main.window.toasts.show(strings.UI_SUB_DONE.format(name=filename))

    def _sub_canceled(self) -> None:
        self._sub_busy = False
        self._sub_cancel = None
        self.view.hide_subtitle_progress()
        self.main.window.toasts.show(strings.UI_SUB_CANCELED)

    def _sub_failed(self, reason: str) -> None:
        self._sub_busy = False
        self._sub_cancel = None
        self.view.hide_subtitle_progress()
        self.main.window.toasts.show(strings.UI_SUB_ERROR.format(reason=reason))
