"""Subtítulos de HLS y DASH: se bajan como archivos `.vtt` junto al video.

HLS: pistas `#EXT-X-MEDIA:TYPE=SUBTITLES` con una lista de segmentos WebVTT.
DASH: representaciones de texto con WebVTT o TTML en uno o varios archivos.
No cubre subtítulos dentro de fMP4 (`stpp`/`wvtt` con inicialización) ni aplica
`X-TIMESTAMP-MAP`: los tiempos se toman tal cual vienen en cada segmento.
"""

import re
import xml.etree.ElementTree as ET

from core.generic.mpd_text import local

MAX_BYTES = 5_000_000
_CLOCK = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{2}(?:[.,]\d+)?)$")
_OFFSET = re.compile(r"^(\d+(?:\.\d+)?)(h|m|s|ms)$")
_UNITS = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}


def slug(label: str) -> str:
    """`es-419`, `English` → `es-419`, `english`; apto para un nombre de archivo."""
    return re.sub(r"[^a-z0-9-]+", "-", label.casefold()).strip("-") or "sub"


def assign_ids(labels: list[str]) -> list[str]:
    """Un id único por etiqueta: repetidas llevan -2, -3…"""
    seen: dict[str, int] = {}
    ids = []
    for label in labels:
        base = slug(label)
        seen[base] = seen.get(base, 0) + 1
        ids.append(base if seen[base] == 1 else f"{base}-{seen[base]}")
    return ids


def merge_vtt(bodies: list[str]) -> str:
    """Une segmentos WebVTT: una cabecera y cada cue una sola vez."""
    cues: list[str] = []
    seen: set[str] = set()
    for body in bodies:
        for block in re.split(r"\n\s*\n", body.lstrip("﻿").replace("\r\n", "\n")):
            block = block.strip("\n")
            if "-->" not in block or block in seen:
                continue
            seen.add(block)
            cues.append(block)
    return "WEBVTT\n\n" + "\n\n".join(cues) + ("\n" if cues else "")


def _seconds(value: str | None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if match := _CLOCK.match(value):
        hours, minutes, secs = match.groups()
        return (
            int(hours or 0) * 3600 + int(minutes) * 60 + float(secs.replace(",", "."))
        )
    if match := _OFFSET.match(value):
        return float(match.group(1)) * _UNITS[match.group(2)]
    return None


def _stamp(seconds: float) -> str:
    millis = round(seconds * 1000)
    hours, rest = divmod(millis, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    return f"{hours:02}:{minutes:02}:{rest // 1000:02}.{rest % 1000:03}"


def _text(node: ET.Element) -> str:
    parts: list[str] = []
    if node.text:
        parts.append(node.text)
    for sub in node:
        parts.append("\n" if local(sub.tag) == "br" else _text(sub))
        if sub.tail:
            parts.append(sub.tail)
    return "".join(parts)


def ttml_to_vtt(text: str) -> str:
    """TTML sencillo (`<p begin end>` con tiempos de reloj o con unidad)."""
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("TTML con DTD: se rechaza")
    root = ET.fromstring(text.lstrip("﻿ \t\r\n"))
    cues = []
    for node in root.iter():
        if local(node.tag) != "p":
            continue
        start, end = _seconds(node.get("begin")), _seconds(node.get("end"))
        if end is None and start is not None and (dur := _seconds(node.get("dur"))):
            end = start + dur
        lines = [ln.strip() for ln in _text(node).split("\n") if ln.strip()]
        if start is None or end is None or not lines:
            continue
        cues.append(f"{_stamp(start)} --> {_stamp(end)}\n" + "\n".join(lines))
    return "WEBVTT\n\n" + "\n\n".join(cues) + ("\n" if cues else "")


def to_vtt(bodies: list[bytes]) -> str:
    """WebVTT (uno o varios segmentos) o TTML (un solo documento) → un `.vtt`.

    `ValueError` si el contenido no es ninguno de los dos.
    """
    texts = [b.decode("utf-8", "replace") for b in bodies]
    if texts and all(t.lstrip("﻿").lstrip().startswith("WEBVTT") for t in texts):
        return merge_vtt(texts)
    if len(texts) == 1 and "<tt" in texts[0][:2000]:
        try:
            return ttml_to_vtt(texts[0])
        except ET.ParseError as error:
            raise ValueError(f"TTML ilegible: {error}") from None
    raise ValueError("formato de subtítulos no soportado")
