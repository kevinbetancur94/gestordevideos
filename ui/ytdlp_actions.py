"""Actualizar o restaurar yt-dlp desde la ventana (botón de ajustes o de un error)."""

from typing import TYPE_CHECKING

import strings
from core.api_schema import ToolUpdate

if TYPE_CHECKING:
    from ui.controller import Controller


def update(main: "Controller", retry_id: str | None = None) -> None:
    """Actualiza yt-dlp y, si cambió, reintenta la descarga que falló por eso."""
    main.window.toasts.show(strings.UI_TOAST_YTDLP_RUNNING)

    def done(result: ToolUpdate) -> None:
        main._ask_health()
        if not result.changed:
            main.window.toasts.show(
                strings.UI_TOAST_YTDLP_CURRENT.format(after=result.after)
            )
            return
        retrying = retry_id is not None
        template = (
            strings.UI_TOAST_YTDLP_UPDATED_RETRY
            if retrying
            else strings.UI_TOAST_YTDLP_UPDATED
        )
        main.window.toasts.show(template.format(after=result.after))
        if retry_id is not None:
            main.client.retry(retry_id, on_error=main._failed)

    main.client.update_ytdlp(done, main._failed)


def restore(main: "Controller") -> None:
    """Vuelve al yt-dlp anterior."""

    def done(result: ToolUpdate) -> None:
        main._ask_health()
        main.window.toasts.show(
            strings.UI_TOAST_YTDLP_RESTORED.format(after=result.after)
        )

    main.client.restore_ytdlp(done, main._failed)
