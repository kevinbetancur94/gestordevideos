"""Dónde buscar ffmpeg, ffprobe y deno: primero lo que trae la app, luego el PATH."""

import os
import shutil
import sys
from pathlib import Path

ENV_DIR = "DESCARGADOR_BIN"


def search_dirs() -> list[Path]:
    """Carpetas propias, en orden: variable de entorno, junto al ejecutable
    empaquetado (`bin/`) y el directorio de datos del usuario."""
    from core.engine.ytdlp import default_binary  # evita un ciclo al importar

    dirs: list[Path] = []
    if os.environ.get(ENV_DIR):
        dirs.append(Path(os.environ[ENV_DIR]))
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent / "bin")
    dirs.append(default_binary().parent)
    return dirs


def locate(name: str) -> str | None:
    """Ruta de la herramienta o `None` si no aparece."""
    suffix = ".exe" if sys.platform == "win32" else ""
    for folder in search_dirs():
        candidate = folder / f"{name}{suffix}"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return shutil.which(name)


def seed_ytdlp() -> bool:
    """Primer arranque de la app empaquetada: copia el yt-dlp que viene en `bin/`
    al directorio de datos, que es donde el actualizador lo mantiene al día."""
    from core.engine.ytdlp import default_binary

    target = default_binary()
    if target.is_file() or not getattr(sys, "frozen", False):
        return False
    bundled = Path(sys.executable).resolve().parent / "bin" / target.name
    if not bundled.is_file():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(bundled, target)
    return True
