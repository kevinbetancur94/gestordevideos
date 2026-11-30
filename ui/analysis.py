"""Qué calidades ofrece un análisis y cómo se describen (anexo §9). Sin Qt."""

from dataclasses import dataclass
from enum import StrEnum

import strings
from core.contracts import MediaInfo, Preset, Variant
from ui import formatting

PRESETS = (Preset.BEST, Preset.P1080, Preset.P720, Preset.AUDIO, Preset.VIDEO)
PRESET_LABELS = {
    Preset.BEST: strings.UI_PRESET_BEST,
    Preset.P1080: strings.UI_PRESET_1080,
    Preset.P720: strings.UI_PRESET_720,
    Preset.AUDIO: strings.UI_PRESET_AUDIO,
    Preset.VIDEO: strings.UI_PRESET_VIDEO,
}
# Prefijo del identificador de códec (RFC 6381 y nombres de yt-dlp) y su nombre.
CODECS = (
    ("avc", "H.264"),
    ("h264", "H.264"),
    ("hev", "H.265"),
    ("hvc", "H.265"),
    ("h265", "H.265"),
    ("vp09", "VP9"),
    ("vp9", "VP9"),
    ("av01", "AV1"),
    ("av1", "AV1"),
    ("mp4a", "AAC"),
    ("aac", "AAC"),
    ("opus", "Opus"),
    ("vorbis", "Vorbis"),
    ("ac-3", "AC-3"),
    ("ec-3", "E-AC-3"),
    ("mp3", "MP3"),
    ("flac", "FLAC"),
)
HIGH_FPS = 30


class Block(StrEnum):
    """Por qué una variante no se puede elegir."""

    DRM = "drm"
    LOGIN = "login"


@dataclass(frozen=True)
class Choice:
    """Una variante lista para mostrarse como chip."""

    variant: Variant
    text: str  # «1080p · H.264»
    size: str  # «~120 MB», o vacío si no se conoce
    best: bool = False
    blocked: Block | None = None

    @property
    def selectable(self) -> bool:
        """Se puede elegir."""
        return self.blocked is None

    @property
    def label(self) -> str:
        """Texto completo, para el nombre accesible."""
        return strings.UI_SEP.join(part for part in (self.text, self.size) if part)


def codec_name(code: str | None) -> str:
    """Nombre legible de un códec; si no se conoce, la familia en mayúsculas."""
    if not code or code == "none":
        return ""
    lowered = code.lower()
    for prefix, name in CODECS:
        if lowered.startswith(prefix):
            return name
    return lowered.split(".")[0].upper()


def _text(variant: Variant) -> str:
    parts: list[str] = []
    if variant.has_video:
        if variant.height:
            parts.append(strings.UI_VARIANT_HEIGHT.format(height=variant.height))
        else:
            parts.append(strings.UI_VARIANT_VIDEO)
        parts.append(codec_name(variant.video_codec))
        if variant.fps and variant.fps > HIGH_FPS:
            parts.append(strings.UI_VARIANT_FPS.format(fps=round(variant.fps)))
    else:
        parts.append(variant.language or strings.UI_VARIANT_AUDIO)
        parts.append(codec_name(variant.audio_codec))
        if variant.bitrate_bps:
            kbps = round(variant.bitrate_bps / 1000)
            parts.append(strings.UI_VARIANT_KBPS.format(kbps=kbps))
    return strings.UI_SEP.join(part for part in parts if part)


def _blocked(info: MediaInfo, variant: Variant) -> Block | None:
    if info.drm or variant.drm:
        return Block.DRM
    return None if variant.accessible else Block.LOGIN


def _rank(variant: Variant) -> tuple[int, float, int]:
    return variant.height or 0, variant.fps or 0.0, variant.bitrate_bps or 0


def _choice(info: MediaInfo, variant: Variant) -> Choice:
    size = formatting.size(variant.size_bytes) if variant.size_bytes else ""
    return Choice(
        variant,
        _text(variant),
        strings.UI_VARIANT_SIZE.format(size=size) if size else "",
        blocked=_blocked(info, variant),
    )


def _mark_best(choices: list[Choice]) -> list[Choice]:
    open_ones = [c for c in choices if c.selectable]
    if not open_ones:
        return choices
    top = max(open_ones, key=lambda c: _rank(c.variant))
    return [Choice(c.variant, c.text, c.size, c is top, c.blocked) for c in choices]


def video_choices(info: MediaInfo) -> list[Choice]:
    """Variantes con video, de más a menos calidad, con la mejor marcada."""
    found = [v for v in info.variants if v.has_video]
    found.sort(key=_rank, reverse=True)
    return _mark_best([_choice(info, v) for v in found])


def audio_choices(info: MediaInfo) -> list[Choice]:
    """Variantes de solo audio. La mejor se marca solo si no hay video."""
    found = [v for v in info.variants if v.has_audio and not v.has_video]
    found.sort(key=lambda v: v.bitrate_bps or 0, reverse=True)
    choices = [_choice(info, v) for v in found]
    return choices if any(v.has_video for v in info.variants) else _mark_best(choices)


def preset_enabled(info: MediaInfo, preset: Preset) -> bool:
    """Los preajustes de solo audio o solo video exigen que exista esa pista."""
    if not info.variants:
        return True  # motor genérico: sin lista de variantes
    if preset is Preset.AUDIO:
        return any(v.has_audio for v in info.variants)
    if preset is Preset.VIDEO:
        return any(v.has_video for v in info.variants)
    return True
