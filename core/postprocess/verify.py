"""Verificación de integridad con ffprobe.

La cabecera de un archivo cortado puede seguir declarando la duración completa,
así que se mide hasta dónde llegan los paquetes reales de cada pista. Si el
sitio no da duración, esa cabecera sirve de referencia.
"""

import json
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

from core.contracts import EngineError, ErrorCode, Model
from core.tools import locate

TOLERANCE = 0.02
_FLOOR_S = 0.5  # en clips muy cortos el 2 % es menos que un par de fotogramas
# Los sitios redondean o anuncian otra duración; que sobre no indica daño, y en
# clips cortos 14,8 s frente a 14,0 s es normal. Solo se vigila por exceso grande.
_OVER = 0.10
_OVER_FLOOR_S = 3.0
_TRIM_SLACK_S = 10.0  # sin recodificar, el recorte se ajusta a fotogramas clave
# Solo en estos contenedores la duración va escrita; en otros ffprobe la estima.
_DECLARING = ("mp4", "matroska")


class ProbeResult(Model):
    """Lo que contiene realmente un archivo."""

    duration_s: float
    has_video: bool
    has_audio: bool
    height: int | None
    declared_s: float | None  # la de la cabecera, si el contenedor la escribe
    reach_s: float  # hasta dónde llegan los datos de cualquier pista


def find_tool(name: str) -> str:
    """Ruta de `ffmpeg` o `ffprobe`."""
    path = locate(name)
    if not path:
        raise EngineError(ErrorCode.FFMPEG_MISSING, name)
    return path


def _failed(reason: str) -> EngineError:
    return EngineError(ErrorCode.INTEGRITY_FAILED, reason)


def why_unreadable(path: Path, tail: str = "") -> str:
    """Motivo probable de que ffprobe no lea un archivo, para el registro."""
    try:
        size = path.stat().st_size
        with path.open("rb") as stream:
            start = stream.read(512)
    except OSError as error:
        return f"no se pudo abrir el archivo ({error.strerror or error})"
    if size == 0:
        return "el archivo está vacío"
    lowered = start.lstrip().lower()
    if lowered.startswith((b"<!doctype", b"<html", b"<?xml")) or b"<html" in lowered:
        return (
            "el sitio devolvió una página web y no el video "
            f"({size} bytes): puede pedir verificar la edad o iniciar sesión"
        )
    if lowered.startswith(b"#extm3u"):
        return (
            f"se guardó una lista de reproducción (.m3u8) y no el video ({size} bytes)"
        )
    last = next((x for x in reversed(tail.splitlines()) if x.strip()), "").strip()
    return f"ffprobe no pudo leer el archivo ({size} bytes): {last[:200]}".rstrip(": ")


def _lines(args: list[str], path: Path | None = None) -> Iterator[str]:
    """Salida línea a línea: un video largo tiene cientos de miles de paquetes."""
    with (
        tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errors,
        subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=errors,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process,
    ):
        assert process.stdout
        yield from process.stdout
        process.wait()
        if process.returncode:
            errors.seek(0)
            tail = errors.read()[-2000:]
            raise _failed(
                why_unreadable(path, tail)
                if path
                else "ffprobe no pudo leer el archivo"
            )


def probe(path: Path, ffprobe: str | None = None) -> ProbeResult:
    """Analiza pistas y duración real (la de la pista más corta)."""
    tool = ffprobe or find_tool("ffprobe")
    base = [tool, "-v", "error"]
    target = str(path.resolve())
    query = [*base, "-show_format", "-show_streams", "-of", "json", target]
    header = json.loads("".join(_lines(query, path)))
    container = header.get("format", {})
    declared = None
    if any(kind in container.get("format_name", "") for kind in _DECLARING):
        declared = float(container.get("duration", 0)) or None
    tracks: dict[int, str] = {}
    height = None
    for stream in header.get("streams", []):
        kind = stream.get("codec_type")
        cover = stream.get("disposition", {}).get("attached_pic")
        if kind in ("video", "audio") and not cover:
            tracks[stream["index"]] = kind
            if kind == "video":
                height = stream.get("height")
    if not tracks:
        raise _failed("el archivo no tiene video ni audio")

    spans: dict[int, tuple[float, float]] = {}
    packets = [
        *base,
        "-show_entries",
        "packet=stream_index,pts_time,duration_time",
        "-of",
        "compact=p=0",
        target,
    ]
    for line in _lines(packets, path):
        fields = dict(f.split("=", 1) for f in line.strip().split("|") if "=" in f)
        try:
            index, start = int(fields["stream_index"]), float(fields["pts_time"])
        except (KeyError, ValueError):
            continue
        try:
            end = start + float(fields.get("duration_time", 0))
        except ValueError:
            end = start
        first, last = spans.get(index, (start, end))
        spans[index] = (min(first, start), max(last, end))
    if any(index not in spans for index in tracks):
        raise _failed("hay una pista sin datos")
    return ProbeResult(
        duration_s=min(spans[i][1] - spans[i][0] for i in tracks),
        has_video="video" in tracks.values(),
        has_audio="audio" in tracks.values(),
        height=height,
        declared_s=declared,
        # Desde el origen: la cabecera incluye el retardo de las pistas.
        reach_s=max(last for _, last in spans.values())
        - min(0.0, *(first for first, _ in spans.values())),
    )


def verify(
    path: Path,
    expected_s: float | None = None,
    need_video: bool = False,
    need_audio: bool = False,
    trim: tuple[float | None, float | None] = (None, None),
    ffprobe: str | None = None,
) -> ProbeResult:
    """Lanza `EngineError(INTEGRITY_FAILED)` si el resultado está incompleto."""
    if not path.is_file() or path.stat().st_size == 0:
        raise _failed("archivo ausente o vacío")
    result = probe(path, ffprobe)
    if need_video and not result.has_video:
        raise _failed("falta la pista de video")
    if need_audio and not result.has_audio:
        raise _failed("falta la pista de audio")
    start, end = trim
    trimmed = start is not None or end is not None
    expected = expected_s
    if trimmed:
        stops = [x for x in (end, expected_s) if x is not None]
        expected = min(stops) - (start or 0) if stops else None
    if expected:
        margin = max(expected * TOLERANCE, _FLOOR_S)
        extra = _TRIM_SLACK_S if trimmed else 0
        over = max(expected * _OVER, _OVER_FLOOR_S)
        if not expected - margin <= result.duration_s <= expected + over + extra:
            raise _failed(
                f"duración {result.duration_s:.1f} s; se esperaban {expected:.1f} s"
            )
    elif not trimmed and result.declared_s:
        margin = max(result.declared_s * TOLERANCE, _FLOOR_S)
        if result.reach_s < result.declared_s - margin:
            raise _failed(
                f"los datos llegan a {result.reach_s:.1f} s; "
                f"la cabecera declara {result.declared_s:.1f} s"
            )
    return result
