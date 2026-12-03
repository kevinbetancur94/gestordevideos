"""Plan de descarga de un MPD de DASH: qué piezas pedir, en qué orden (sin red).

Cubre `SegmentTemplate` (`$Number$` y `$Time$`), `SegmentTimeline`,
`SegmentBase`, `SegmentList`, `BaseURL` anidado (MPD, Period, AdaptationSet,
Representation) y varios `Period`. Elige una pista de video y otra de audio por
periodo; descargarlas y unirlas con ffmpeg es cosa del motor. Un
`ContentProtection` es DRM y se rechaza antes de planificar nada.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urljoin

from core.contracts import EngineError, ErrorCode
from core.generic.mpd_segments import Segment, pieces
from core.generic.mpd_text import MpdError, child, children, local, parse_duration

MAX_BYTES = 2_000_000
Kind = Literal["video", "audio", "text"]


@dataclass(frozen=True)
class Track:
    """Una representación elegida, con su inicialización y sus piezas."""

    kind: Kind
    id: str
    bandwidth: int | None
    height: int | None
    codecs: str | None
    language: str | None
    init: Segment | None
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class PeriodPlan:
    """Lo que se descarga de un periodo."""

    start: float
    duration: float | None
    video: Track | None
    audio: Track | None
    text: tuple[Track, ...]


@dataclass(frozen=True)
class MpdPlan:
    """Periodos en orden; si hay varios, hay que concatenarlos sin recodificar."""

    live: bool
    duration: float | None
    periods: tuple[PeriodPlan, ...]


@dataclass(frozen=True)
class Selection:
    """Qué calidad y qué audio se prefieren."""

    max_height: int | None = None
    audio_language: str | None = None


def _load(text: str) -> ET.Element:
    if len(text) > MAX_BYTES:
        raise MpdError("MPD demasiado grande")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise MpdError("MPD con DTD: se rechaza")
    try:
        root = ET.fromstring(text.lstrip("\ufeff \t\r\n"))
    except ET.ParseError as error:
        raise MpdError(f"MPD ilegible: {error}") from error
    if local(root.tag) != "MPD":
        raise MpdError("la raíz no es MPD")
    if any(local(e.tag) == "ContentProtection" for e in root.iter()):
        raise EngineError(ErrorCode.DRM, "el MPD declara ContentProtection")
    return root


def _base(parent: ET.Element, base: str) -> str:
    node = child(parent, "BaseURL")
    return urljoin(base, node.text.strip()) if node is not None and node.text else base


def _kind(adaptation: ET.Element, rep: ET.Element) -> Kind | None:
    hint = " ".join(
        v
        for v in (
            adaptation.get("contentType"),
            adaptation.get("mimeType"),
            rep.get("mimeType"),
        )
        if v
    ).lower()
    codecs = (rep.get("codecs") or adaptation.get("codecs") or "").lower()
    if "video" in hint or ("height" in rep.attrib and "audio" not in hint):
        return "video"
    if "audio" in hint or codecs.startswith(("mp4a", "opus", "ac-3", "ec-3", "flac")):
        return "audio"
    if "text" in hint or "subtitle" in hint or codecs.startswith(("stpp", "wvtt")):
        return "text"
    return None


def _track(
    kind: Kind,
    adaptation: ET.Element,
    rep: ET.Element,
    init: Segment | None,
    parts: list[Segment],
) -> Track:
    height = rep.get("height") or adaptation.get("height")
    return Track(
        kind=kind,
        id=rep.get("id", ""),
        bandwidth=int(rep.get("bandwidth") or 0) or None,
        height=int(height) if height else None,
        codecs=rep.get("codecs") or adaptation.get("codecs"),
        language=adaptation.get("lang"),
        init=init,
        segments=tuple(parts),
    )


def _pick(
    options: list[tuple[Track, ET.Element]], kind: Kind, wanted: Selection
) -> Track | None:
    """La mejor pista del tipo; el audio prefiere el idioma pedido."""
    found = [t for t, _ in options if t.kind == kind]
    if not found:
        return None
    if kind == "video" and wanted.max_height:
        under = [t for t in found if (t.height or 0) <= wanted.max_height]
        found = under or [min(found, key=lambda t: t.height or 0)]
    if kind == "audio" and wanted.audio_language:
        lang = wanted.audio_language.lower()
        same = [t for t in found if (t.language or "").lower().startswith(lang)]
        found = same or found
    return max(found, key=lambda t: (t.height or 0, t.bandwidth or 0))


def plan_mpd(text: str, mpd_url: str, wanted: Selection | None = None) -> MpdPlan:
    """Planifica un MPD. `mpd_url` es la URL final (tras redirecciones)."""
    wanted = wanted or Selection()
    root = _load(text)
    total = parse_duration(root.get("mediaPresentationDuration"))
    live = root.get("type") == "dynamic"
    top = _base(root, mpd_url)
    periods = children(root, "Period")
    starts: list[float] = []
    clock = 0.0
    for period in periods:
        declared = parse_duration(period.get("start"))
        clock = clock if declared is None else declared
        starts.append(clock)
        clock += parse_duration(period.get("duration")) or 0.0
    plans: list[PeriodPlan] = []
    for index, period in enumerate(periods):
        span = parse_duration(period.get("duration"))
        if span is None and index + 1 < len(periods):
            span = starts[index + 1] - starts[index]
        if span is None and total is not None:
            span = total - starts[index]
        options: list[tuple[Track, ET.Element]] = []
        period_base = _base(period, top)
        for adaptation in children(period, "AdaptationSet"):
            adaptation_base = _base(adaptation, period_base)
            for rep in children(adaptation, "Representation"):
                kind = _kind(adaptation, rep)
                if kind is None:
                    continue
                base = _base(rep, adaptation_base)
                init, parts = pieces(period, adaptation, rep, base, span)
                options.append((_track(kind, adaptation, rep, init, parts), rep))
        texts = tuple(t for t, _ in options if t.kind == "text")
        plans.append(
            PeriodPlan(
                starts[index],
                span,
                _pick(options, "video", wanted),
                _pick(options, "audio", wanted),
                texts,
            )
        )
    if not plans:
        raise MpdError("el MPD no tiene Period")
    return MpdPlan(live, total, tuple(plans))
