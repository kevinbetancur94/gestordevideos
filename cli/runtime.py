"""Montaje del núcleo para la línea de comandos y cerrojo de la cola.

`QueueManager` devuelve a la cola lo que quedó a medias al crearse, así que solo
un proceso puede tenerlo a la vez: de lo contrario pisaría descargas en marcha.
"""

import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

import typer

import strings
from core.api_schema import Settings
from core.auth.cookies import CookieError, CookieJar
from core.auth.secrets import SecretStore
from core.engine.download import YtDlpEngine
from core.queue.manager import QueueManager
from core.queue.worker import ProgressSink, Worker
from core.storage import config
from core.storage.database import Database, JobRecord
from core.storage.joblog import JobLog


def fail(message: str, code: int = 1) -> NoReturn:
    """Muestra el motivo y termina."""
    typer.echo(message, err=True)
    raise typer.Exit(code)


@dataclass(frozen=True)
class Paths:
    """Archivos de la aplicación dentro del directorio de configuración."""

    base: Path

    @property
    def settings(self) -> Path:
        """Ajustes en TOML."""
        return self.base / "config.toml"

    @property
    def database(self) -> Path:
        """Cola e historial."""
        return self.base / "descargas.db"

    @property
    def cookies(self) -> Path:
        """Jarra compartida."""
        return self.base / "cookies.txt"

    @property
    def lock(self) -> Path:
        """Cerrojo de la cola."""
        return self.base / "cola.lock"


def paths() -> Paths:
    """Rutas del usuario; el directorio se crea privado."""
    base = config.config_dir()
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    return Paths(base)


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
    return JobLog(paths().base / "registros")


def secret_store() -> SecretStore:
    """Secretos por descarga."""
    return SecretStore(paths().base / "secretos")


@contextmanager
def database() -> Iterator[Database]:
    """Base de datos para consultar; no toca los estados."""
    db = Database(paths().database)
    try:
        yield db
    finally:
        db.close()


def engine(settings: Settings, jar: CookieJar) -> YtDlpEngine:
    """Motor con la concurrencia y los reintentos configurados."""
    return YtDlpEngine(
        jar=jar,
        fragments=settings.fragment_concurrency,
        retries=settings.segment_retries,
    )


def _try_lock(path: Path) -> Callable[[], None] | None:
    """Cerrojo exclusivo sin esperar; el sistema lo libera si el proceso muere."""
    handle = path.open("a+b")
    try:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle.close  # cerrar libera el cerrojo en ambos sistemas


@contextmanager
def queue_manager(
    on_progress: ProgressSink = lambda job_id, progress: None,
    on_change: Callable[[Database, str], None] = lambda db, job_id: None,
) -> Iterator[QueueManager]:
    """Gestor de la cola, solo si ningún otro proceso lo tiene."""
    settings, jar = load_settings(), cookie_jar()
    release = _try_lock(paths().lock)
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
