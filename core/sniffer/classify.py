"""Qué es cada petición que ve el navegador: candidato, segmento o ruido.

Solo mira la URL y, si se conoce, el tipo de recurso. Lo dudoso se marca
`PROBE` y se confirma por contenido (`#EXTM3U`, `<MPD`), porque muchos
manifiestos no terminan en `.m3u8` ni en `.mpd`.
"""

import re
from dataclasses import dataclass
from enum import Enum, auto
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit

Kind = Literal["hls", "dash", "mp4", "webm"]

MANIFEST_EXT: dict[str, Kind] = {".m3u8": "hls", ".mpd": "dash"}
MEDIA_EXT: dict[str, Kind] = {".mp4": "mp4", ".m4v": "mp4", ".webm": "webm"}
# Piezas sueltas y recursos de la página: nunca son candidatos.
SEGMENT_EXT = {".ts", ".m4s", ".m4f", ".m4a", ".aac", ".ac3", ".ec3", ".cmfv", ".cmfa"}
NOISE_EXT = {
    ".vtt",
    ".webvtt",
    ".srt",
    ".ttml",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".avif",
    ".svg",
    ".ico",
    ".css",
    ".js",
    ".mjs",
    ".map",
    ".woff",
    ".woff2",
    ".ttf",
    ".key",
    ".html",
    ".htm",
}
# Un .mp4 con nombre de pieza (seg-12, chunk0003, frag_4, init) es un fragmento.
FRAGMENT_NAME = re.compile(
    r"(^|[-_.])(init|seg(ment)?|chunk|frag(ment)?|part)[-_]?\d*($|[-_.])"
    r"|^\d+$|[-_]\d{3,}$",
    re.IGNORECASE,
)
HINTS = ("m3u8", "mpd", "manifest", "playlist", "master", "hls", "dash", "stream")
PROBE_TYPES = {None, "xhr", "fetch", "media", "other"}
VOLATILE = {
    "token", "t", "tk", "exp", "expires", "expire", "expiry", "e", "sig", "signature",
    "s", "hash", "h", "st", "ts", "timestamp", "validfrom", "validto", "vt", "auth",
    "policy", "key-pair-id", "x-amz-signature", "x-amz-date", "x-amz-expires",
    "x-amz-security-token", "hdnts", "hdnea", "verify", "md5", "_",
}  # fmt: skip


class Verdict(Enum):
    """Qué hacer con una petición."""

    CANDIDATE = auto()  # ya se sabe lo que es
    PROBE = auto()  # puede ser un manifiesto: hay que mirar el contenido
    SEGMENT = auto()  # pieza suelta: se descarta
    IGNORE = auto()  # ruido o esquema no soportado


@dataclass(frozen=True)
class Classified:
    """Resultado de `classify`."""

    verdict: Verdict
    kind: Kind | None = None


def _extension(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    return "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""


def classify(url: str, resource_type: str | None = None) -> Classified:
    """Clasifica una URL; `resource_type` es el del navegador (`media`, `xhr`...)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return Classified(Verdict.IGNORE)
    extension = _extension(parts.path)
    if extension in MANIFEST_EXT:
        return Classified(Verdict.CANDIDATE, MANIFEST_EXT[extension])
    if extension in SEGMENT_EXT:
        return Classified(Verdict.SEGMENT)
    if extension in NOISE_EXT:
        return Classified(Verdict.IGNORE)
    if extension in MEDIA_EXT:
        stem = parts.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        if FRAGMENT_NAME.search(stem):
            return Classified(Verdict.SEGMENT)
        return Classified(Verdict.CANDIDATE, MEDIA_EXT[extension])
    if resource_type in PROBE_TYPES and any(h in url.lower() for h in HINTS):
        return Classified(Verdict.PROBE)
    return Classified(Verdict.IGNORE)


def dedupe_key(url: str) -> str:
    """Clave para no repetir un candidato que solo cambia de token o de caducidad."""
    parts = urlsplit(url)
    kept = sorted(
        (name.lower(), value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if name.lower() not in VOLATILE
    )
    host = (parts.hostname or "").lower()
    port = f":{parts.port}" if parts.port else ""
    query = f"?{urlencode(kept)}" if kept else ""
    return f"{parts.scheme.lower()}://{host}{port}{parts.path}{query}"
