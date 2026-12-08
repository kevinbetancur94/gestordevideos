"""Actualizar la propia aplicación desde la ventana (al abrir o desde Ajustes)."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer

import strings
from core.api_schema import AppUpdate

if TYPE_CHECKING:
    from ui.controller import Controller

QUIT_DELAY_MS = 1500  # deja leer el aviso antes de que el instalador cierre la app


def check(main: "Controller", silent: bool) -> None:
    """Pregunta si hay versión nueva; `silent` no avisa de errores ni de «al día»."""

    def got(status: AppUpdate) -> None:
        if not status.available:
            if not silent:
                main.window.toasts.show(strings.UI_TOAST_APP_CURRENT)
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


def check_on_start(main: "Controller") -> None:
    """Una sola consulta silenciosa, cuando la API responde por primera vez."""
    fired: list[bool] = []

    def connected() -> None:
        if not fired:
            fired.append(True)
            check(main, silent=True)

    main.events.connected.connect(connected)
