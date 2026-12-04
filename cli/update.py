"""Actualización de yt-dlp (`actualizar-ytdlp`)."""

from typing import Annotated

import typer

import strings
from core.engine.ytdlp import default_binary
from core.updater import ytdlp


def update_ytdlp(
    restore: Annotated[
        bool, typer.Option("--restaurar", help=strings.H_UPDATE_RESTORE)
    ] = False,
) -> None:
    """Pone la última versión verificada de yt-dlp, o la anterior con --restaurar."""
    binary = default_binary()
    try:
        if restore:
            version = ytdlp.restore(binary)
            typer.echo(strings.U_RESTORED.format(version=version))
            return
        result = ytdlp.update(binary)
    except ytdlp.UpdateError as error:
        typer.echo(strings.U_FAILED.format(reason=error), err=True)
        raise typer.Exit(1) from None
    if result.changed:
        typer.echo(
            strings.U_UPDATED.format(before=result.before or "—", after=result.after)
        )
    else:
        typer.echo(strings.U_CURRENT.format(version=result.after))
