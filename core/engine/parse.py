"""Traduce la salida de yt-dlp a los modelos del contrato."""

from typing import Any

from core.contracts import ErrorCode, MediaInfo, PlaylistEntry, Variant

_MANIFESTS = ("mpd", "m3u8")
_DIRECT = ("http", "https")

# Fragmentos de mensajes de yt-dlp, en minúsculas. Heurísticos: no están
# documentados en la ayuda; lo que no encaje queda como `UNKNOWN`.
_ERRORS: tuple[tuple[ErrorCode, tuple[str, ...]], ...] = (
    (ErrorCode.DRM, ("drm protect", "drm-protected", "is drm")),
    (ErrorCode.GEO_BLOCKED, ("in your country", "geo restrict", "geo-restrict")),
    (
        ErrorCode.LOGIN_REQUIRED,
        (
            "sign in",
            "log in",
            "login required",
            "--cookies",
            "registered users",
            "must be logged in",
            "requires authentication",
            "empty media response",
            "rate-limit reached",
            "age-restricted",
            "no video could be found in this tweet",
        ),
    ),
    # Una página que no existe no es un fallo de red: reintentar no sirve.
    (
        ErrorCode.UNSUPPORTED_URL,
        ("unsupported url", "unable to download webpage: http error 404"),
    ),
    (ErrorCode.JS_RUNTIME_MISSING, ("javascript runtime", "js runtime")),
    (ErrorCode.FFMPEG_MISSING, ("ffmpeg is not installed", "ffmpeg not found")),
    (ErrorCode.DISK_FULL, ("no space left", "not enough space")),
    (ErrorCode.FORBIDDEN_REFERER, ("http error 403",)),
    (ErrorCode.TOKEN_EXPIRED, ("http error 410",)),
    (ErrorCode.TIMEOUT, ("timed out",)),
    (
        ErrorCode.EXTRACTOR_OUTDATED,
        (
            "unable to extract",
            "no video formats found",
            "invalid ciphertext",
            "list indices must be integers",
            "please report this issue",
        ),
    ),
    (
        ErrorCode.NETWORK,
        (
            "unable to download",
            "getaddrinfo",
            "connection",
            "more expected",
            "giving up after",
            "incomplete read",
            "remote end closed",
            "broken pipe",
            "reset by peer",
        ),
    ),
)


def classify_error(stderr: str) -> ErrorCode:
    """Código accionable a partir de las líneas `ERROR:` de yt-dlp."""
    errors = [
        line
        for line in stderr.splitlines()
        if line.startswith("ERROR:") and line.removeprefix("ERROR:").strip()
    ]
    text = "\n".join(errors or stderr.splitlines()).lower()
    for code, marks in _ERRORS:
        if any(mark in text for mark in marks):
            return code
    return ErrorCode.UNKNOWN


def _positive(value: Any) -> float | None:
    """yt-dlp puede devolver -1 o negativos en tamaños y bitrates."""
    return float(value) if isinstance(value, int | float) and value > 0 else None


def _integer(value: Any) -> int | None:
    number = _positive(value)
    return int(number) if number else None


def is_manifest_file(item: dict[str, Any]) -> bool:
    """Un .mpd o .m3u8 ofrecido como archivo directo: bajaría solo el texto."""
    if item.get("protocol") not in _DIRECT:
        return False
    if item.get("ext") in _MANIFESTS:
        return True
    path = str(item.get("url") or "").split("?", 1)[0].lower()
    return path.endswith((".m3u8", ".mpd"))


def parse_variant(item: dict[str, Any]) -> Variant | None:
    """Una entrada de `formats`; `None` si no es video ni audio descargable."""
    video, audio = item.get("vcodec"), item.get("acodec")
    # "none" significa que no hay pista; ausente significa que no se sabe.
    if is_manifest_file(item) or (video == "none" and audio == "none"):
        return None
    has_video = video != "none" and item.get("video_ext") != "none"
    bitrate = _positive(item.get("tbr"))
    return Variant(
        id=str(item["format_id"]),
        has_video=has_video,
        has_audio=audio != "none",
        height=_integer(item.get("height")),
        fps=_positive(item.get("fps")),
        video_codec=None if video == "none" else video,
        audio_codec=None if audio == "none" else audio,
        bitrate_bps=int(bitrate * 1000) if bitrate else None,
        size_bytes=_integer(item.get("filesize"))
        or _integer(item.get("filesize_approx")),
        language=item.get("language"),
        drm=item.get("has_drm") is True,
    )


def _entries(data: dict[str, Any]) -> list[PlaylistEntry]:
    result = []
    for index, entry in enumerate(data.get("entries") or [], start=1):
        url = entry and (entry.get("webpage_url") or entry.get("url"))
        if url:
            result.append(PlaylistEntry(index=index, url=url, title=entry.get("title")))
    return result


def parse_info(data: dict[str, Any], url: str) -> MediaInfo:
    """Convierte el JSON de `--dump-single-json`."""
    formats = data.get("formats") or ([data] if data.get("format_id") else [])
    variants = [v for v in (parse_variant(f) for f in formats) if v]
    thumbnails = [t["url"] for t in data.get("thumbnails") or [] if t.get("url")]
    if not thumbnails and data.get("thumbnail"):
        thumbnails = [data["thumbnail"]]
    all_drm = bool(variants) and all(v.drm for v in variants)
    media_id = data.get("id")
    return MediaInfo(
        url=url,
        engine="yt-dlp",
        extractor=data.get("extractor_key") or data.get("extractor"),
        media_id=str(media_id) if media_id is not None else None,
        title=data.get("title") or str(media_id or url),
        uploader=data.get("uploader") or data.get("channel"),
        duration_s=_positive(data.get("duration")),
        thumbnails=thumbnails,
        variants=variants,
        subtitles=sorted(data.get("subtitles") or {}),
        entries=_entries(data),
        is_live=data.get("is_live") is True,
        drm=data.get("_has_drm") is True or all_drm,
    )
