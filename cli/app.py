"""Comandos principales: analizar, descargar y ejecutar la cola."""

import signal
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import FrameType
from typing import Annotated

import typer

import strings
from cli import output, runtime
from cli.args import (
    ITEMS,
    Agent,
    AskCookie,
    NoCert,
    Origin,
    Proxy,
    Referer,
    build_specs,
    check_ids,
    collect_urls,
    parse_time,
    policy,
    request_context,
)
from cli.doctor import doctor
from cli.manage import history_app, queue_app, register_job_commands
from cli.settings import config_app, cookies_app
from cli.update import update_ytdlp
from core.auth.redact import redact
from core.contracts import (
    DuplicatePolicy,
    EngineError,
    ErrorCode,
    Preset,
)
from core.metadata.files import public_url
from core.queue.manager import QueueManager
from core.queue.urls import check_public
from core.tools import locate

# Sin el volcado de variables locales: ahí podrían salir cookies.
app = typer.Typer(
    help=strings.APP_HELP,
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
)
app.add_typer(queue_app, name="cola", help=strings.H_QUEUE)
app.add_typer(history_app, name="historial", help=strings.H_HISTORY)
app.add_typer(cookies_app, name="cookies", help=strings.H_COOKIES)
app.add_typer(config_app, name="config", help=strings.H_CONFIG)
register_job_commands(app)
app.command("comprobar", help=strings.H_DOCTOR)(doctor)
app.command("actualizar-ytdlp", help=strings.H_UPDATE_YTDLP)(update_ytdlp)


@app.command("analizar", help=strings.H_ANALYZE)
def analyze(
    url: str,
    referer: Referer = None,
    origin: Origin = None,
    user_agent: Agent = None,
    ask_cookie: AskCookie = False,
    proxy: Proxy = None,
    no_check: NoCert = False,
    as_json: Annotated[bool, typer.Option("--json", help=strings.O_JSON)] = False,
) -> None:
    """Análisis previo sin descargar."""
    settings = runtime.load_settings()
    context = request_context(referer, origin, user_agent, ask_cookie, proxy, no_check)
    if context.proxy is None:
        context = context.model_copy(update={"proxy": settings.proxy})
    try:
        check_public(url, settings.allow_private_networks)
        engine = runtime.engine(settings, runtime.cookie_jar())
        info = engine.analyze(url, context)
    except EngineError as error:
        message = strings.ERRORS[error.code]
        detail = error.detail.strip().splitlines()
        if detail:
            message += f"\n{output.plain(redact(detail[-1]))}"
        runtime.fail(message)
    if as_json:
        safe = info.model_copy(update={"url": public_url(info.url)})
        typer.echo(safe.model_dump_json(indent=2))
    else:
        output.media_info(info)


def _interrupt(number: int, frame: FrameType | None) -> None:
    raise KeyboardInterrupt


@contextmanager
def _signals_as_interrupt() -> Iterator[None]:
    """Cerrar la terminal o `kill` deben parar igual que Ctrl+C.

    yt-dlp corre en su propio grupo en Linux: sin esto quedaría huérfano.
    """
    names = ("SIGTERM", "SIGHUP", "SIGBREAK")
    numbers = [getattr(signal, name) for name in names if hasattr(signal, name)]
    previous = {number: signal.signal(number, _interrupt) for number in numbers}
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def _require_ffmpeg() -> None:
    if not (locate("ffmpeg") and locate("ffprobe")):
        runtime.fail(strings.ERRORS[ErrorCode.FFMPEG_MISSING])


def _process(manager: QueueManager, reporter: output.Reporter) -> None:
    """Procesa la cola hasta vaciarla; Ctrl+C la deja lista para continuar."""
    try:
        with _signals_as_interrupt():
            manager.run_until_idle()
    except KeyboardInterrupt:
        previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            manager.shutdown()
        finally:
            signal.signal(signal.SIGINT, previous)
        typer.echo(strings.INTERRUPTED, err=True)
        raise typer.Exit(130) from None


