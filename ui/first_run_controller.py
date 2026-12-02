"""Lleva el primer arranque: aviso legal, herramientas y carpeta de descargas."""

import strings
from core.api_schema import Health, Settings
from ui import first_run
from ui.controller import Controller


class FirstRunController:
    """Muestra el asistente solo si falta aceptar el aviso vigente."""

    def __init__(self, main: Controller) -> None:
        self.main, self.window = main, main.window
        self.view = main.window.onboarding
        self.active = first_run.needs_onboarding(main.window.store)
        if not self.active:
            return
        self.window.show_onboarding(True)
        self.view.recheck.connect(main._ask_health)
        self.view.finished.connect(self.finish)
        main.health_changed.connect(self._health)
        main.settings_changed.connect(self._settings)
        if main.health:
            self._health(main.health)
        if main.settings:
            self._settings(main.settings)

    def _health(self, health: Health) -> None:
        self.view.show_tools(first_run.tools_of(health))

    def _settings(self, settings: Settings) -> None:
        if not self.view.folder:  # no pisar lo que el usuario ya eligió
            self.view.set_folder(settings.download_dir)
            self.view._refresh()

    def finish(self, folder: str) -> None:
        base = self.main.settings
        if base is None:
            self.window.toasts.show(strings.UI_TOAST_OFFLINE)
            return

        def saved(result: Settings) -> None:
            self.main._got_settings(result)
            first_run.mark_done(self.window.store)
            self.active = False
            self.window.show_onboarding(False)

        settings = base.model_copy(update={"download_dir": folder})
        self.main.client.save_settings(settings, saved, self.main._failed)
