"""Diagnóstico del entorno (`comprobar`)."""

import shutil
from pathlib import Path

import typer

import strings
from cli import output, runtime
from core.engine.ytdlp import default_binary
from core.tools import locate
from core.versions import tool_version


def doctor() -> None:
    """Estado del entorno; sale con 1 si falta algo imprescindible."""
    binary = default_binary()
    ytdlp = tool_version(str(binary) if binary.is_file() else None, "--version")
    found = {name: tool_version(locate(name), "-version") for name in
             ("ffmpeg", "ffprobe")}  # fmt: skip
    found["deno"] = tool_version(locate("deno"), "--version")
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
