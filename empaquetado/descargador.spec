# PyInstaller, modo onedir: `pyinstaller empaquetado/descargador.spec` desde la raíz.
# Windows y Linux comparten el spec; ffmpeg, ffprobe y yt-dlp se añaden después
# con `empaquetado/build.py` (carpeta `bin/` junto al ejecutable).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
windows = sys.platform == "win32"

hidden = (
    collect_submodules("uvicorn")  # los protocolos se importan por nombre
    + collect_submodules("websockets")
    + collect_submodules("api")
    + collect_submodules("core")
    + ["h11", "anyio._backends._asyncio"]
)

analysis = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "assets"), "assets")],
    hiddenimports=hidden,
    excludes=["tkinter", "pytest", "mypy", "ruff", "tests"],
)
archive = PYZ(analysis.pure)
launcher = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="descargador",
    console=False if windows else True,
    icon=str(ROOT / "assets" / "app-icon.ico") if windows and (ROOT / "assets" / "app-icon.ico").exists() else None,
)
COLLECT(launcher, analysis.binaries, analysis.datas, name="descargador")
