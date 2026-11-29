"""Archivos del usuario y cerrojo de la cola, compartidos por la CLI y la API."""

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.storage import config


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

    @property
    def logs(self) -> Path:
        """Registros por descarga."""
        return self.base / "registros"

    @property
    def secrets(self) -> Path:
        """Secretos por descarga."""
        return self.base / "secretos"

    @property
    def api(self) -> Path:
        """Token y puerto de la API local."""
        return self.base / "api.json"


def user_paths() -> Paths:
    """Rutas del usuario; el directorio se crea privado."""
    base = config.config_dir()
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    return Paths(base)


def try_lock(path: Path) -> Callable[[], None] | None:
    """Cerrojo exclusivo sin esperar; el sistema lo libera si el proceso muere.

    Devuelve la función que lo suelta, o `None` si lo tiene otro.
    """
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
