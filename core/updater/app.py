"""Actualización de la propia aplicación (Windows).

La CI publica en una versión fija de GitHub («ultima») el instalador y un
`version.json` con la versión, el SHA-256 y el enlace. La app compara versiones,
baja el instalador a una carpeta temporal, comprueba el SHA-256 y lo ejecuta en
modo silencioso; el instalador cierra la app, copia los archivos y la reabre.
Los datos del usuario (descargas, ajustes, cookies) viven fuera de la carpeta de
instalación y no se tocan. Como en el actualizador de yt-dlp, el SHA-256 viene del
mismo origen: detecta descargas corruptas, no un origen comprometido.
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from core.buildinfo import VERSION
from core.updater.ytdlp import UpdateError

MANIFEST_URL = (
    "https://github.com/kevinbetancur94/gestordevideos/releases/download/"
    "ultima/version.json"
)
HOSTS = ("github.com", "objects.githubusercontent.com")
NETWORK_TIMEOUT_S = 30
DOWNLOAD_TIMEOUT_S = 600
SILENT = [
    "/SILENT",
    "/SUPPRESSMSGBOXES",
    "/NORESTART",
    "/CLOSEAPPLICATIONS",
    "/RELAUNCH=1",  # el instalador vuelve a abrir la app al terminar
]


@dataclass(frozen=True)
class Manifest:
    version: str
    url: str
    sha256: str
    notes: str = ""


def parse_version(text: str) -> tuple[int, ...] | None:
    """`2026.12.05.7` → (2026, 12, 5, 7); «dev» o cualquier otra cosa → `None`."""
    try:
        return tuple(int(part) for part in text.split("."))
    except ValueError:
        return None


def is_newer(latest: str, current: str = VERSION) -> bool:
    """Una compilación «dev» nunca se actualiza sola."""
    have, want = parse_version(current), parse_version(latest)
    return have is not None and want is not None and want > have


def _https_host_ok(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "") in HOSTS


def read_manifest(
    url: str = MANIFEST_URL,
    client: httpx.Client | None = None,
    allow_http: bool = False,
) -> Manifest:
    """Descarga y valida `version.json`; `UpdateError` si no se puede."""
    own = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=NETWORK_TIMEOUT_S)
    try:
        reply = http.get(url)
        reply.raise_for_status()
        data = json.loads(reply.text)
        manifest = Manifest(
            version=str(data["version"]),
            url=str(data["url"]),
            sha256=str(data["sha256"]).lower(),
            notes=str(data.get("notes", ""))[:500],
        )
    except httpx.HTTPError as error:
        raise UpdateError(f"no se pudo consultar las versiones: {error}") from None
    except (ValueError, KeyError, TypeError):
        raise UpdateError("la información de versión no es válida") from None
    finally:
        if own:
            http.close()
    if parse_version(manifest.version) is None or len(manifest.sha256) != 64:
        raise UpdateError("la información de versión no es válida")
    if not allow_http and not _https_host_ok(manifest.url):
        raise UpdateError("el instalador no viene de un origen permitido")
    return manifest


def download(
    manifest: Manifest, folder: Path | None = None, client: httpx.Client | None = None
) -> Path:
    """Baja el instalador y comprueba su SHA-256; borra el archivo si no coincide."""
    target_dir = folder or Path(tempfile.mkdtemp(prefix="descargador-update-"))
    target = target_dir / "Descargador-Setup.exe"
    own = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=DOWNLOAD_TIMEOUT_S)
    digest = hashlib.sha256()
    try:
        with http.stream("GET", manifest.url) as reply, target.open("wb") as out:
            reply.raise_for_status()
            for chunk in reply.iter_bytes(1 << 20):
                digest.update(chunk)
                out.write(chunk)
    except httpx.HTTPError as error:
        target.unlink(missing_ok=True)
        raise UpdateError(f"no se pudo descargar la actualización: {error}") from None
    finally:
        if own:
            http.close()
    if digest.hexdigest() != manifest.sha256:
        target.unlink(missing_ok=True)
        raise UpdateError("el SHA-256 de la actualización no coincide; se descartó")
    return target


def install_args(installer: Path, pids: tuple[int, ...]) -> list[str]:
    """Argumentos del instalador: silencioso, esperando a que la app termine del todo.

    Se espera a este proceso (la API) y a su padre (la ventana): el instalable tiene
    los dos, y la API puede tardar en apagarse guardando parciales. Si el instalador
    copiara archivos antes, algunos seguirían en uso y la instalación quedaría a medias.
    El registro queda junto al instalador, por si hay que ver qué pasó.
    """
    log = installer.parent / "instalacion.log"
    waits = ",".join(str(pid) for pid in pids if pid > 0)
    return [str(installer), *SILENT, f"/WAITPID={waits}", f"/LOG={log}"]


def launch(installer: Path, platform: str = sys.platform) -> None:
    """Ejecuta el instalador en silencio, separado de este proceso."""
    if platform != "win32":
        raise UpdateError("la actualización automática solo existe en Windows")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    subprocess.Popen(  # noqa: S603
        install_args(installer, (os.getpid(), os.getppid())),
        creationflags=flags,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
