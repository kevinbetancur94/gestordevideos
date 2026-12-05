"""Pide las estadísticas al entrar en la pestaña o al pulsar «Actualizar»."""

from core.api_schema import Stats
from ui import nav
from ui.controller import Controller
from ui.views.stats import StatsView


class StatsController:
    def __init__(self, view: StatsView, main: Controller) -> None:
        self.view, self.main = view, main
        self._ticket = 0
        view.refresh.connect(self.load)
        main.window.sidebar.selected.connect(self._entered)

    def _entered(self, index: int) -> None:
        if index == nav.STATS and self.main.online:
            self.load()

    def load(self) -> None:
        self._ticket += 1
        ticket = self._ticket

        def got(stats: Stats) -> None:
            if ticket == self._ticket:
                self.view.show_stats(stats)

        self.main.client.stats(got, self.main._failed)
