"""Control de la cola, historial, registros y apertura de archivos."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer

import strings
from cli import output, runtime
from core.contracts import JobState
from core.queue.manager import QueueManager
from core.storage.database import JobRecord

queue_app = typer.Typer(no_args_is_help=True)
history_app = typer.Typer(no_args_is_help=True)

_PLAYABLE = (".mp4", ".mkv", ".webm", ".m4a", ".mp3", ".opus", ".mov", ".ts",
             ".ogg", ".flac", ".wav", ".aac")  # fmt: skip
_SUBTITLE = r"(\.[\w-]+)?\.(vtt|srt|ass|lrc)"
_FINISHED = (JobState.FAILED, JobState.CANCELED)

JobId = Annotated[str, typer.Argument(metavar="ID")]


def _refuse(job: JobRecord) -> None:
    runtime.fail(strings.WRONG_STATE.format(state=output.state_name(job)))


def _control(prefix: str, allowed: tuple[JobState, ...], done: str) -> tuple[str, str]:
    """Valida el estado antes de actuar; devuelve el ID completo y el aviso."""
    with runtime.database() as db:
        job = runtime.find_job(db, prefix)
    if job.state not in allowed:
        _refuse(job)
    return job.id, done.format(job=job.id[: output.SHORT_ID])


@queue_app.command("pausar", help=strings.H_PAUSE)
def pause(job: JobId) -> None:
    """Solo tiene sentido en cola: si algo corre, la cola está ocupada."""
    with runtime.queue_manager() as manager:
        job_id, message = _control(job, (JobState.QUEUED,), strings.DONE_PAUSE)
        manager.pause(job_id)
    typer.echo(message)


@queue_app.command("reanudar", help=strings.H_RESUME)
def resume(job: JobId) -> None:
    """Quita la pausa."""
    with runtime.queue_manager() as manager:
        job_id, message = _control(job, (JobState.QUEUED,), strings.DONE_RESUME)
        manager.resume(job_id)
    typer.echo(message)


@queue_app.command("cancelar", help=strings.H_CANCEL)
def cancel(
    job: JobId,
    delete_part: Annotated[
        bool, typer.Option("--borrar-parcial", help=strings.O_DELETE_PART)
    ] = False,
) -> None:
    """Cancela; los parciales se conservan salvo que se pida borrarlos."""
    allowed = (JobState.QUEUED, *(_FINISHED if delete_part else ()))
    with runtime.queue_manager() as manager:
        job_id, message = _control(job, allowed, strings.DONE_CANCEL)
        manager.cancel(job_id, delete_part)
    typer.echo(message)


@queue_app.command("reintentar", help=strings.H_RETRY)
def retry(job: JobId) -> None:
    """Vuelve a encolar."""
    with runtime.queue_manager() as manager:
        job_id, message = _control(job, _FINISHED, strings.DONE_RETRY)
        manager.retry(job_id)
    typer.echo(message)


@queue_app.command("descartar", help=strings.H_DISMISS)
def dismiss(job: JobId) -> None:
    """La descarga sigue en el historial, marcada."""
    with runtime.queue_manager() as manager:
        job_id, message = _control(job, (JobState.FAILED,), strings.DONE_DISMISS)
        manager.db.update(job_id, dismissed=True)
    typer.echo(message)


@history_app.command("listar", help=strings.H_LIST)
def history(
    text: Annotated[str, typer.Option("--buscar", help=strings.O_SEARCH)] = "",
    state: Annotated[
        JobState | None, typer.Option("--estado", help=strings.O_STATE)
    ] = None,
    site: Annotated[str | None, typer.Option("--sitio", help=strings.O_SITE)] = None,
    limit: Annotated[int, typer.Option("--limite", min=1, help=strings.O_LIMIT)] = 50,
) -> None:
    """Consulta sin tocar la cola."""
    with runtime.database() as db:
        items, total = db.search(text, state, site, limit=limit)
    if not items:
        typer.echo(strings.EMPTY_HISTORY)
        return
    for job in items:
        typer.echo(output.history_line(job))
    typer.echo(strings.TOTAL.format(shown=len(items), total=total))


def job_files(job: JobRecord) -> list[Path]:
    """El archivo final y sus acompañantes; nada con otro nombre."""
    if not job.path:
        return []
    main = Path(job.path)
    stem = main.name.removesuffix(main.suffix)
    pattern = re.compile(re.escape(stem) + _SUBTITLE)
    found = [main] if main.is_file() else []
    if main.parent.is_dir():
        found += [
            path
            for path in main.parent.iterdir()
            if path.name == f"{stem}.info.json" or pattern.fullmatch(path.name)
        ]
    return found


def _delete_files(job: JobRecord, manager: QueueManager) -> None:
    with_same_path = [
        other
        for other in manager.db.search(limit=-1)[0]
        if other.id != job.id and other.path == job.path
    ]
    if not with_same_path:  # otra entrada puede apuntar al mismo archivo
        for path in job_files(job):
            path.unlink(missing_ok=True)
    shutil.rmtree(manager.worker.work_dir(job), ignore_errors=True)


@history_app.command("eliminar", help=strings.H_REMOVE)
def remove(
    job: JobId,
    delete_file: Annotated[
        bool, typer.Option("--borrar-archivo", help=strings.O_DELETE_FILE)
    ] = False,
    yes: Annotated[bool, typer.Option("--si", help=strings.O_YES)] = False,
) -> None:
    """Quita la entrada; los archivos solo si se piden y se confirma."""
    with runtime.database() as db:
        record = runtime.find_job(db, job)
    if delete_file and not yes:
        title = output.plain(record.title) or record.id[: output.SHORT_ID]
        if not typer.confirm(strings.CONFIRM_REMOVE.format(title=title)):
            typer.echo(strings.ABORTED)
            raise typer.Exit(1)
    with runtime.queue_manager() as manager:
        record = manager.db.get(record.id)
        if delete_file:
            _delete_files(record, manager)
        manager.db.delete(record.id)
        manager.worker.secrets.delete(record.id)
        if manager.worker.log:
            manager.worker.log.delete(record.id)
    typer.echo(strings.DONE_REMOVE.format(job=record.id[: output.SHORT_ID]))


def _completed_file(prefix: str) -> Path:
    with runtime.database() as db:
        job = runtime.find_job(db, prefix)
    path = Path(job.path) if job.path else None
    if job.state is not JobState.COMPLETED or not path or not path.is_file():
        runtime.fail(strings.NO_FILE)
    return path


def open_path(path: Path) -> None:
    """Abre con la aplicación predeterminada del sistema, sin shell."""
    try:
        if sys.platform == "win32":
            os.startfile(path)
        else:
            tool = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.run([tool, str(path)], check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        runtime.fail(strings.CANNOT_OPEN.format(reason=error))


def register_job_commands(app: typer.Typer) -> None:
    """Añade a la raíz `registro`, `abrir` y `reproducir`."""

    @app.command("registro", help=strings.H_LOG)
    def log(
        job: JobId,
        target: Annotated[
            Path | None, typer.Option("--exportar", help=strings.O_EXPORT)
        ] = None,
    ) -> None:
        with runtime.database() as db:
            job_id = runtime.find_job(db, job).id
        text = runtime.job_log().read(job_id)
        if not text:
            typer.echo(strings.EMPTY_LOG)
        elif target:
            try:
                target.write_text(text, encoding="utf-8")
            except OSError as error:
                runtime.fail(strings.CANNOT_WRITE.format(path=target, reason=error))
            typer.echo(strings.EXPORTED.format(path=target))
        else:
            for line in text.splitlines():
                typer.echo(output.plain(line))

    @app.command("abrir", help=strings.H_OPEN)
    def open_folder(job: JobId) -> None:
        open_path(_completed_file(job).parent)

    @app.command("reproducir", help=strings.H_PLAY)
    def play(job: JobId) -> None:
        path = _completed_file(job)
        if path.suffix.lower() not in _PLAYABLE:
            runtime.fail(strings.NOT_PLAYABLE)
        open_path(path)
