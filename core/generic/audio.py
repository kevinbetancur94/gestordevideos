"""Solo audio: del archivo bajado al formato pedido (m4a, mp3 u opus)."""

from pathlib import Path

from core.contracts import CancelToken, EngineError
from core.generic import assemble

CODECS = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    "opus": ["-c:a", "libopus", "-b:a", "128k"],
    "m4a": ["-c:a", "aac", "-b:a", "192k"],
}


def to_audio(source: Path, audio_format: str, cancel: CancelToken) -> Path:
    """`media.<formato>` junto al original; copia sin recodificar si ya es AAC/m4a."""
    target = source.with_name(f"media.{audio_format}")
    if source == target:
        return source
    base = ["-nostdin", "-v", "error", "-y", "-i", str(source.resolve()), "-vn"]
    out = str(target.resolve())
    if audio_format == "m4a":
        try:  # el audio de un mp4 suele ser AAC: se copia sin pérdida
            assemble.run_ffmpeg([*base, "-c:a", "copy", out], cancel)
            return target
        except EngineError:
            target.unlink(missing_ok=True)
    assemble.run_ffmpeg([*base, *CODECS[audio_format], out], cancel)
    return target
