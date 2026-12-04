"""Actualizador de yt-dlp: descarga el binario oficial, lo comprueba y lo cambia.

Orden: bajar `SHA2-256SUMS` → bajar el binario a un archivo `.new` → comparar el
SHA-256 → ejecutar `--version` y una extracción de prueba sobre un archivo local →
solo entonces reemplazar el actual, que queda como `.bak`. Si algo falla, el
binario anterior sigue intacto. `restore` vuelve al `.bak`.
El checksum viene del mismo origen que el binario: detecta descargas corruptas,
no a un origen comprometido.
"""

import hashlib
import os
import platform
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

RELEASE_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download"
SUMS_NAME = "SHA2-256SUMS"
RUN_TIMEOUT_S = 90
NETWORK_TIMEOUT_S = 60


class UpdateError(Exception):
    """Mensaje en español, listo para mostrar; el binario anterior no se tocó."""


@dataclass(frozen=True)
class UpdateResult:
    before: str | None
    after: str
    changed: bool


def asset_name(system: str = sys.platform, machine: str | None = None) -> str:
    """Nombre del binario oficial para esta plataforma."""
    machine = (machine or platform.machine()).lower()
    if system == "win32":
        return "yt-dlp.exe"
    if system == "darwin":
        return "yt-dlp_macos"
    if machine in ("aarch64", "arm64"):
        return "yt-dlp_linux_aarch64"
    return "yt-dlp_linux"


def parse_sums(text: str) -> dict[str, str]:
    """`<sha256>  <nombre>` por línea."""
    found: dict[str, str] = {}
    for line in text.splitlines():
        digest, _, name = line.strip().partition(" ")
        name = name.strip().lstrip("*")
        if len(digest) == 64 and name:
            found[name] = digest.lower()
    return found


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_version(binary: Path) -> str | None:
    """Primera línea de `--version`, o `None` si no responde."""
    try:
        done = subprocess.run(
            [str(binary), "--version"],
            capture_output=True,
            encoding="utf-8",
            timeout=RUN_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = done.stdout.strip().splitlines()
    return lines[0].strip() if done.returncode == 0 and lines else None


def probe_extraction(binary: Path) -> bool:
    """Extrae los datos de un archivo local: prueba el binario sin red."""
    with tempfile.TemporaryDirectory(prefix="ytdlp-prueba-") as folder:
        sample = Path(folder) / "prueba.mp4"
        sample.write_bytes(b"\x00" * 64)
        try:
            done = subprocess.run(
                [str(binary), "--ignore-config", "--enable-file-urls", "--simulate",
                 "--quiet", "--dump-json", sample.as_uri()],
                capture_output=True,
                encoding="utf-8",
                timeout=RUN_TIMEOUT_S,
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            return False
        return done.returncode == 0 and '"id"' in done.stdout


def _check_url(url: str, allow_http: bool) -> None:
    scheme = urlsplit(url).scheme
    if scheme != "https" and not (allow_http and scheme == "http"):
        raise UpdateError("el origen de la actualización debe ser https")


def _download(url: str, target: Path, client: httpx.Client) -> str:
    """Baja a `target` y devuelve su SHA-256."""
    digest = hashlib.sha256()
    try:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            with target.open("wb") as handle:
                for chunk in response.iter_bytes(1 << 20):
                    digest.update(chunk)
                    handle.write(chunk)
    except httpx.HTTPError as error:
        raise UpdateError(f"no se pudo descargar: {error}") from None
    return digest.hexdigest()


def backup_of(binary: Path) -> Path:
    return binary.with_name(binary.name + ".bak")


def update(
    binary: Path,
    base_url: str = RELEASE_URL,
    name: str | None = None,
    allow_http: bool = False,
    client: httpx.Client | None = None,
    verify: Callable[[Path], str | None] | None = None,
) -> UpdateResult:
    """Deja en `binary` la última versión verificada. Sin cambios si ya la tiene."""
    asset = name or asset_name()
    base = base_url.rstrip("/")
    _check_url(base, allow_http)
    binary.parent.mkdir(parents=True, exist_ok=True)
    before = run_version(binary) if binary.is_file() else None
    own = client or httpx.Client(
        follow_redirects=True, timeout=NETWORK_TIMEOUT_S, trust_env=True
    )
    candidate = binary.with_name(binary.name + ".new")
    try:
        try:
            sums = own.get(f"{base}/{SUMS_NAME}")
            sums.raise_for_status()
        except httpx.HTTPError as error:
            raise UpdateError(f"no se pudo leer {SUMS_NAME}: {error}") from None
        expected = parse_sums(sums.text).get(asset)
        if not expected:
            raise UpdateError(f"{SUMS_NAME} no lista {asset}")
        if before and binary.is_file() and sha256_of(binary) == expected:
            return UpdateResult(before, before, False)
        digest = _download(f"{base}/{asset}", candidate, own)
        if digest != expected:
            raise UpdateError("el checksum del binario descargado no coincide")
        candidate.chmod(0o755)
        after = (verify or _verify)(candidate)
        if not after:
            raise UpdateError(
                "el binario nuevo no pasó la prueba; se conserva el anterior"
            )
        _swap(binary, candidate)
        return UpdateResult(before, after, True)
    finally:
        candidate.unlink(missing_ok=True)
        if client is None:
            own.close()


def _verify(candidate: Path) -> str | None:
    version = run_version(candidate)
    return version if version and probe_extraction(candidate) else None


def _swap(binary: Path, candidate: Path) -> None:
    backup = backup_of(binary)
    had = binary.is_file()
    try:
        if had:
            os.replace(binary, backup)
        os.replace(candidate, binary)
    except OSError as error:
        if had and backup.is_file() and not binary.is_file():
            os.replace(backup, binary)  # deja todo como estaba
        raise UpdateError(
            f"no se pudo reemplazar el binario (¿hay una descarga en curso?): {error}"
        ) from None


def restore(binary: Path) -> str:
    """Vuelve a la versión anterior (`.bak`); devuelve su versión."""
    backup = backup_of(binary)
    if not backup.is_file():
        raise UpdateError("no hay una versión anterior guardada")
    version = run_version(backup)
    if not version:
        raise UpdateError("la versión anterior guardada no responde")
    broken = binary.with_name(binary.name + ".roto")
    try:
        if binary.is_file():
            os.replace(binary, broken)
        os.replace(backup, binary)
    except OSError as error:
        raise UpdateError(f"no se pudo restaurar: {error}") from None
    broken.unlink(missing_ok=True)
    return version
