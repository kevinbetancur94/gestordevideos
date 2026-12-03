"""Las piezas de una representación DASH: plantillas, líneas de tiempo y listas."""

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import urljoin

from core.generic.mpd_text import MpdError, child, children, expand

MAX_SEGMENTS = 200_000


@dataclass(frozen=True)
class Segment:
    """Una pieza: su URL, cuánto dura y, si es parte de un archivo, el rango."""

    url: str
    duration: float
    byte_range: tuple[int, int] | None = None


def segment_attrs(*levels: ET.Element) -> dict[str, str]:
    """Atributos de `SegmentTemplate`: el más cercano a la representación manda."""
    merged: dict[str, str] = {}
    for level in levels:
        node = child(level, "SegmentTemplate")
        if node is not None:
            merged.update(node.attrib)
    return merged


def timeline(*levels: ET.Element) -> ET.Element | None:
    found = None
    for level in levels:
        node = child(level, "SegmentTemplate")
        if node is not None and (line := child(node, "SegmentTimeline")) is not None:
            found = line
    return found


def timeline_points(
    line: ET.Element, scale: float, end: float | None
) -> list[tuple[int, float]]:
    """Pares (instante, duración en segundos) de un `SegmentTimeline`."""
    points: list[tuple[int, float]] = []
    clock = 0
    for entry in children(line, "S"):
        clock = int(entry.get("t", clock))
        length, repeat = int(entry.get("d", 0)), int(entry.get("r", 0))
        if length <= 0:
            raise MpdError("S sin duración")
        if repeat < 0:
            if end is None:
                raise MpdError("r=-1 sin duración de periodo")
            repeat = max(math.ceil((end * scale - clock) / length) - 1, 0)
        for _ in range(repeat + 1):
            points.append((clock, length / scale))
            clock += length
            if len(points) > MAX_SEGMENTS:
                raise MpdError("demasiados segmentos")
    return points


def from_template(
    attrs: dict[str, str],
    line: ET.Element | None,
    rep: ET.Element,
    base: str,
    span: float | None,
) -> tuple[Segment | None, list[Segment]]:
    scale = float(attrs.get("timescale", 1))
    values: dict[str, int | str] = {
        "RepresentationID": rep.get("id", ""),
        "Bandwidth": int(rep.get("bandwidth") or 0),
    }
    init = attrs.get("initialization")
    init_segment = Segment(urljoin(base, expand(init, **values)), 0.0) if init else None
    media, number = attrs.get("media"), int(attrs.get("startNumber", 1))
    if not media:
        raise MpdError("SegmentTemplate sin media")
    if line is not None:
        pieces = timeline_points(line, scale, span)
        built = [
            Segment(
                urljoin(base, expand(media, Number=number + i, Time=t, **values)), d
            )
            for i, (t, d) in enumerate(pieces)
        ]
        return init_segment, built
    each = float(attrs["duration"]) / scale if "duration" in attrs else 0.0
    if each <= 0 or span is None:
        raise MpdError("SegmentTemplate sin SegmentTimeline y sin duración conocida")
    count = math.ceil(span / each)
    if count > MAX_SEGMENTS:
        raise MpdError("demasiados segmentos")
    built = []
    for i in range(count):
        length = min(each, span - i * each)
        at = round(i * each * scale)
        built.append(
            Segment(
                urljoin(base, expand(media, Number=number + i, Time=at, **values)),
                length,
            )
        )
    return init_segment, built


def byte_range(text: str | None) -> tuple[int, int] | None:
    if not text or "-" not in text:
        return None
    start, _, end = text.partition("-")
    return (int(start), int(end)) if start.isdigit() and end.isdigit() else None


def from_list(
    node: ET.Element, base: str, span: float | None
) -> tuple[Segment | None, list[Segment]]:
    scale = float(node.get("timescale", 1))
    each = (
        float(node.get("duration", 0)) / scale
        if node.get("duration")
        else (span or 0.0)
    )
    start = child(node, "Initialization")
    init = (
        Segment(
            urljoin(base, start.get("sourceURL", "")),
            0.0,
            byte_range(start.get("range")),
        )
        if start is not None
        else None
    )
    built = [
        Segment(
            urljoin(base, s.get("media", base)), each, byte_range(s.get("mediaRange"))
        )
        for s in children(node, "SegmentURL")
    ]
    return init, built


def pieces(
    period: ET.Element,
    adaptation: ET.Element,
    rep: ET.Element,
    base: str,
    span: float | None,
) -> tuple[Segment | None, list[Segment]]:
    levels = (period, adaptation, rep)
    attrs = segment_attrs(*levels)
    if attrs:
        return from_template(attrs, timeline(*levels), rep, base, span)
    for level in (rep, adaptation, period):
        if (node := child(level, "SegmentList")) is not None:
            return from_list(node, base, span)
    # SegmentBase o nada: el BaseURL es un solo archivo (con su `sidx` dentro).
    return None, [Segment(base, span or 0.0)]
