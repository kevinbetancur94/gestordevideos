"""Une piezas descargadas en un archivo con ffmpeg, sin recodificar.

Las piezas se agrupan en tramos (un tramo cambia al cambiar la inicialización o
en una discontinuidad); cada tramo es un archivo continuo y los tramos se unen con
el demuxer `concat` y `-c copy`.
"""

import contextlib
import os
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from core.auth.redact import redact
from core.contracts import CancelToken, EngineError, ErrorCode
from core.engine.download import DownloadCanceled
from core.postprocess.verify import find_tool


def write_run(
    target: Path, init: Path | None, pieces: Sequence[Path], chunk: int = 1 << 20
) -> Path:
    """Inicialización (si hay) y piezas, una detrás de otra."""
    with target.open("wb") as out:
        for source in ([init] if init else []) + list(pieces):
            with source.open("rb") as handle:
                while block := handle.read(chunk):
                    out.write(block)
    return target


def concat_args(runs: Sequence[Path], list_file: Path, output: Path) -> list[str]:
    """Un solo tramo se abre directo; varios, por la lista del demuxer concat."""
    base = ["-nostdin", "-v", "error", "-y"]
    if len(runs) == 1:
        return [*base, "-i", str(runs[0].resolve()), *_out(output)]
    lines = [f"file '{r.resolve().as_posix()}'" for r in runs]
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    source = ["-f", "concat", "-safe", "0", "-i", str(list_file.resolve())]
    return [*base, *source, *_out(output)]


def _out(output: Path) -> list[str]:
    args = ["-c", "copy"]
    if output.suffix.lower() in (".mp4", ".m4a"):
        args += ["-movflags", "+faststart"]
    return [*args, str(output.resolve())]


def run_ffmpeg(args: list[str], cancel: CancelToken, ffmpeg: str | None = None) -> None:
    """Ejecuta ffmpeg con lista de argumentos y vigila la cancelación."""
    tool = ffmpeg or find_tool("ffmpeg")
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            [tool, *args],
            stdout=subprocess.DEVNULL,
            stderr=errors,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            while process.poll() is None:
                if cancel.is_set():
                    raise DownloadCanceled
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(timeout=0.2)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:
            errors.seek(0)
            text = errors.read().decode("utf-8", "replace")
            full = "No space left" in text
            code = ErrorCode.DISK_FULL if full else ErrorCode.INTEGRITY_FAILED
            raise EngineError(code, redact(text.strip()[-1000:]))


def join(runs: Sequence[Path], output: Path, cancel: CancelToken) -> Path:
    """Tramos → un archivo. Escribe en un temporal y renombra."""
    handle, name = tempfile.mkstemp(
        dir=output.parent, prefix=".tmp-", suffix=output.suffix
    )
    os.close(handle)
    temporary = Path(name)
    temporary.unlink()
    try:
        list_file = output.parent / f".{output.stem}.concat.txt"
        run_ffmpeg(concat_args(runs, list_file, temporary), cancel)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
        (output.parent / f".{output.stem}.concat.txt").unlink(missing_ok=True)
    return output
