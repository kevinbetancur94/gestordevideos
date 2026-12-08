"""Acciones sobre todas las descargas a la vez (botón «Todas las descargas»).

Solo interfaz: repite la acción de cada tarjeta con las llamadas de siempre.
"""

from enum import Enum
from typing import TYPE_CHECKING

import strings
from core.api_schema import Download
from core.contracts import JobState

if TYPE_CHECKING:
    from ui.controller import Controller


class Batch(Enum):
    PAUSE = "pause"
    RESUME = "resume"
    STOP = "stop"
    CANCEL = "cancel"


def live(download: Download) -> bool:
    return download.is_live and download.state is JobState.DOWNLOADING


def targets(batch: Batch, busy: list[Download]) -> list[Download]:
    """A qué descargas se aplica cada acción."""
    if batch is Batch.PAUSE:
        return [d for d in busy if not d.paused]
    if batch is Batch.RESUME:
        return [d for d in busy if d.paused]
    if batch is Batch.STOP:
        return [d for d in busy if live(d)]
    return list(busy)


def run(main: "Controller", value: str) -> None:
    batch = Batch(value)
    chosen = targets(batch, main.model.busy())
    if not chosen:
        main.window.toasts.show(strings.UI_TOAST_BATCH_NONE)
        return
    if batch is Batch.CANCEL and not main.dialogs.confirm_cancel_all(len(chosen)):
        return
    call = {
        Batch.PAUSE: main.client.pause,
        Batch.RESUME: main.client.resume,
        Batch.STOP: main.client.stop,
        Batch.CANCEL: main.client.cancel,
    }[batch]
    for item in chosen:
        call(item.id, on_error=main._failed)