@app.command("descargar", help=strings.H_DOWNLOAD)
def download(
    urls: Annotated[list[str] | None, typer.Argument(help=strings.O_URLS)] = None,
    file: Annotated[Path | None, typer.Option("--archivo", help=strings.O_FILE)] = None,
    preset: Annotated[Preset, typer.Option(help=strings.O_PRESET)] = Preset.BEST,
    audio_format: Annotated[
        str, typer.Option("--formato-audio", help=strings.O_AUDIO_FORMAT)
    ] = "m4a",
    container: Annotated[
        str, typer.Option("--contenedor", help=strings.O_CONTAINER)
    ] = "mp4",
    variant: Annotated[
        str | None, typer.Option("--variante", help=strings.O_VARIANT)
    ] = None,
    audio_ids: Annotated[
        list[str] | None, typer.Option("--audio", help=strings.O_AUDIO_ID)
    ] = None,
    subtitles: Annotated[
        list[str] | None, typer.Option("--subs", help=strings.O_SUBS)
    ] = None,
    start: Annotated[str | None, typer.Option("--inicio", help=strings.O_START)] = None,
    end: Annotated[str | None, typer.Option("--fin", help=strings.O_END)] = None,
    name: Annotated[str | None, typer.Option("--nombre", help=strings.O_NAME)] = None,
    folder: Annotated[
        Path | None, typer.Option("--carpeta", help=strings.O_DIR)
    ] = None,
    duplicates: Annotated[
        DuplicatePolicy | None,
        typer.Option("--duplicados", help=strings.O_DUPLICATES),
    ] = None,
    items: Annotated[
        str | None, typer.Option("--elementos", help=strings.O_ITEMS)
    ] = None,
    referer: Referer = None,
    origin: Origin = None,
    user_agent: Agent = None,
    ask_cookie: AskCookie = False,
    proxy: Proxy = None,
    rate: Annotated[str | None, typer.Option("--limite", help=strings.O_RATE)] = None,
    no_check: NoCert = False,
) -> None:
    """Encola las URLs y procesa la cola hasta terminar."""
    found = collect_urls(urls or [], file)
    trim_start, trim_end = parse_time(start), parse_time(end)
    if trim_end is not None and trim_end <= (trim_start or 0):
        runtime.fail(strings.BAD_TRIM, 2)
    if items is not None and not ITEMS.fullmatch(items):
        runtime.fail(strings.BAD_ITEMS.format(value=items), 2)
    if audio_ids and not variant:
        runtime.fail(strings.AUDIO_NEEDS_VARIANT, 2)
    check_ids(variant, *(audio_ids or []), *(subtitles or []))
    _require_ffmpeg()
    settings = runtime.load_settings()
    fields: dict[str, object] = {
        "preset": preset,
        "audio_format": audio_format,
        "container": container,
        "variant_id": variant,
        "audio_ids": audio_ids or [],
        "subtitle_ids": subtitles or [],
        "trim_start_s": trim_start,
        "trim_end_s": trim_end,
        "filename": name,
        "directory": str(folder.expanduser().resolve()) if folder else None,
        "duplicate_policy": policy(settings, duplicates),
        "playlist_items": items,
        "context": request_context(
            referer, origin, user_agent, ask_cookie, proxy, no_check, rate
        ),
    }
    specs = build_specs(found, fields)
    reporter = output.Reporter()
    invalid = 0
    with runtime.queue_manager(reporter.progress, reporter.change) as manager:
        for spec in specs:
            shown = output.plain(public_url(spec.url))
            try:
                if manager.add(spec) is None:
                    typer.echo(strings.SKIPPED.format(url=shown))
            except EngineError as error:
                invalid += 1
                message = strings.INVALID_URL.format(url=shown, reason=error.detail)
                typer.echo(message, err=True)
        _process(manager, reporter)
    if reporter.summary() or invalid:
        raise typer.Exit(1)


@queue_app.command("ejecutar", help=strings.H_RUN)
def run_queue() -> None:
    """Procesa lo pendiente, incluido lo que quedó a medias."""
    _require_ffmpeg()
    reporter = output.Reporter()
    with runtime.queue_manager(reporter.progress, reporter.change) as manager:
        if manager.idle():
            typer.echo(strings.EMPTY_QUEUE)
            return
        _process(manager, reporter)
    if reporter.summary():
        raise typer.Exit(1)
