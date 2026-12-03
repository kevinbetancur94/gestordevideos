"""Playlists HLS (RFC 8216) a objetos: variantes, segmentos, claves y mapas.

Sin red: recibe el texto y la URL final (tras redirecciones) para resolver las
URIs relativas. La clave y el mapa pueden cambiar a mitad de lista, así que cada
segmento lleva los suyos.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

from core.contracts import EngineError, ErrorCode
from core.sniffer.content import ATTRIBUTE, RESOLUTION


@dataclass(frozen=True)
class ByteRange:
    """Porción de un recurso: longitud y posición."""

    length: int
    offset: int


@dataclass(frozen=True)
class Key:
    """`#EXT-X-KEY` vigente: AES-128 con su URI y su IV, si es explícito."""

    uri: str
    iv: bytes | None = None


@dataclass(frozen=True)
class MapInit:
    """`#EXT-X-MAP`: cabecera de inicialización de fMP4."""

    uri: str
    byterange: ByteRange | None = None


@dataclass(frozen=True)
class Segment:
    """Un segmento con todo lo que decide cómo se baja."""

    sequence: int
    uri: str
    duration: float
    key: Key | None = None
    init: MapInit | None = None
    byterange: ByteRange | None = None
    discontinuity: bool = False


@dataclass
class MediaPlaylist:
    """Lista de segmentos de una pista."""

    segments: list[Segment]
    target_duration: float
    media_sequence: int
    endlist: bool
    url: str = ""

    @property
    def duration(self) -> float:
        return sum(s.duration for s in self.segments)


@dataclass(frozen=True)
class Rendition:
    """Pista de audio o subtítulos declarada con `#EXT-X-MEDIA`."""

    type: str
    group: str
    name: str
    language: str | None
    uri: str | None
    default: bool


@dataclass(frozen=True)
class StreamVariant:
    """Calidad de un maestro (`#EXT-X-STREAM-INF`)."""

    uri: str
    bandwidth: int
    height: int | None
    codecs: str | None
    audio_group: str | None


@dataclass
class MasterPlaylist:
    """Maestro: calidades y pistas alternativas."""

    variants: list[StreamVariant]
    renditions: list[Rendition] = field(default_factory=list)


def attributes(line: str) -> dict[str, str]:
    body = line.split(":", 1)[1] if ":" in line else ""
    return {name: value.strip('"') for name, value in ATTRIBUTE.findall(body)}


def _fail(detail: str) -> EngineError:
    return EngineError(ErrorCode.UNSUPPORTED_URL, detail)


def parse_byterange(value: str, previous_end: int | None) -> ByteRange:
    length, _, offset = value.partition("@")
    start = int(offset) if offset else previous_end
    if start is None:
        raise _fail("BYTERANGE sin posición y sin rango anterior")
    return ByteRange(int(length), start)


def parse_iv(value: str) -> bytes:
    digits = value.lower().removeprefix("0x").rjust(32, "0")
    if len(digits) != 32 or not re.fullmatch(r"[0-9a-f]+", digits):
        raise _fail("IV de la clave no válido")
    return bytes.fromhex(digits)


def iv_for(key: Key, sequence: int) -> bytes:
    """IV explícito o, si falta, el número de secuencia (RFC 8216 §5.2)."""
    return key.iv if key.iv is not None else sequence.to_bytes(16, "big")


def parse(text: str, url: str) -> MasterPlaylist | MediaPlaylist:
    """Maestro o lista de medios, según tenga `#EXT-X-STREAM-INF`."""
    lines = [line.strip() for line in text.lstrip("﻿").splitlines() if line.strip()]
    if not lines or lines[0] != "#EXTM3U":
        raise _fail("no es una playlist HLS")
    if any(line.startswith("#EXT-X-STREAM-INF") for line in lines):
        return _master(lines, url)
    return _media(lines, url)


def _master(lines: list[str], url: str) -> MasterPlaylist:
    master = MasterPlaylist([])
    pending: dict[str, str] | None = None
    for line in lines:
        if line.startswith("#EXT-X-MEDIA:"):
            a = attributes(line)
            uri = urljoin(url, a["URI"]) if a.get("URI") else None
            master.renditions.append(
                Rendition(
                    a.get("TYPE", ""),
                    a.get("GROUP-ID", ""),
                    a.get("NAME", ""),
                    a.get("LANGUAGE"),
                    uri,
                    a.get("DEFAULT") == "YES",
                )
            )
        elif line.startswith("#EXT-X-STREAM-INF:"):
            pending = attributes(line)
        elif pending is not None and not line.startswith("#"):
            size = RESOLUTION.match(pending.get("RESOLUTION", ""))
            master.variants.append(
                StreamVariant(
                    urljoin(url, line),
                    int(pending.get("BANDWIDTH", pending.get("AVERAGE-BANDWIDTH", 0))),
                    int(size.group(2)) if size else None,
                    pending.get("CODECS"),
                    pending.get("AUDIO"),
                )
            )
            pending = None
    return master


def _media(lines: list[str], url: str) -> MediaPlaylist:
    sequence = 0
    first = 0
    target = 0.0
    endlist = False
    key: Key | None = None
    init: MapInit | None = None
    duration, rng, gap = 0.0, None, False
    last_end: dict[str, int] = {}
    segments: list[Segment] = []
    for line in lines[1:]:
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            sequence = first = int(line.split(":", 1)[1])
        elif line.startswith("#EXT-X-TARGETDURATION:"):
            target = float(line.split(":", 1)[1])
        elif line.startswith("#EXT-X-ENDLIST"):
            endlist = True
        elif line.startswith("#EXT-X-DISCONTINUITY") and "SEQUENCE" not in line:
            gap = True
        elif line.startswith("#EXT-X-KEY:"):
            key = _key(line, url)
        elif line.startswith("#EXT-X-MAP:"):
            a = attributes(line)
            span = parse_byterange(a["BYTERANGE"], None) if "BYTERANGE" in a else None
            init = MapInit(urljoin(url, a["URI"]), span)
        elif line.startswith("#EXT-X-BYTERANGE:"):
            rng = line.split(":", 1)[1]
        elif line.startswith("#EXTINF:"):
            duration = float(line.split(":", 1)[1].split(",", 1)[0] or 0)
        elif not line.startswith("#"):
            absolute = urljoin(url, line)
            span = parse_byterange(rng, last_end.get(absolute)) if rng else None
            if span:
                last_end[absolute] = span.offset + span.length
            segments.append(Segment(sequence, absolute, duration, key, init, span, gap))
            sequence += 1
            duration, rng, gap = 0.0, None, False
    return MediaPlaylist(segments, target, first, endlist, url)


def _key(line: str, url: str) -> Key | None:
    a = attributes(line)
    method = a.get("METHOD", "NONE")
    if method == "NONE":
        return None
    if method != "AES-128":
        raise _fail(f"cifrado {method} no soportado")
    if a.get("KEYFORMAT", "identity").lower() != "identity":
        raise EngineError(ErrorCode.DRM, a.get("KEYFORMAT", ""))
    iv = parse_iv(a["IV"]) if "IV" in a else None
    return Key(urljoin(url, a["URI"]), iv)
