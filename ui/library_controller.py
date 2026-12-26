"""Conecta la Biblioteca con la API: cargar, reproducir y etiquetar."""

import strings
from core.api_schema import (
    Download,
    DownloadList,
    ReactionSet,
    Recommend,
    RecommendationList,
    Settings,
    TagMap,
    TagSet,
)
from core.contracts import JobState
from core.sync import share
from ui import home, nav
from ui.controller import Controller
from ui.suggestions_controller import can_recommend
from ui.views.library import LibraryView
from ui.widgets.error_actions import Action

LIMIT = 500


class LibraryController:
    """Al entrar en la pestaña pide lo completado y sus etiquetas."""

    def __init__(self, view: LibraryView, main: Controller) -> None:
        self.view, self.main = view, main
        self._ticket = 0
        view.play.connect(lambda id: self._open(id, Action.PLAY))
        view.folder.connect(lambda id: self._open(id, Action.OPEN_FOLDER))
        view.edit_tags.connect(self._edit_tags)
        view.recommend.connect(self._recommend)
        view.open_link.connect(self._open_link)
        view.react.connect(self._react)
        view.copy_link.connect(self._copy_link)
        view.delete.connect(self._delete)
        main.settings_changed.connect(self._settings)
        main.window.sidebar.selected.connect(self._entered)

    def _settings(self, settings: Settings) -> None:
        self.view.can_recommend = can_recommend(settings)

    def _recommend(self, id: str) -> None:
        item = self._find(id)
        if item is None:
            return
        request = Recommend(
            url=item.url,
            title=item.title,
            site=item.site,
            thumbnail_url=item.thumbnail_url,
            duration_s=item.duration_s,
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
