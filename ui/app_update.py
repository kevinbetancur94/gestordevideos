"""Actualizar la propia aplicación desde la ventana (al abrir o desde Ajustes)."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QSettings, QTimer

import strings
from core.api_schema import AppUpdate

if TYPE_CHECKING:
    from ui.controller import Controller

AUTO_KEY = "app/actualizar_sola"
QUIT_DELAY_MS = 1500  # deja leer el aviso antes de que el instalador cierre la app


def is_source_build(version: str) -> bool:
    """«dev»: se ejecuta desde el código fuente, no desde el instalador."""
    return not all(part.isdigit() for part in version.split("."))


def check(main: "Controller", silent: bool) -> None:
    """Pregunta si hay versión nueva; `silent` no avisa de errores ni de «al día»."""

    def got(status: AppUpdate) -> None:
        if not status.available:
            if not silent:
                line = (
                    strings.UI_TOAST_APP_DEV
                    if is_source_build(status.current)
                    else strings.UI_TOAST_APP_CURRENT
                )
                main.window.toasts.show(line)
            return
        busy = main.model.busy_count()
        if main.dialogs.confirm_update(
            status.current, status.latest, status.notes, busy
        ):
            apply(main)

    main.client.app_update(got, None if silent else main._failed)


def apply(main: "Controller") -> None:
    """Descarga e instala; al terminar la app se cierra y el instalador la reabre."""
    main.window.toasts.show(strings.UI_TOAST_APP_DOWNLOADING)

    def done(status: AppUpdate) -> None:
        main.window.toasts.show(strings.UI_TOAST_APP_INSTALLING.format(v=status.latest))
        QTimer.singleShot(QUIT_DELAY_MS, main.window.quit)

    main.client.apply_app_update(done, main._failed)


def auto_enabled(store: QSettings) -> bool:
    """Por defecto la app se actualiza sola cuando no hay descargas pendientes."""
    return bool(store.value(AUTO_KEY, True, type=bool))


def remember_auto(store: QSettings, on: bool) -> None:
    store.setValue(AUTO_KEY, on)


class AutoUpdate:
    """Instala sin preguntar, pero solo cuando no hay nada en curso ni en cola."""

    def __init__(self, main: "Controller") -> None:
        self.main = main
        self.wanted = False  # hay versión nueva por instalar
        self.applying = False
        self._was_busy = False
        main.model.listed.connect(self._tick)
        main.model.changed.connect(self._tick)

    def found(self) -> None:
        self.wanted = True
        self._tick()

    def _tick(self, *_: object) -> None:
        main = self.main
        if not main.model.loaded or self.applying:
            return
        busy = main.model.busy_count() > 0
        if self.wanted and not busy:
            self.applying = True
            apply(main)
        elif self._was_busy and not busy and not self.wanted:
            self._look()  # la cola acaba de vaciarse: buen momento para mirar
        self._was_busy = busy

    def _look(self) -> None:
        def got(status: AppUpdate) -> None:
            if status.available:
                self.found()

        self.main.client.app_update(got, None)


def check_on_start(main: "Controller") -> None:
    """Una sola consulta silenciosa, cuando la API responde por primera vez."""
    fired: list[bool] = []
    auto = AutoUpdate(main) if auto_enabled(main.window.store) else None

    def connected() -> None:
        if fired:
            return
        fired.append(True)
        if auto is None:
            check(main, silent=True)
            return

        def got(status: AppUpdate) -> None:
            if status.available:
                auto.found()

        main.client.app_update(got, None)

    main.events.connected.connect(connected)
