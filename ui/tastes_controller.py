"""Pregunta los gustos la primera vez y los muestra al PC principal."""

import strings
from core.api_schema import DeviceReactionsList, DeviceTastesList, Settings, Tastes
from ui import nav
from ui.controller import Controller
from ui.suggestions_controller import can_recommend
from ui.views.suggestions import SuggestionsView


class TastesController:
    """Al primer arranque abre el diálogo; luego, desde «Mis gustos»."""

    def __init__(self, view: SuggestionsView, main: Controller) -> None:
        self.view, self.main = view, main
        self.settings: Settings | None = None
        self._asked = False
        view.tastes_button.clicked.connect(self.edit)
        main.settings_changed.connect(self._settings)
        main.window.sidebar.selected.connect(self._entered)

    def _settings(self, settings: Settings) -> None:
        first = self.settings is None
        self.settings = settings
        self.view.others.setVisible(can_recommend(settings))
        if first and not self._asked:
            self._asked = True
            self.main.client.tastes(self._first, self.main._failed)

    def _first(self, current: Tastes) -> None:
        self.view.set_spicy(current.answered and current.adult)
        if not current.answered:
            self._ask(current)

    def edit(self) -> None:
        self.main.client.tastes(self._ask, self.main._failed)

    def _ask(self, current: Tastes) -> None:
        can_share = bool(self.settings and not self.settings.sync_main)
        chosen = self.main.dialogs.ask_tastes(current, can_share)

        def saved(done: Tastes) -> None:
            self.view.set_spicy(done.answered and done.adult)
            self.main.window.toasts.show(strings.UI_TASTE_SAVED)

        self.main.client.set_tastes(chosen, saved, self.main._failed)

    def _entered(self, index: int) -> None:
        if index == nav.SUGGESTIONS and self.settings and can_recommend(self.settings):
            self.main.client.other_tastes(self._others, self.main._failed)
            self.main.client.other_reactions(self._others_hot, self.main._failed)

    def _others(self, answer: DeviceTastesList) -> None:
        if not answer.items:
            self.view.others.setText(strings.UI_TASTE_OTHERS_NONE)
            return
        lines = []
        for item in answer.items:
            names = ", ".join(strings.UI_TASTE_LABELS.get(t, t) for t in item.tags)
            lines.append(f"{item.device}: {names or strings.UI_TASTE_NO_TAGS}")
        self.view.others.setText(
            strings.UI_TASTE_OTHERS.format(lines=" · ".join(lines))
        )

    def _others_hot(self, answer: DeviceReactionsList) -> None:
        lines = []
        for item in answer.items:
            titles = [r.title for r in item.items if r.value == "hot" and r.title]
            if titles:
                lines.append(f"{item.device}: " + "; ".join(titles[-3:]))
        self.view.others_hot.setText(
            strings.UI_REACT_OTHERS.format(lines=" · ".join(lines)) if lines else ""
        )
        self.view.others_hot.setVisible(bool(lines))
