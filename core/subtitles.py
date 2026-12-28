"""Subtitulado local bajo demanda: Whisper (GPU NVIDIA o CPU) + traducción a español."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.tools import locate

ProgressCallback = Callable[[int, str], None]  # percent (-1 = indeterminado), texto

WHISPER_CUDA_URL = (
    "https://github.com/ggml-org/whisper.cpp/releases/download/"
    "b5130/whisper-cublas-11.8.0-bin-x64.zip"
)
WHISPER_CPU_URL = (
    "https://github.com/ggml-org/whisper.cpp/releases/download/"
    "b5907/whisper-bin-x64.zip"
)
WHISPER_MODEL_URL = (
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin"
)
WHISPER_MODEL_NAME = "ggml-small.bin"

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LANG_RE = re.compile(r"auto-detected language:\s*([a-z]{2})", re.IGNORECASE)
_PROG_RE = re.compile(r"progress\s*=\s*(\d+)\s*%", re.IGNORECASE)
_MARKER = " ||| "
_BATCH_CHARS = 1400


@dataclass(frozen=True)
class Cue:
    """Un bloque de subtítulo SRT."""

    index: int
    timing: str
    text: str


class SubtitleError(RuntimeError):
    """Error legible para mostrar a la persona."""


def has_nvidia_gpu() -> bool:
    """True si hay una GPU NVIDIA disponible (p. ej. GTX 1650)."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=_CREATE_NO_WINDOW,
        )
        return proc.returncode == 0 and bool(proc.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


class SubtitleCanceled(SubtitleError):
    """La persona canceló la generación de subtítulos."""


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise SubtitleCanceled("Generación de subtítulos cancelada.")


def _download_file(
    url: str,
    dest: Path,
    on_progress: ProgressCallback | None = None,
    label: str = "",
    cancel: threading.Event | None = None,
) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(
        url, headers={"User-Agent": "gestordevideos/subtitles"}
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp, part.open("wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            last_pct = -1
            while True:
                _check_cancel(cancel)
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if total > 0 and on_progress is not None and label:
                    pct = int(done * 100 / total)
                    if pct != last_pct:
                        last_pct = pct
                        mb_done = done / 1_048_576
                        mb_total = total / 1_048_576
                        on_progress(
                            pct,
                            f"{label}: {pct}% ({mb_done:.0f}/{mb_total:.0f} MB)",
                        )
        part.replace(dest)
    except SubtitleCanceled:
        part.unlink(missing_ok=True)
        raise
    except Exception as exc:
        part.unlink(missing_ok=True)
        raise SubtitleError(
            f"No se pudo descargar {label or dest.name}: {exc}"
        ) from exc


def _find_whisper_exe(bin_dir: Path) -> Path | None:
    for name in ("whisper-cli.exe", "main.exe", "whisper-cli", "main"):
        found = next(bin_dir.rglob(name), None)
        if found is not None and found.is_file():
            return found
    return None


def ensure_whisper(
    base_dir: Path,
    on_progress: ProgressCallback | None = None,
    cancel: threading.Event | None = None,
) -> tuple[Path, Path, bool]:
    """Asegura whisper.cpp y el modelo `small`; devuelve (exe, model, gpu)."""
    whisper_dir = base_dir / "whisper"
    gpu = has_nvidia_gpu()
    bin_dir = whisper_dir / ("bin-cuda" if gpu else "bin-cpu")
    exe = _find_whisper_exe(bin_dir) if bin_dir.is_dir() else None
    if exe is None:
        url = WHISPER_CUDA_URL if gpu else WHISPER_CPU_URL
        label = (
            "Descargando motor de voz (GPU NVIDIA)"
            if gpu
            else "Descargando motor de voz (CPU)"
        )
        if on_progress:
            on_progress(0, f"{label}…")
        zip_path = whisper_dir / ("whisper-cuda.zip" if gpu else "whisper-cpu.zip")
        _download_file(url, zip_path, on_progress, label, cancel)
        if on_progress:
            on_progress(-1, "Descomprimiendo motor de voz…")
        bin_dir.mkdir(parents=True, exist_ok=True)
        try:
            with zipfile.ZipFile(zip_path) as archive:
                archive.extractall(bin_dir)
        finally:
            zip_path.unlink(missing_ok=True)
        exe = _find_whisper_exe(bin_dir)
        if exe is None:
            raise SubtitleError(
                "No se encontró el ejecutable de Whisper en el paquete."
            )

    model = whisper_dir / WHISPER_MODEL_NAME
    if not model.is_file() or model.stat().st_size < 10_000_000:
        if on_progress:
            on_progress(0, "Descargando modelo de voz (solo la primera vez)…")
        _download_file(
            WHISPER_MODEL_URL,
            model,
            on_progress,
            "Descargando modelo de voz",
            cancel,
        )
    return exe, model, gpu


def parse_srt(raw: str) -> list[Cue]:
    """Lee un texto SRT estándar y devuelve sus bloques."""
    blocks = re.split(r"\r?\n\r?\n+", raw.strip())
    cues: list[Cue] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        try:
            idx = int(lines[0].lstrip("\ufeff"))
        except ValueError:
            idx = len(cues) + 1
        cues.append(Cue(index=idx, timing=lines[1], text="\n".join(lines[2:])))
    return cues


def format_srt(cues: list[Cue]) -> str:
    """Formatea bloques SRT listos para guardar en archivo."""
    out = [f"{i}\n{cue.timing}\n{cue.text}" for i, cue in enumerate(cues, start=1)]
    return "\n\n".join(out) + ("\n" if out else "")


def _translate_request(text: str, target: str = "es") -> str:
    params = urllib.parse.urlencode(
        {"client": "gtx", "sl": "auto", "tl": target, "dt": "t", "q": text}
    )
    url = f"https://translate.googleapis.com/translate_a/single?{params}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            )
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        return text
    return "".join(
        part[0] for part in data[0] if isinstance(part, list) and part and part[0]
    )


def translate_lines(
    lines: list[str],
    target: str = "es",
    on_progress: ProgressCallback | None = None,
    cancel: threading.Event | None = None,
) -> list[str]:
    """Traduce una lista de frases preservando exactamente el número de elementos."""
    if not lines:
        return []
    total = len(lines)
    result: list[str] = []
    batch: list[str] = []
    size = 0

    def flush(chunk: list[str]) -> list[str]:
        _check_cancel(cancel)
        if not chunk:
            return []
        joined = _MARKER.join(item.replace("\n", " ").strip() for item in chunk)
        try:
            translated = _translate_request(joined, target)
            parts = [p.strip() for p in translated.split("|||")]
            if len(parts) == len(chunk):
                return parts
        except Exception:
            pass
        # Respaldo línea por línea si el lote se desalineó
        out: list[str] = []
        for item in chunk:
            _check_cancel(cancel)
            try:
                out.append(_translate_request(item, target).strip() or item)
            except Exception:
                out.append(item)
        return out

    for line in lines:
        clean = line.replace("\n", " ").strip()
        if batch and size + len(clean) + len(_MARKER) > _BATCH_CHARS:
            result.extend(flush(batch))
            if on_progress:
                pct = int(len(result) * 100 / total)
                on_progress(
                    pct,
                    f"Traduciendo al español: {len(result)}/{total} líneas ({pct}%)",
                )
            batch, size = [], 0
        batch.append(clean)
        size += len(clean) + len(_MARKER)
    if batch:
        result.extend(flush(batch))
        if on_progress:
            on_progress(100, f"Traduciendo al español: {len(result)}/{total} líneas")
    return result


def detect_language(whisper_stderr: str) -> str:
    """Extrae el código de idioma detectado por whisper.cpp (p. ej. 'en', 'es')."""
    match = _LANG_RE.search(whisper_stderr or "")
    return match.group(1).lower() if match else ""


def _extract_wav(video_path: Path, wav_path: Path) -> None:
    ffmpeg = locate("ffmpeg")
    if not ffmpeg:
        raise SubtitleError("No se encontró ffmpeg para extraer el audio.")
    proc = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ],
        capture_output=True,
        text=True,
        creationflags=_CREATE_NO_WINDOW,
    )
    if proc.returncode != 0 or not wav_path.is_file():
        raise SubtitleError("No se pudo extraer el audio del video.")


def _run_whisper(
    exe: Path,
    model: Path,
    wav_path: Path,
    out_base: Path,
    *,
    no_gpu: bool = False,
    on_progress: ProgressCallback | None = None,
    label: str = "Transcribiendo audio",
    cancel: threading.Event | None = None,
) -> tuple[int, str]:
    cmd = [
        str(exe),
        "-m",
        str(model),
        "-f",
        str(wav_path),
        "-l",
        "auto",
        "-pp",
        "-osrt",
        "-of",
        str(out_base),
        "-t",
        str(max(2, min(8, os.cpu_count() or 4))),
    ]
    if no_gpu:
        cmd.append("-ng")
    proc = subprocess.Popen(
        cmd,
        cwd=str(exe.parent),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_CREATE_NO_WINDOW,
    )
    lines: list[str] = []
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            if cancel is not None and cancel.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise SubtitleCanceled("Generación de subtítulos cancelada.")
            lines.append(line)
            match = _PROG_RE.search(line)
            if match and on_progress is not None:
                pct = max(0, min(100, int(match.group(1))))
                on_progress(pct, f"{label}: {pct}%")
    finally:
        proc.stdout.close()
    code = proc.wait()
    return code, "".join(lines)


def generate_spanish_srt(
    video_path: Path,
    data_dir: Path,
    on_progress: ProgressCallback | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    """Genera `<video>.es.srt` junto al video usando Whisper local y traducción."""
    if not video_path.is_file():
        raise SubtitleError("El archivo de video ya no existe en disco.")

    exe, model, gpu = ensure_whisper(data_dir, on_progress, cancel)

    with tempfile.TemporaryDirectory(prefix="descargador-sub-") as tmp:
        tmp_dir = Path(tmp)
        wav = tmp_dir / "audio.wav"
        out_base = tmp_dir / "subs"
        _check_cancel(cancel)
        if on_progress:
            on_progress(-1, "Extrayendo audio del video…")
        _extract_wav(video_path, wav)
        _check_cancel(cancel)

        label = "Transcribiendo con GPU NVIDIA" if gpu else "Transcribiendo audio (CPU)"
        if on_progress:
            on_progress(0, f"{label}…")
        code, output = _run_whisper(
            exe,
            model,
            wav,
            out_base,
            no_gpu=False,
            on_progress=on_progress,
            label=label,
            cancel=cancel,
        )
        srt_tmp = out_base.with_suffix(".srt")
        if (code != 0 or not srt_tmp.is_file()) and gpu:
            if on_progress:
                on_progress(0, "Reintentando transcripción en CPU…")
            code, output = _run_whisper(
                exe,
                model,
                wav,
                out_base,
                no_gpu=True,
                on_progress=on_progress,
                label="Transcribiendo audio (CPU)",
                cancel=cancel,
            )

        if code != 0 or not srt_tmp.is_file():
            detail = output.strip().splitlines()
            reason = detail[-1][:140] if detail else "error de Whisper"
            raise SubtitleError(f"No se pudo transcribir el audio: {reason}")

        raw_srt = srt_tmp.read_text(encoding="utf-8", errors="replace")
        cues = parse_srt(raw_srt)
        if not cues:
            raise SubtitleError("No se detectó voz suficiente para generar subtítulos.")

        lang = detect_language(output)
        if lang != "es":
            if on_progress:
                on_progress(0, f"Traduciendo {len(cues)} líneas al español…")
            translated = translate_lines(
                [c.text for c in cues],
                target="es",
                on_progress=on_progress,
                cancel=cancel,
            )
            cues = [
                Cue(index=c.index, timing=c.timing, text=t)
                for c, t in zip(cues, translated, strict=True)
            ]

    dest = video_path.with_suffix(".es.srt")
    dest.write_text(format_srt(cues), encoding="utf-8")
    return dest
