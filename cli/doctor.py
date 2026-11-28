"""Diagnóstico del entorno (`comprobar`)."""

import shutil
import subprocess
from pathlib import Path

import typer

import strings
from cli import output, runtime
from core.engine.ytdlp import default_binary


def _version(path: str | None, flag: str) -> str | None:
    if not path:
        return None
    try:
        done = subprocess.run(
            [path, flag], capture_output=True, encoding="utf-8", timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = done.stdout.strip().splitlines()
    return lines[0][:80] if done.returncode == 0 and lines else None


def doctor() -> None:
    """Estado del entorno; sale con 1 si falta algo imprescindible."""
    binary = default_binary()
    ytdlp = _version(str(binary) if binary.is_file() else None, "--version")
    found = {name: _version(shutil.which(name), "-version") for name in
             ("ffmpeg", "ffprobe")}  # fmt: skip
    found["deno"] = _version(shutil.which("deno"), "--version")
    if ytdlp:
        typer.echo(strings.D_FOUND.format(name="yt-dlp", value=ytdlp))
    else:
        typer.echo(strings.D_EXPECTED.format(name="yt-dlp", path=binary))
    for name, version in found.items():
        template = strings.D_FOUND if version else strings.D_MISSING
        typer.echo(template.format(name=name, value=version))
    settings = runtime.load_settings()
    folder = Path(settings.download_dir)
    existing = next(p for p in (folder, *folder.parents) if p.exists())
    free = output.size(shutil.disk_usage(existing).free)
    typer.echo(strings.D_FREE.format(size=free, path=folder))
    typer.echo(strings.D_CONFIG.format(path=runtime.paths().settings))
    typer.echo(f"\n{strings.LEGAL}")
    if not (ytdlp and found["ffmpeg"] and found["ffprobe"]):
        raise typer.Exit(1)
