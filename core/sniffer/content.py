"""Qué es un manifiesto por dentro: variantes, directo y DRM (sin red).

Se aplica al texto que devuelve el sondeo. Distingue el cifrado de transporte
(`AES-128` con clave normal), que sí se descarga, del DRM: un `KEYFORMAT` que no
es `identity` en HLS, o un `ContentProtection` en un MPD.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Literal

MAX_MPD_BYTES = 2_000_000
ATTRIBUTE = re.compile(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)')
RESOLUTION = re.compile(r"^(\d+)x(\d+)$", re.IGNORECASE)
KEY_TAGS = ("#EXT-X-KEY:", "#EXT-X-SESSION-KEY:")
DRM_SYSTEMS = {
    "edef8ba9-79d6-4ace-a3c8-27dcd51d21ed": "Widevine",
    "9a04f079-9840-4286-ab92-e65be0885f95": "PlayReady",
    "94ce86fb-07ff-4f43-adb8-93d2fa968ca2": "FairPlay",
    "e2719d58-a985-b3c9-781a-b030af78d30e": "ClearKey",
}


@dataclass(frozen=True)
class Manifest:
    """Lo que interesa de un manifiesto HLS o DASH."""

    kind: Literal["hls", "dash"]
    master: bool  # ofrece varias calidades
    variants: int
    max_bandwidth: int | None
    max_height: int | None
    live: bool
    drm: bool
    drm_reason: str = ""


def looks_like_hls(text: str) -> bool:
    """Empieza por `#EXTM3U` (tolera BOM y espacios previos)."""
    return text.lstrip("\ufeff \t\r\n").startswith("#EXTM3U")


def looks_like_mpd(text: str) -> bool:
    """Contiene la raíz `<MPD`."""
    return "<MPD" in text[:4096] or "<mpd" in text[:4096].lower()


def _attributes(line: str) -> dict[str, str]:
    body = line.split(":", 1)[1] if ":" in line else ""
    return {name: value.strip('"') for name, value in ATTRIBUTE.findall(body)}


def _hls_drm(lines: list[str]) -> str:
    for line in lines:
        if line.startswith(KEY_TAGS):
            format_ = _attributes(line).get("KEYFORMAT", "identity")
            if (
                format_.lower() != "identity"
                and _attributes(line).get("METHOD") != "NONE"
            ):
                return format_
    return ""


def parse_hls(text: str) -> Manifest:
    """Maestro o lista de medios; falla con `ValueError` si no es HLS."""
    if not looks_like_hls(text):
        raise ValueError("no empieza por #EXTM3U")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    streams = [
        _attributes(line) for line in lines if line.startswith("#EXT-X-STREAM-INF:")
    ]
    reason = _hls_drm(lines)
    if streams:
        bandwidth = [int(a.get("BANDWIDTH") or 0) for a in streams]
        heights = [
            int(m.group(2))
            for a in streams
            if (m := RESOLUTION.match(a.get("RESOLUTION", "")))
        ]
        return Manifest(
            kind="hls",
            master=True,
            variants=len(streams),
            max_bandwidth=max(bandwidth) or None,
            max_height=max(heights, default=None),
            live=False,
            drm=bool(reason),
            drm_reason=reason,
        )
    ended = any(line.startswith("#EXT-X-ENDLIST") for line in lines)
    vod = any(line.startswith("#EXT-X-PLAYLIST-TYPE:VOD") for line in lines)
    has_segments = any(line.startswith("#EXTINF") for line in lines)
    live = has_segments and not ended and not vod
    return Manifest("hls", False, 1, None, None, live, bool(reason), reason)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _mpd_drm(root: ET.Element) -> str:
    found: list[str] = []
    for element in root.iter():
        if _local(element.tag) == "ContentProtection":
            scheme = (element.get("schemeIdUri") or "").lower()
            name = next(
                (n for uuid, n in DRM_SYSTEMS.items() if uuid in scheme), "cenc"
            )
            if name not in found:
                found.append(name)
    return ", ".join(found)


def parse_mpd(text: str) -> Manifest:
    """MPD de DASH; falla con `ValueError` si no es un MPD legible."""
    if len(text) > MAX_MPD_BYTES:
        raise ValueError("MPD demasiado grande")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("MPD con DTD: se rechaza")
    try:
        root = ET.fromstring(text.lstrip("\ufeff \t\r\n"))
    except ET.ParseError as error:
        raise ValueError(f"MPD ilegible: {error}") from error
    if _local(root.tag) != "MPD":
        raise ValueError("la raíz no es MPD")
    bandwidth: list[int] = []
    heights: list[int] = []
    video = 0
    for set_ in (e for e in root.iter() if _local(e.tag) == "AdaptationSet"):
        kind = f"{set_.get('contentType', '')}{set_.get('mimeType', '')}".lower()
        for rep in (e for e in set_ if _local(e.tag) == "Representation"):
            bandwidth.append(int(rep.get("bandwidth") or 0))
            rep_kind = kind + (rep.get("mimeType") or "").lower()
            if "audio" not in rep_kind and "text" not in rep_kind:
                video += 1
                heights.append(int(rep.get("height") or 0))
    reason = _mpd_drm(root)
    return Manifest(
        kind="dash",
        master=video > 1,
        variants=video,
        max_bandwidth=max(bandwidth, default=0) or None,
        max_height=max(heights, default=0) or None,
        live=root.get("type") == "dynamic",
        drm=bool(reason),
        drm_reason=reason,
    )
