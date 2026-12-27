"""Opciones de descarga de yt-dlp y lectura de su progreso.

Las opciones están en `docs/yt-dlp-help.txt`. La sintaxis de los selectores de
formato y los nombres de campos de progreso no salen en esa ayuda.
"""

import re
from urllib.parse import urlsplit

from core.contracts import DownloadSpec, DuplicatePolicy, Preset, Progress

MARK = "PROGRESO|"
_FIELDS = (
    "downloaded_bytes",
    "total_bytes",
    "total_bytes_estimate",
    "speed",
    "eta",
    "fragment_index",
    "fragment_count",
    "elapsed",
)
PROGRESS_TEMPLATE = (
    "download:" + MARK + "|".join(f"%(progress.{name})s" for name in _FIELDS)
)

_SAFE_ID = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*")
# Un .mpd/.m3u8 ofrecido como archivo directo solo bajaría el texto.
_NOT_MANIFEST = "[ext!=mpd][ext!=m3u8]"


def _safe(value: str) -> str:
    if not _SAFE_ID.fullmatch(value):
        raise ValueError("identificador de formato o idioma no válido")
    return value


def _sort_args(spec: DownloadSpec) -> list[str]:
    """Orden de preferencia: tope de resolución y, en mp4, códecs compatibles."""
    height = None
    if not spec.variant_id:
        height = {Preset.P1080: 1080, Preset.P720: 720}.get(spec.preset)
    # "res:720" prefiere la mayor que no supere 720; si no hay, la más cercana.
    resolution = f"res:{height}" if height else "res"
    if spec.container != "mp4":
        return ["-S", resolution] if height else []
    # Los códecs van después de la resolución para no perder calidad por ellos.
    return ["-S", f"lang,{resolution},fps,hdr:12,vcodec:h264,acodec:aac"]


_SOCIAL_HOSTS = (
    "tiktok.com",
    "instagram.com",
    "instagr.am",
    "facebook.com",
    "fb.watch",
    "fb.com",
    "x.com",
    "twitter.com",
    "t.co",
    "threads.net",
    "threads.com",
    "reddit.com",
    "redd.it",
    "pinterest.com",
    "pin.it",
    "twitch.tv",
    "bsky.app",
    "kwai.com",
    "snapchat.com",
    "linkedin.com",
)


def _is_youtube(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def is_social(url: str) -> bool:
    """Redes sociales cuyos CDNs suelen rechazar descargas divididas (aria2c)."""
    host = (urlsplit(url).hostname or "").lower()
    return any(host == d or host.endswith(f".{d}") for d in _SOCIAL_HOSTS)


def format_args(spec: DownloadSpec) -> list[str]:
    """Selector de formato, contenedor y conversión de audio."""
    if spec.preset is Preset.AUDIO:
        return ["-f", "ba/b", "-x", "--audio-format", spec.audio_format]
    args = _sort_args(spec)
    if spec.variant_id:
        video = _safe(spec.variant_id)
        if spec.audio_ids:
            selector = "+".join([video, *map(_safe, spec.audio_ids)])
            if len(spec.audio_ids) > 1:
                args.append("--audio-multistreams")
        elif spec.preset is Preset.VIDEO:
            selector = video
        else:
            selector = f"{video}+ba/{video}"
    elif spec.preset is Preset.VIDEO:
        selector = f"bv{_NOT_MANIFEST}/bv*{_NOT_MANIFEST}"
    else:
        selector = f"bv*{_NOT_MANIFEST}+ba/b{_NOT_MANIFEST}"
    args += ["-f", selector, "--merge-output-format", f"{spec.container}/mkv"]
    if spec.container != "webm":
        args += ["--remux-video", spec.container]
    return args


def download_args(
    spec: DownloadSpec, fragments: int = 4, retries: int = 3
) -> list[str]:
    """Todo lo que depende del pedido, sin cabeceras ni cookies."""
    if spec.playlist_items:
        raise ValueError("las playlists las expande la cola, una descarga por video")
    args = [
        *format_args(spec),
        "--no-playlist",
        # Miniatura para la carátula; el post-proceso la incrusta y la descarta.
        "--write-thumbnail",
        "--convert-thumbnails",
        "jpg",
        "--newline",
        "--progress-template",
        PROGRESS_TEMPLATE,
        "--progress-delta",
        "0.25",
        "--concurrent-fragments",
        str(fragments),
        "--fragment-retries",
        str(retries),
        # Por defecto yt-dlp salta fragmentos perdidos y entrega un video cortado.
        "--abort-on-unavailable-fragments",
        "--socket-timeout",
        "30",
    ]
    if _is_youtube(spec.url):
        # YouTube frena las descargas de un solo archivo largo; pedirlo por trozos
        # (--http-chunk-size) evita ese freno.
        args += ["--http-chunk-size", "10M"]
    if spec.duplicate_policy is DuplicatePolicy.OVERWRITE:
        args.append("--force-overwrites")
    if spec.context.rate_limit_bps:
        args += ["--limit-rate", str(spec.context.rate_limit_bps)]
    if spec.subtitle_ids:
        languages = ",".join(map(_safe, spec.subtitle_ids))
        args += ["--write-subs", "--sub-langs", languages]
    if spec.trim_start_s is not None or spec.trim_end_s is not None:
        start = spec.trim_start_s or 0
        end = spec.trim_end_s if spec.trim_end_s is not None else "inf"
        if spec.trim_end_s is not None and spec.trim_end_s <= start:
            raise ValueError("el final del recorte debe ser posterior al inicio")
        args += ["--download-sections", f"*{start}-{end}"]
    return args


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:  # yt-dlp escribe "NA" cuando no lo sabe
        return None
    return value if 0 <= value < float("inf") else None


def parse_progress(line: str) -> Progress | None:
    """Convierte una línea de la plantilla; `None` si es otra cosa."""
    if not line.startswith(MARK):
        return None
    parts = line[len(MARK) :].strip().split("|")
    if len(parts) != len(_FIELDS):
        return None
    done, total, estimate, speed, eta, index, count, elapsed = map(_number, parts)
    if done is None:
        return None
    size = total or estimate
    return Progress(
        downloaded_bytes=int(done),
        total_bytes=int(size) if size else None,
        speed_bps=speed,
        eta_s=eta,
        segments_done=int(index) if index is not None else None,
        segments_total=int(count) if count is not None else None,
        elapsed_s=elapsed or 0.0,
    )
