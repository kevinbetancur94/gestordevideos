"""Prueba un banco de URLs y resume qué funciona y qué no.

Formato: `URL | categoría | extractor esperado | notas`.

    python tools/probar_banco.py docs/banco-a.txt --descargar CARPETA
    python tools/probar_banco.py docs/banco-urls.txt

Sin `--descargar` solo simula con yt-dlp (`--simulate --skip-download`). Las
filas `sniffer` no se visitan: solo se anota si yt-dlp tiene extractor. El
resumen no incluye títulos ni rutas de las URLs, solo el dominio.

Opciones de yt-dlp en `docs/yt-dlp-help.txt`: líneas 25, 44, 64, 98, 471, 481
y 547.
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.auth.cookies import CookieJar  # noqa: E402
from core.auth.secrets import SecretStore  # noqa: E402
from core.contracts import DownloadSpec, JobState  # noqa: E402
from core.engine.download import YtDlpEngine  # noqa: E402
from core.engine.parse import classify_error  # noqa: E402
from core.engine.ytdlp import default_binary  # noqa: E402
from core.queue.manager import QueueManager  # noqa: E402
from core.queue.urls import domain_of  # noqa: E402
from core.queue.worker import Worker  # noqa: E402
from core.storage import config  # noqa: E402
from core.storage.database import Database  # noqa: E402
from core.storage.joblog import JobLog  # noqa: E402

TIMEOUT_S = 300


@dataclass(frozen=True)
class Entry:
    """Una línea del banco."""

    number: int
    url: str
    category: str
    expected: str


@dataclass(frozen=True)
class Outcome:
    """Resultado de una línea; `ok` es `None` si no se comprobó aquí."""

    ok: bool | None
    detail: str


def parse_bank(text: str) -> list[Entry]:
    """Ignora líneas vacías y comentarios; rechaza las mal formadas."""
    entries = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [part.strip() for part in line.split(" | ")]
        if len(parts) < 3 or urlsplit(parts[0]).scheme not in ("http", "https"):
            raise ValueError(f"línea {number}: formato no válido")
        entries.append(Entry(number, parts[0], parts[1], parts[2]))
    return entries


def run(command: list[str]) -> tuple[int, str, str]:
    """Ejecuta sin shell; un tiempo agotado cuenta como fallo."""
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return 1, "", "ERROR: timed out"
    return done.returncode, done.stdout, done.stderr


def extractors_for(url: str, names: list[str]) -> list[str]:
    """Extractores cuyo nombre empieza por el del dominio."""
    label = domain_of(url).split(".")[0].lower()
    return [n for n in names if n.split(":")[0].split(" ")[0].lower() == label]


def simulate(command: list[str], entry: Entry, jar: CookieJar) -> Outcome:
    """Comprueba el extractor sin descargar nada."""
    args = [*command, "--ignore-config", "--no-plugin-dirs", "--simulate"]
    args += ["--skip-download", "--sleep-requests", "1"]
    if entry.category in ("perfil", "playlist"):
        args.append("--flat-playlist")  # sin resolver cada video de la lista
    with jar.temporary_copy() as cookies:
        code, _, errors = run([*args, "--cookies", str(cookies), entry.url])
    if code == 0:
        return Outcome(True, "simulación correcta")
    return Outcome(False, classify_error(errors).value)


def download(command: list[str], entry: Entry, jar: CookieJar, out: Path) -> Outcome:
    """Pasa la URL por la cola completa, con una base de datos desechable."""
    with tempfile.TemporaryDirectory(prefix="banco-") as folder:
        state = Path(folder)
        settings = config.default_settings()
        settings.download_dir = str(out)
        db = Database(state / "banco.db")
        engine = YtDlpEngine(command, jar=jar)
        worker = Worker(
            db,
            engine,
            settings,
            SecretStore(state / "secretos"),
            jar=jar,
            log=JobLog(out / "registros"),
        )
        queue = QueueManager(worker)
        try:
            job_id = queue.add(DownloadSpec(url=entry.url))
            assert job_id
            queue.run_until_idle()
            items, _ = db.search(limit=-1)
        finally:
            queue.shutdown()
            db.close()
    done = [job for job in items if job.state is JobState.COMPLETED]
    if items and len(done) == len(items):
        size = sum(job.size_bytes or 0 for job in done) / 1_000_000
        quality = done[0].quality or "?"
        return Outcome(True, f"completada, {quality}, {size:.1f} MB")
    failed = next((j for j in items if j.error_code), None)
    return Outcome(False, str(failed.error_code) if failed else "no completada")


def check(
    entry: Entry,
    command: list[str],
    names: list[str],
    jar: CookieJar,
    out: Path | None,
) -> Outcome:
    """Decide qué prueba corresponde a la línea."""
    if entry.expected == "sniffer":
        found = ", ".join(extractors_for(entry.url, names)) or "ninguno"
        return Outcome(None, f"pendiente del sniffer; extractores: {found}")
    if out:
        return download(command, entry, jar, out)
    return simulate(command, entry, jar)


def main(argv: list[str] | None = None, command: list[str] | None = None) -> int:
    """Devuelve 1 si alguna fila comprobada falla y 2 si no se pudo empezar."""
    parser = argparse.ArgumentParser(description="Prueba un banco de URLs.")
    parser.add_argument("bank", type=Path)
    parser.add_argument("--descargar", type=Path, metavar="CARPETA")
    parser.add_argument("--solo", type=int, action="append", metavar="LINEA")
    options = parser.parse_args(argv)
    command = command or [str(default_binary())]
    if not shutil.which(command[0]):
        print(f"No se encontró yt-dlp en {command[0]}", file=sys.stderr)
        return 2
    try:
        entries = parse_bank(options.bank.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        print(f"No se pudo leer el banco: {error}", file=sys.stderr)
        return 2
    version = run([*command, "--version"])[1].strip()
    names = run([*command, "--ignore-config", "--list-extractors"])[1].splitlines()
    jar = CookieJar(config.config_dir() / "cookies.txt")
    out = options.descargar.resolve() if options.descargar else None
    print(f"yt-dlp {version} · {'descarga' if out else 'simulación'}")
    failures = 0
    for entry in entries:
        if options.solo and entry.number not in options.solo:
            continue
        outcome = check(entry, command, names, jar, out)
        failures += outcome.ok is False
        mark = {True: "OK", False: "FALLA", None: "PEND."}[outcome.ok]
        host = urlsplit(entry.url).hostname
        row = f"{entry.number:>3}  {mark:<5}  {entry.category:<10} {host}"
        print(f"{row}  {outcome.detail}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
