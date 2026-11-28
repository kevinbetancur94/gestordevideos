"""Remux con ffmpeg, sin recodificar: une pistas y añade metadatos y carátula."""

import contextlib
import os
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from core.auth.redact import redact
from core.contracts import CancelToken, EngineError, ErrorCode
from core.postprocess.verify import find_tool

_COVERS = (".jpg", ".jpeg", ".png")


class RemuxCanceled(Exception):
    """Se pidió parar durante el post-proceso."""


def build_args(
    inputs: Sequence[Path],
    output: Path,
    metadata: dict[str, str] | None = None,
    cover: Path | None = None,
) -> list[str]:
    """Argumentos sin el ejecutable. La carátula solo va en mp4, m4a y mkv."""
    kind = output.suffix.lower()
    if cover and cover.suffix.lower() not in _COVERS:
        cover = None
    args = ["-nostdin", "-v", "error", "-y"]
    for source in inputs:
        args += ["-i", str(source.resolve())]
    attach_as_stream = cover is not None and kind in (".mp4", ".m4a")
    if attach_as_stream and cover:
        args += ["-i", str(cover.resolve())]
    for index in range(len(inputs)):
        args += ["-map", str(index)]
    args += ["-c", "copy"]
    if attach_as_stream:
        videos = 0 if kind == ".m4a" else 1
        args += ["-map", str(len(inputs)), f"-disposition:v:{videos}", "attached_pic"]
    elif cover and kind == ".mkv":
        mime = "image/png" if cover.suffix.lower() == ".png" else "image/jpeg"
        args += ["-attach", str(cover.resolve()), "-metadata:s:t", f"mimetype={mime}"]
    for key, value in (metadata or {}).items():
        args += ["-metadata", f"{key}={value}"]
    if kind in (".mp4", ".m4a", ".mov"):
        args += ["-movflags", "+faststart"]
    return [*args, str(output.resolve())]


def remux(
    inputs: Sequence[Path],
    output: Path,
    metadata: dict[str, str] | None = None,
    cover: Path | None = None,
    cancel: CancelToken | None = None,
    ffmpeg: str | None = None,
) -> Path:
    """Escribe en un temporal y renombra; las entradas nunca se modifican."""
    tool = ffmpeg or find_tool("ffmpeg")
    output.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(
        dir=output.parent, prefix=".tmp-", suffix=output.suffix
    )
    os.close(handle)
    temporary = Path(name)
    temporary.unlink()  # que ffmpeg lo cree con los permisos normales
    try:
        args = [tool, *build_args(inputs, temporary, metadata, cover)]
        with tempfile.TemporaryFile() as errors:
            process = subprocess.Popen(
                args,
                stdout=subprocess.DEVNULL,
                stderr=errors,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                while process.poll() is None:
                    if cancel and cancel.is_set():
                        raise RemuxCanceled
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        process.wait(timeout=0.2)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
            if process.returncode:
                errors.seek(0)
                text = errors.read().decode("utf-8", "replace")
                code = (
                    ErrorCode.DISK_FULL
                    if "No space left" in text
                    else ErrorCode.UNKNOWN
                )
                raise EngineError(code, redact(text.strip()[-1000:]))
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return output
