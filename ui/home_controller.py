"""«Para ti»: ánimos, sorpresa y resumen de la semana."""

import random
from pathlib import Path

import strings
from core.api_schema import (
    Download,
    DownloadList,
    SourceCheckList,
    SourceList,
    SuggestionList,
)
from core.contracts import JobState
from ui import home, nav
from ui.api_http import ApiFailure
from ui.controller import Controller
from ui.suggestions_controller import SuggestionsController
from ui.views.suggestions import SuggestionsView
from ui.widgets.error_actions import Action

LIMIT = 500
RECENT = 20


class HomeController:
    def __init__(
        self,
        view: SuggestionsView,
        main: Controller,
        suggestions: SuggestionsController,
    ) -> None:
        self.view, self.main, self.suggestions = view, main, suggestions
        self._last_pick: str | None = None
        self._last_mood: str | None = None
        self._seen_urls: list[str] = []
        self._ticket = 0
        view.home.mood.connect(self.mood)
        view.home.search.connect(self.search)
        view.another_round.connect(self.another_round)
        main.window.settings.edit_sources.connect(self.edit_sources)
        main.window.settings.check_sources.connect(self.check_sources)
        view.similar.connect(self.similar)
        view.play.connect(self.play)
        self._recent: list[Download] = []
        main.window.sidebar.selected.connect(self._entered)

    def _entered(self, index: int) -> None:
        if index == nav.SUGGESTIONS and self.main.online:
            self.view.home.refresh_greeting()
            self.main.client.sources(self._got_sources, self.main._failed)
            self.main.client.history(
                self._got_recent,
                self.main._failed,
                state=JobState.COMPLETED,
                sort="-created_at",
                limit=RECENT,
            )

    def _got_sources(self, result: SourceList) -> None:
        self.view.home.set_sources(
            [(s.name, s.adult) for s in result.items if s.enabled]
        )

    def _got_recent(self, page: DownloadList) -> None:
        self._recent = [d for d in page.items if not d.device]
        self.view.set_recent(self._recent)

    def play(self, id: str) -> None:
        item = next((d for d in self._recent if d.id == id), None)
        if item is not None:
            self.main._open(item.path, Action.PLAY)

    def another_round(self) -> None:
        if self._last_mood:
            self.mood(self._last_mood, exclude=list(self._seen_urls))

    def mood(self, name: str, exclude: list[str] | None = None) -> None:
        if name != self._last_mood:
            self._seen_urls = []
        self._last_mood = name
        self._ticket += 1
        ticket = self._ticket
        self.view.home.set_busy(True)
        self.view.another_button.setEnabled(False)
        self.view.status.setText(strings.UI_SUGGEST_BUSY)

        def got(answer: SuggestionList) -> None:
            if ticket != self._ticket:
                return
            self.view.home.set_busy(False)
            self.view.another_button.setEnabled(True)
            self.view.another_button.setVisible(bool(answer.items))
            for item in answer.items:
                if item.url not in self._seen_urls:
                    self._seen_urls.append(item.url)
            self._seen_urls = self._seen_urls[-60:]
            line = strings.UI_HOME_MOOD_STATUS
            if not answer.items:
                line = strings.UI_HOME_MOOD_EMPTY
            if answer.related_error:
                line = strings.UI_SUGGEST_ERROR.format(detail=answer.related_error)
            self.suggestions.show(answer, line)

        def failed(failure: ApiFailure) -> None:
            if ticket == self._ticket:
                self.view.home.set_busy(False)
                self.view.another_button.setEnabled(True)
                self.view.status.setText(strings.UI_SUGGEST_LOAD_FAILED)

        self.main.client.mood(name, got, failed, exclude=exclude)

    def similar(self, id: str) -> None:
        """Busca más videos parecidos a partir del título de una tarjeta."""
        item = self.suggestions.items.get(id)
        if item is None:
            return
        query = home.query_from_title(item.title)
        if not query:
            return
        self.view.home.search_field.setText(query)
        self.search(query, self.view.home.is_adult_selected())

    def search(self, text: str, adult: bool = False) -> None:
        self._last_mood = None
        self._seen_urls = []
        self.view.another_button.setVisible(False)
        self._ticket += 1
        ticket = self._ticket
        self.view.home.set_busy(True)
        self.view.status.setText(strings.UI_SEARCH_BUSY.format(q=text))

        def got(answer: SuggestionList) -> None:
            if ticket != self._ticket:
                return
            self.view.home.set_busy(False)
            line = strings.UI_SEARCH_STATUS.format(q=text)
            if not answer.items:
                line = strings.UI_SEARCH_EMPTY.format(q=text)
            if answer.related_error:
                line = strings.UI_SUGGEST_ERROR.format(detail=answer.related_error)
            self.suggestions.show(answer, line)

        def failed(failure: ApiFailure) -> None:
            if ticket == self._ticket:
                self.view.home.set_busy(False)
                self.view.status.setText(strings.UI_SUGGEST_LOAD_FAILED)

        source = self.view.home.selected_source()
        self.main.client.search(text, got, failed, adult, source)

    def edit_sources(self) -> None:
        self.main.client.sources(self._ask_sources, self.main._failed)

    def _ask_sources(self, current: SourceList) -> None:
        text = self.main.dialogs.ask_sources(home.format_sources(current.items))
        if text is None:
            return

        def saved(result: SourceList) -> None:
            self._got_sources(result)
            count = len(result.items)
            self.main.window.toasts.show(strings.UI_SRC_SAVED.format(count=count))

        self.main.client.set_sources(home.parse_sources(text), saved, self.main._failed)

    def check_sources(self) -> None:
        self.main.window.toasts.show(strings.UI_SRC_CHECKING)
        self.main.client.check_sources(self._report_sources, self.main._failed)

    def _report_sources(self, result: SourceCheckList) -> None:
        if not result.items:
            self.main.window.toasts.show(strings.UI_SRC_CHECK_NONE)
            return
        self.main.dialogs.show_text(
            strings.UI_SRC_REPORT_TITLE, home.format_report(result.items)
        )
        bad = {c.template for c in result.items if c.status != "ok"}
        if bad and self.main.dialogs.confirm_disable_sources(len(bad)):
            self.main.client.sources(
                lambda cur: self._disable(cur, bad), self.main._failed
            )

    def _disable(self, current: SourceList, bad: set[str]) -> None:
        items = [
            s.model_copy(update={"enabled": s.enabled and s.template not in bad})
            for s in current.items
        ]

        def saved(result: SourceList) -> None:
            self._got_sources(result)
            self.main.window.toasts.show(strings.UI_SRC_DISABLED.format(count=len(bad)))

        self.main.client.set_sources(items, saved, self.main._failed)

    def surprise(self) -> None:
        self.main.client.history(
            self.pick, self.main._failed, state=JobState.COMPLETED, limit=LIMIT
        )

    def pick(self, page: DownloadList) -> None:
        """Un video al azar, distinto del anterior, y lo abre.

        Sale del historial y de lo que haya hoy en la carpeta de descargas, así que
        sigue funcionando si la persona cambió de carpeta o añadió videos a mano.
        """
        titles: dict[str, str] = {}  # ruta -> título
        for d in page.items:
            if d.path and Path(d.path).is_file():
                titles[str(Path(d.path))] = d.title or d.url
        folder = self.main.settings.download_dir if self.main.settings else ""
        if folder:
            for found in home.videos_in(folder):
                titles.setdefault(str(found), found.stem)
        options = [p for p in titles if p != self._last_pick]
        if not options:
            self.main.window.toasts.show(strings.UI_HOME_SURPRISE_NONE)
            return
        chosen = random.choice(options)
        self._last_pick = chosen
        self.main.window.toasts.show(
            strings.UI_HOME_SURPRISE_PICK.format(title=titles[chosen])
        )
        self.main._open(chosen, Action.PLAY)
