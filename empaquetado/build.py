"""Construye el instalable portátil (onedir) con ffmpeg, ffprobe y yt-dlp dentro.

    python empaquetado/build.py            # construye, prueba y comprime en dist/
    python empaquetado/build.py --sin-prueba

Para Windows se ejecuta en Windows (ver `.github/workflows/instalable.yml`):
PyInstaller no cruza de plataforma.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.updater import ytdlp  # noqa: E402
from empaquetado import icono, smoke  # noqa: E402

FFMPEG_BASE = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest"
FFMPEG_SERIES = "n8.1"  # rama estable fijada; no la de desarrollo
ARIA2_URL = (
    "https://github.com/aria2/aria2/releases/download/"
    "release-1.37.0/aria2-1.37.0-win-64bit-build1.zip"
)
ARIA2_SHA256 = "67d015301eef0b612191212d564c5bb0a14b5b9c4796b76454276a4d28d9b288"
WINDOWS = sys.platform == "win32"
SUFFIX = ".exe" if WINDOWS else ""


def ffmpeg_asset() -> str:
    if WINDOWS:
        return f"ffmpeg-{FFMPEG_SERIES}-latest-win64-gpl-{FFMPEG_SERIES[1:]}.zip"
    return f"ffmpeg-{FFMPEG_SERIES}-latest-linux64-gpl-{FFMPEG_SERIES[1:]}.tar.xz"


def fetch(url: str, target: Path) -> None:
    with urllib.request.urlopen(url, timeout=120) as reply, target.open("wb") as out:  # noqa: S310
        shutil.copyfileobj(reply, out)


def add_ffmpeg(bin_dir: Path, work: Path) -> None:
    """Baja el paquete de BtbN, comprueba su SHA-256 y deja ffmpeg y ffprobe."""
    asset = ffmpeg_asset()
    sums = work / "checksums.sha256"
    fetch(f"{FFMPEG_BASE}/checksums.sha256", sums)
    expected = ytdlp.parse_sums(sums.read_text()).get(asset)
    if not expected:
        raise SystemExit(f"checksums.sha256 no lista {asset}")
    archive = work / asset
    fetch(f"{FFMPEG_BASE}/{asset}", archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise SystemExit("el SHA-256 de ffmpeg no coincide")
    wanted = {f"ffmpeg{SUFFIX}", f"ffprobe{SUFFIX}"}
    bin_dir.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        with zipfile.ZipFile(archive) as bundle:
            for entry in bundle.namelist():
                if Path(entry).name in wanted and "/bin/" in entry:
                    (bin_dir / Path(entry).name).write_bytes(bundle.read(entry))
    else:
        with tarfile.open(archive) as bundle:
            for item in bundle.getmembers():
                if Path(item.name).name in wanted and "/bin/" in item.name:
                    source = bundle.extractfile(item)
                    assert source is not None
                    target = bin_dir / Path(item.name).name
                    target.write_bytes(source.read())
                    target.chmod(0o755)
    missing = [n for n in wanted if not (bin_dir / n).is_file()]
    if missing:
        raise SystemExit(f"faltan en el paquete de ffmpeg: {missing}")


def add_aria2c(bin_dir: Path, work: Path) -> None:
    """En Windows incluye aria2c.exe para acelerar descargas directas con yt-dlp."""
    if not WINDOWS:
        return
    archive = work / "aria2-win64.zip"
    fetch(ARIA2_URL, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ARIA2_SHA256:
        raise SystemExit("el SHA-256 de aria2c no coincide")
    bin_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        for entry in bundle.namelist():
            if Path(entry).name == "aria2c.exe":
                (bin_dir / "aria2c.exe").write_bytes(bundle.read(entry))
                return
    raise SystemExit("no se encontró aria2c.exe en el paquete de aria2")


def stamp_version(version: str | None) -> None:
    """La CI fija la versión (`AAAA.MM.DD.N`) en `core/buildinfo.py`."""
    if version:
        (ROOT / "core" / "buildinfo.py").write_text(
            f'"""Escrito por la CI al construir."""\n\nVERSION = "{version}"\n',
            encoding="utf-8",
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sin-prueba", action="store_true")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    options = parser.parse_args()
    dist, work = options.dist.resolve(), ROOT / "build"
    work.mkdir(exist_ok=True)
    stamp_version(os.environ.get("APP_VERSION"))
    if WINDOWS:  # el .exe y los accesos directos usan el icono neutro
        icono.make(
            ROOT / "assets" / "app-icon-neutral.svg", ROOT / "assets" / "app-icon.ico"
        )
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller",
            str(ROOT / "empaquetado" / "descargador.spec"), "--noconfirm",
            "--distpath", str(dist), "--workpath", str(work / "pyinstaller"),
        ],
        check=True,
    )  # fmt: skip
    app = dist / "descargador"
    add_ffmpeg(app / "bin", work)
    add_aria2c(app / "bin", work)
    ext_src = ROOT / "extension"
    if ext_src.is_dir():
        shutil.copytree(ext_src, app / "extension", dirs_exist_ok=True)
    print(ytdlp.update(app / "bin" / f"yt-dlp{SUFFIX}"))
    if not options.sin_prueba:
        problems = smoke.check(app)
        for problem in problems:
            print(f"FALLO {problem}", file=sys.stderr)
        if problems:
            return 1
    name = f"descargador-{'windows' if WINDOWS else 'linux'}"
    archive = shutil.make_archive(
        str(dist / name), "zip" if WINDOWS else "gztar", dist, "descargador"
    )
    print(f"listo: {archive}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
