"""Guiones de la API falsa: cómo avanza cada descarga simulada."""

from dataclasses import dataclass

from core.contracts import ErrorCode, MediaInfo, PlaylistEntry, Variant


@dataclass(frozen=True)
class Script:
    """Duración de la descarga y, si falla, en qué punto."""

    title: str
    seconds: float = 8.0
    fail: ErrorCode | None = None
    fail_at: float = 0.0
    pause_at: float | None = None
    live: bool = False
    direct: bool = False


SCRIPTS: dict[str, Script] = {
    "normal": Script("Paseo por la montaña"),
    "lenta": Script("Documental larguísimo", seconds=90),
    "pausa": Script("Concierto en dos partes", seconds=20, pause_at=0.4),
    "referer": Script("Clip con Referer", fail=ErrorCode.FORBIDDEN_REFERER),
    "login": Script("Contenido para miembros", fail=ErrorCode.LOGIN_REQUIRED),
    "token": Script("Enlace que caduca", fail=ErrorCode.TOKEN_EXPIRED, fail_at=0.5),
    "drm": Script("Película protegida", fail=ErrorCode.DRM),
    "ffmpeg": Script("Falta ffmpeg", fail=ErrorCode.FFMPEG_MISSING),
    "disco": Script("Archivo enorme", fail=ErrorCode.DISK_FULL, fail_at=0.3),
    "extractor": Script("Sitio que cambió", fail=ErrorCode.EXTRACTOR_OUTDATED),
    "integridad": Script("Archivo dañado", fail=ErrorCode.INTEGRITY_FAILED, fail_at=1),
    "directo": Script("Emisión en directo", live=True, direct=True),
    "playlist": Script("Episodio de una lista"),
}
TOTAL_BYTES = 412_000_000


def pick(url: str) -> str:
    """El escenario se elige por palabra clave en la URL."""
    return next((name for name in SCRIPTS if name in url), "normal")


def media_info(url: str, scenario: str) -> MediaInfo:
    """Análisis simulado con varias calidades."""
    heights = ((1080, 412), (720, 230), (480, 120))
    variants = [
        Variant(
            id=str(height),
            has_video=True,
            has_audio=True,
            height=height,
            video_codec="avc1",
            audio_codec="mp4a",
            size_bytes=megabytes * 1_000_000,
        )
        for height, megabytes in heights
    ]
    variants.append(
        Variant(id="audio", has_video=False, has_audio=True, audio_codec="opus")
    )
    entries = []
    if scenario == "playlist":
        entries = [
            PlaylistEntry(index=n, url=f"{url}/{n}", title=f"Episodio {n}")
            for n in range(1, 9)
        ]
    return MediaInfo(
        url=url,
        engine="yt-dlp",
        extractor="Fake",
        media_id=scenario,
        title=SCRIPTS[scenario].title,
        uploader="Autora de prueba",
        duration_s=None if scenario == "directo" else 754.0,
        variants=variants,
        subtitles=["es", "en"],
        entries=entries,
        is_live=scenario == "directo",
        drm=scenario == "drm",
        guest_quality_limited=scenario == "login",
    )
