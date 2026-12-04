"""Montaje del núcleo para la línea de comandos y cerrojo de la cola.

`QueueManager` devuelve a la cola lo que quedó a medias al crearse, así que solo
un proceso puede tenerlo a la vez: de lo contrario pisaría descargas en marcha.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import NoReturn

import typer

import strings
from core.api_schema import Settings
from core.auth.cookies import CookieError, CookieJar
from core.auth.secrets import SecretStore
from core.engine.chain import ChainEngine
from core.engine.download import YtDlpEngine
from core.generic.engine import GenericEngine
from core.queue.manager import QueueManager
from core.queue.worker import ProgressSink, Worker
from core.storage import config
from core.storage.database import Database, JobRecord
from core.storage.joblog import JobLog
from core.storage.paths import Paths, try_lock, user_paths


def fail(message: str, code: int = 1) -> NoReturn:
    """Muestra el motivo y termina."""
    typer.echo(message, err=True)
    raise typer.Exit(code)


def paths() -> Paths:
    """Rutas del usuario."""
    return user_paths()


def load_settings() -> Settings:
    """Ajustes actuales; un archivo roto detiene el comando."""
    try:
        return config.load(paths().settings)
    except config.ConfigError as error:
        fail(strings.BAD_CONFIG.format(reason=error))


def cookie_jar() -> CookieJar:
    """Jarra del usuario."""
    try:
        return CookieJar(paths().cookies)
    except CookieError as error:
        fail(strings.BAD_COOKIES.format(reason=error))


def job_log() -> JobLog:
    """Registros por descarga."""
    return JobLog(paths().logs)


def secret_store() -> SecretStore:
    """Secretos por descarga."""
    return SecretStore(paths().secrets)


@contextmanager
def database() -> Iterator[Database]:
    """Base de datos para consultar; no toca los estados."""
    db = Database(paths().database)
    try:
        yield db
    finally:
        db.close()


def engine(settings: Settings, jar: CookieJar) -> ChainEngine:
    """yt-dlp y, si no resuelve, el motor genérico; con lo configurado."""
    ytdlp = YtDlpEngine(
        jar=jar,
        fragments=settings.fragment_concurrency,
        retries=settings.segment_retries,
    )
    return ChainEngine(ytdlp, GenericEngine(settings, jar))


@contextmanager
def queue_manager(
    on_progress: ProgressSink = lambda job_id, progress: None,
    on_change: Callable[[Database, str], None] = lambda db, job_id: None,
) -> Iterator[QueueManager]:
    """Gestor de la cola, solo si ningún otro proceso lo tiene."""
    settings, jar = load_settings(), cookie_jar()
    release = try_lock(paths().lock)
    if release is None:
        fail(strings.BUSY)
    try:
        with database() as db:
            worker = Worker(
                db,
                engine(settings, jar),
                settings,
                secret_store(),
                jar=jar,
                log=job_log(),
            )
            yield QueueManager(
                worker,
                on_progress=on_progress,
                on_change=lambda job_id: on_change(db, job_id),
            )
    finally:
        release()


def find_job(db: Database, prefix: str) -> JobRecord:
    """Busca por ID completo o por un prefijo sin ambigüedad."""
    items, _ = db.search(limit=-1)
    found = [job for job in items if prefix and job.id.startswith(prefix.lower())]
    if not found:
        fail(strings.NOT_FOUND.format(job=prefix))
    if len(found) > 1:
        fail(strings.AMBIGUOUS.format(job=prefix))
    return found[0]
