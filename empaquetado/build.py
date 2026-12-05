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
