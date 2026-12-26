"""Conecta la vista Sugerencias con la API: cargar, buscar de nuevo y descargar."""

import strings
from core.api_schema import (
    CreateResult,
    ReactionList,
    ReactionSet,
    Recommend,
    RecommendationList,
    Settings,
    Suggestion,
    SuggestionKind,
    SuggestionList,
    SyncCheck,
)
from core.contracts import DownloadSpec, DuplicatePolicy
from core.sync import share
from ui import nav
from ui.api_http import ApiFailure
from ui.controller import Controller
from ui.views.suggestions import SuggestionsView

SUGGESTIONS_VIEW = nav.SUGGESTIONS


class SuggestionsController:
    """Pide las sugerencias al entrar en la pestaña y descarga la elegida."""

    def __init__(self, view: SuggestionsView, main: Controller) -> None:
        self.view, self.main = view, main
        self.client = main.client
        self.items: dict[str, Suggestion] = {}
        self._ticket = 0  # respuestas viejas no pisan las nuevas
        self._busy = False
        self.revealed = False  # las sorpresas del principal salen al «Descubrir»
        self._last: SuggestionList | None = None
        view.refresh.connect(lambda: self.load(refresh=True))
        view.download.connect(self.download)
        view.analyze.connect(self.analyze)
        view.open_link.connect(self.open_link)
        view.react.connect(self.react)
        view.remove_reco.connect(self.remove_reco)
        view.copy_link.connect(self.copy_link)
        view.home.reveal.connect(self.reveal)
        view.home.hide_again.connect(self.hide_again)
        view.recommend.connect(self.recommend)
        main.settings_changed.connect(self._settings)
        main.window.sidebar.selected.connect(self._entered)

    def _settings(self, settings: Settings) -> None:
        self.view.reco_bar.setVisible(can_recommend(settings))

    def recommend(self, link: str, note: str = "", target: str = "") -> None:
        self.view.reco_button.setEnabled(False)

        def sent(result: RecommendationList) -> None:
            self.view.reco_button.setEnabled(True)
            self.view.reco_field.clear()
            self.view.reco_note.clear()
            self.main.window.toasts.show(
                strings.UI_RECO_SENT.format(count=len(result.items), limit=result.limit)
            )
            self.load()

        def failed(failure: ApiFailure) -> None:
            self.view.reco_button.setEnabled(True)
            self.main._failed(failure)

        self.client.recommend(
            Recommend(url=link, note=note or None, target=target or None),
            sent,
            failed,
        )

    def _targets(self, check: SyncCheck) -> None:
        settings = self.main.settings
        own = share.file_stem(
            share.device_name(settings.device_name if settings else "")
        )
        names = [d.name for d in check.devices]
        if own and own not in names:
            names.insert(0, own)
        self.view.set_targets(names)

    def _entered(self, index: int) -> None:
        if index == SUGGESTIONS_VIEW and self.main.online and not self._busy:
            self.load()
            if self.view.reco_bar.isVisibleTo(self.view):
                self.client.sync_check(self._targets, self.main._failed)

    def load(self, refresh: bool = False) -> None:
        if self._busy and not refresh:
            return
        self._ticket += 1
        ticket = self._ticket
        self._busy = True
        self.view.set_busy(True)

        def got(answer: SuggestionList) -> None:
            if ticket != self._ticket:
                return
            self._busy = False
            self.view.set_busy(False)
            self.show(answer, status_line(answer))

        def failed(failure: ApiFailure) -> None:
            if ticket != self._ticket:
                return
            self._busy = False
            self.view.set_busy(False)
            self.view.status.setText(strings.UI_SUGGEST_LOAD_FAILED)

        self.client.suggestions(got, failed, refresh=refresh)

    def show(self, answer: SuggestionList, status: str) -> None:
        """Muestra la lista; sin «Descubrir», las recomendaciones van veladas."""
        self._last = answer
        self.items = {item.id: item for item in answer.items}
        sent = [i for i in answer.items if i.kind is SuggestionKind.RECOMMENDED]
        veiled = bool(sent) and not self.revealed
        shown = [i for i in answer.items if not (veiled and i in sent)]
        self.view.home.set_teaser(len(sent), shown=bool(sent) and self.revealed)
        self.view.show_list(shown, status)

    def reveal(self) -> None:
        self.revealed = True
        if self._last is not None:
            for item in self._last.items:
                if item.kind is SuggestionKind.RECOMMENDED:
                    self.client.mark_recommendation(item.url, "revealed")
            self.show(self._last, status_line(self._last))

    def hide_again(self) -> None:
        """Vuelve a velar las recomendaciones del PC principal."""
        self.revealed = False
        if self._last is not None:
            self.show(self._last, status_line(self._last))

    def react(self, id: str, value: str) -> None:
        item = self.items.get(id)
        if item is None:
            return
        request = ReactionSet(url=item.url, title=item.title, value=value)

        def done(_: ReactionList) -> None:
            hot = value == "hot"
            self.main.window.toasts.show(
                strings.UI_REACT_HOT if hot else strings.UI_REACT_COLD
            )
            if not hot:
                self.items.pop(id, None)
                self.view.remove(id)
                if self._last is not None:
                    kept = [i for i in self._last.items if i.id != id]
                    self._last = self._last.model_copy(update={"items": kept})

        self.main.client.set_reaction(request, done, self.main._failed)

    def remove_reco(self, id: str) -> None:
        """Elimina una recomendación recibida (el id de la tarjeta lleva un prefijo)."""
        if id not in self.items:
            return
        real = id.removeprefix("recommended:")

        def done(_: RecommendationList) -> None:
            self.items.pop(id, None)
            self.view.remove(id)
            self.main.window.toasts.show(strings.UI_RECO_REMOVED)
            if self._last is not None:  # que «Volver a ocultar» no la traiga de vuelta
                kept = [i for i in self._last.items if i.id != id]
                self._last = self._last.model_copy(update={"items": kept})
                sent = [i for i in kept if i.kind is SuggestionKind.RECOMMENDED]
                self.view.home.set_teaser(len(sent), shown=bool(sent) and self.revealed)

        self.main.client.dismiss_recommendation(real, done, self.main._failed)

    def open_link(self, id: str) -> None:
        item = self.items.get(id)
        if item is not None:
            if item.kind is SuggestionKind.RECOMMENDED:
                self.client.mark_recommendation(item.url, "opened")
            self.main.dialogs.open_link(item.url)

    def copy_link(self, id: str) -> None:
        item = self.items.get(id)
        if item is not None:
            self.main.dialogs.copy_text(item.url)
            self.main.window.toasts.show(strings.UI_TOAST_LINK_COPIED)

    def analyze(self, id: str) -> None:
        """Abre el panel de análisis en Descargas para elegir calidad antes de bajar."""
        item = self.items.get(id)
        if item is not None:
            self.main.window.sidebar.select(nav.DOWNLOADS)
            self.main.analyze(item.url)

    def download(self, id: str) -> None:
        item = self.items.get(id)
        if item is None:
            return
        policy = (
            DuplicatePolicy.SKIP
            if item.kind in (SuggestionKind.RELATED, SuggestionKind.SEARCH)
            else DuplicatePolicy.RENAME
        )
        spec = DownloadSpec(url=item.url, duplicate_policy=policy)

        def created(result: CreateResult) -> None:
            self.main._created(result)
            self.view.mark_queued(id)
            if item.kind is SuggestionKind.RECOMMENDED:
                self.client.mark_recommendation(item.url, "downloaded")
            self.main.window.toasts.show(strings.UI_TOAST_SUGGEST_QUEUED)

        self.client.create([spec], created, self.main._failed)


def can_recommend(settings: Settings) -> bool:
    """Solo el PC principal con carpeta sincronizada puede recomendar."""
    return bool(settings.sync_main and settings.sync_dir)


def status_line(answer: SuggestionList) -> str:
    """Última búsqueda y, si falló, por qué se muestran las anteriores."""
    if answer.refreshed_at is None:
        line = strings.UI_SUGGEST_NEVER
    else:
        when = answer.refreshed_at.astimezone().strftime("%d/%m %H:%M")
        line = strings.UI_SUGGEST_UPDATED.format(when=when)
    if answer.related_error:
        line = f"{line} " + strings.UI_SUGGEST_ERROR.format(detail=answer.related_error)
    return line
