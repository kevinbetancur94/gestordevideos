"""Respaldo de las fuentes: pedirle a yt-dlp la lista de videos de una página.

Cuando el lector de HTML no reconoce nada (el sitio carga los videos con JavaScript o
pide verificar la edad), yt-dlp a veces sí entiende esa dirección: muchos de sus
extractores aceptan páginas de búsqueda y devuelven los videos sin descargarlos. Solo
se aceptan resultados que yt-dlp entrega como lista; una página que resuelve a un solo
video no es una lista de resultados.
"""

import json
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from core.auth.redact import redact
from core.engine.ytdlp import default_binary
from core.suggest.related import Found, _duration, _thumbnail, normalize

LIST_TIMEOUT_S = 45
PROBE_TIMEOUT_S = 18
WALL_CODES = ("403", "410", "429", "503")


def walled(error: object) -> bool:
    """El sitio rechazó la petición (muro anti-robots): vale intentarlo con yt-dlp."""
    text = str(getattr(error, "detail", None) or error)
    return any(code in text for code in WALL_CODES)


def parse_listing(output: str, page_url: str, reason: str, limit: int) -> list[Found]:
    """Videos de la salida JSON de `yt-dlp --flat-playlist --dump-single-json`."""
    try:
        data = json.loads(output)
    except ValueError:
        return []
    entries = data.get("entries") if isinstance(data, dict) else None
    host = (urlsplit(page_url).hostname or "").removeprefix("www.")
    found: list[Found] = []
    seen: set[str] = set()
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        url = entry.get("webpage_url") or entry.get("url")
        title = entry.get("title")
        if not (isinstance(url, str) and url.startswith("http") and title):
            continue
        key = normalize(url)
        if key in seen:
            continue
        seen.add(key)
        found.append(
            Found(
                title=str(title)[:200],
                url=url,
                site=host,
                thumbnail=_thumbnail(entry),
                duration_s=_duration(entry),
                reason=reason,
            )
        )
        if len(found) >= limit:
            break
    return found


def list_page(
    url: str,
    reason: str,
    limit: int,
    proxy: str | None = None,
    command: list[str] | None = None,
    cookies: Path | None = None,
) -> list[Found]:
    """Vacío si yt-dlp no entiende la página; lanza `RuntimeError` si no pudo correr."""
    args = [
        *(command or [str(default_binary())]),
        "--ignore-config",
        "--no-plugin-dirs",
        "--encoding",
        "utf-8",
        "--dump-single-json",
        "--flat-playlist",
        "--playlist-end",
        str(limit),
        "--ignore-errors",
        "--no-warnings",
        *(["--proxy", proxy] if proxy else []),
        *(["--cookies", str(cookies)] if cookies else []),
        url,
    ]
    try:
        done = subprocess.run(
            args,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=LIST_TIMEOUT_S,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(type(error).__name__) from None
    found = parse_listing(done.stdout, url, reason, limit)
    if not found and done.returncode:
        raise RuntimeError(redact(done.stderr.strip()[-300:]))
    return found


def probe_video(
    url: str,
    proxy: str | None = None,
    command: list[str] | None = None,
    cookies: Path | None = None,
) -> str | None:
    """Comprueba con yt-dlp si el video tiene formatos descargables.

    Devuelve `None` si sirve, o el motivo breve si no se puede descargar.
    """
    args = [
        *(command or [str(default_binary())]),
        "--ignore-config",
        "--no-plugin-dirs",
        "--encoding",
        "utf-8",
        "--dump-single-json",
        "--no-playlist",
        "--no-warnings",
        *(["--proxy", proxy] if proxy else []),
        *(["--cookies", str(cookies)] if cookies else []),
        url,
    ]
    try:
        done = subprocess.run(
            args,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=PROBE_TIMEOUT_S,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError:
        return "falta yt-dlp"
    except subprocess.TimeoutExpired:
        return "sin respuesta al analizar el video"
    if done.returncode:
        lines = [ln.strip() for ln in done.stderr.splitlines() if ln.strip()]
        err = next(
            (ln for ln in reversed(lines) if "ERROR:" in ln), lines[-1] if lines else ""
        )
        clean = redact(err.split("ERROR:", 1)[-1].strip())[:100]
        return clean or "error al analizar el video"
    try:
        data = json.loads(done.stdout)
    except ValueError:
        return "respuesta no válida"
    if isinstance(data, dict) and (data.get("formats") or data.get("url")):
        return None
    return "sin formatos descargables"
