"""Descarga de DASH: planifica el MPD, baja las piezas y une pistas y periodos.

Cada pista de cada periodo (inicialización + segmentos) se baja con
`pieces.fetch_all`, se escribe como un fMP4 continuo y se pasa por ffmpeg con
`-c copy`. Video y audio de un periodo se mezclan; varios periodos se concatenan.
"""

import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.contracts import (
    CancelToken,
    DownloadSpec,
    EngineError,
    ErrorCode,
    Preset,
    Progress,
    Variant,
)
from core.generic import assemble
from core.generic.hls import INIT_BASE
from core.generic.http import Fetcher, HttpStatus
from core.generic.mpd import MpdPlan, PeriodPlan, Selection, Track, plan_mpd
from core.generic.mpd_segments import Segment
from core.generic.mpd_text import MpdError, children
from core.generic.pieces import Piece, Tracker, fetch_all
from core.generic.playlist import ByteRange
from core.generic.subtitles import MAX_BYTES as MAX_SUB
from core.generic.subtitles import assign_ids, to_vtt
from core.postprocess.ffmpeg import remux

CAPS = {Preset.P1080: 1080, Preset.P720: 720}


@dataclass(frozen=True)
class Rep:
    """Una calidad de video declarada en el MPD."""

    height: int | None
    bandwidth: int
    codecs: str | None


def _reps(text: str) -> tuple[list[Rep], bool]:
    """Calidades de video del primer periodo y si hay audio."""
    root = ET.fromstring(text.lstrip("﻿ \t\r\n"))  # ya validado por plan_mpd
    first = children(root, "Period")[0]
    found: list[Rep] = []
    audio = False
    for adaptation in children(first, "AdaptationSet"):
        for rep in children(adaptation, "Representation"):
            hint = " ".join(
                v for v in (adaptation.get("contentType"), adaptation.get("mimeType"),
                            rep.get("mimeType"), rep.get("codecs")) if v
            ).lower()  # fmt: skip
            height = rep.get("height") or adaptation.get("height")
            if "audio" in hint or hint.startswith("mp4a"):
                audio = True
            elif "video" in hint or height:
                found.append(
                    Rep(
                        int(height) if height else None,
                        int(rep.get("bandwidth") or 0),
                        rep.get("codecs") or adaptation.get("codecs"),
                    )
                )
    return found, audio


def describe(text: str, url: str) -> tuple[list[Variant], float | None, bool]:
    """Calidades (`v<n>` en orden del MPD), duración y si es un directo."""
    plan = plan_mpd(text, url)  # valida y rechaza DRM
    reps, audio = _reps(text)
    variants = [
        Variant(
            id=f"v{i}",
            has_video=True,
            has_audio=audio,
            height=r.height,
            bitrate_bps=r.bandwidth or None,
            video_codec=(r.codecs or "").split(".")[0] or None,
        )
        for i, r in enumerate(reps)
    ] or [Variant(id="v0", has_video=False, has_audio=True)]
    spans = [p.duration for p in plan.periods]
    duration = plan.duration or (sum(spans) if None not in spans else None)  # type: ignore[arg-type]
    return variants, duration, plan.live


def subtitle_tracks(plan: MpdPlan) -> list[tuple[str, Track]]:
    """Subtítulos del primer periodo, con su id (idioma o id de la representación)."""
    texts = plan.periods[0].text if plan.periods else ()
    ids = assign_ids([t.language or t.id for t in texts])
    return list(zip(ids, texts, strict=True))


def subtitle_ids(text: str, url: str) -> list[str]:
    """Ids de subtítulos que se pueden pedir (solo MPD de un periodo)."""
    plan = plan_mpd(text, url)
    if len(plan.periods) != 1:
        return []
    return [sid for sid, track in subtitle_tracks(plan) if track.init is None]


def selection(spec: DownloadSpec, text: str) -> Selection:
    """Altura máxima según la calidad pedida (`v<n>`) o el preajuste."""
    if spec.variant_id and spec.variant_id.startswith("v"):
        reps, _ = _reps(text)
        index = int(spec.variant_id[1:] or -1)
        if 0 <= index < len(reps) and reps[index].height:
            return Selection(max_height=reps[index].height)
    return Selection(max_height=CAPS.get(spec.preset))


def span_of(segment: Segment) -> ByteRange | None:
    if segment.byte_range is None:
        return None
    start, end = segment.byte_range  # inclusivo
    return ByteRange(end - start + 1, start)


def track_pieces(track: Track) -> list[Piece]:
    """Inicialización (índice aparte) y segmentos en orden."""
    out = [
        Piece(index, 0, s.url, span_of(s), None, s.duration)
        for index, s in enumerate(track.segments)
    ]
    if track.init:
        out.append(Piece(INIT_BASE, 0, track.init.url, span_of(track.init)))
    return out


class DashDownloader:
    """Una descarga DASH completa de un MPD estático."""

    def __init__(
        self,
        fetcher: Fetcher,
        spec: DownloadSpec,
        folder: Path,
        cancel: CancelToken,
        report: Callable[[Progress], None],
        concurrency: int = 4,
    ) -> None:
        self.fetcher, self.spec, self.folder = fetcher, spec, folder
        self.cancel, self.report, self.concurrency = cancel, report, concurrency

    def run(self, text: str, url: str) -> list[Path]:
        try:
            plan = plan_mpd(text, url, selection(self.spec, text))
        except MpdError as error:
            raise EngineError(ErrorCode.UNSUPPORTED_URL, str(error)) from None
        if plan.live:
            raise EngineError(ErrorCode.UNSUPPORTED_URL, "directo: use el modo en vivo")
        audio_only = self.spec.preset is Preset.AUDIO
        wanted = [self._wanted(p, audio_only) for p in plan.periods]
        total = sum(len(t.segments) + bool(t.init) for tracks in wanted for t in tracks)
        tracker = Tracker(total, self.report)
        files: list[list[Path]] = []
        for number, tracks in enumerate(wanted):
            files.append(
                [self._track(f"p{number}-{t.kind}-{t.id}", t, tracker) for t in tracks]
            )
        return [self._finish(files, audio_only), *self._subtitles(plan)]

    def _subtitles(self, plan: MpdPlan) -> list[Path]:
        """Subtítulos pedidos (MPD de un periodo); los que fallan se omiten."""
        wanted = set(self.spec.subtitle_ids)
        if not wanted or len(plan.periods) != 1:
            return []
        files: list[Path] = []
        for sid, track in subtitle_tracks(plan):
            if sid not in wanted or track.init is not None:
                continue
            try:
                bodies = [
                    self.fetcher.get(s.url, self.cancel, span_of(s), MAX_SUB)[0]
                    for s in track.segments
                ]
                target = self.folder / f"media.{sid}.vtt"
                target.write_text(to_vtt(bodies), encoding="utf-8")
                files.append(target)
            except (HttpStatus, EngineError, ValueError):
                continue  # un subtítulo roto no debe tirar el video ya descargado
        return files

    @staticmethod
    def _wanted(period: PeriodPlan, audio_only: bool) -> list[Track]:
        tracks = [period.audio] if audio_only else [period.video, period.audio]
        found = [t for t in tracks if t is not None]
        if not found:
            raise EngineError(ErrorCode.UNSUPPORTED_URL, "periodo sin pistas")
        return found

    def _track(self, name: str, track: Track, tracker: Tracker) -> Path:
        folder = self.folder / name
        folder.mkdir(parents=True, exist_ok=True)
        for leftover in folder.glob("*.part"):
            leftover.unlink()
        pieces = track_pieces(track)
        tracker.done += sum((folder / p.filename).exists() for p in pieces)
        paths = dict(
            zip(
                (p.index for p in pieces),
                fetch_all(pieces, folder, self.fetcher, self.cancel,
                          self.concurrency, tracker),
                strict=True,
            )
        )  # fmt: skip
        init = paths.get(INIT_BASE)
        body = [paths[i] for i in sorted(paths) if i != INIT_BASE]
        suffix = ".m4a" if track.kind == "audio" else ".mp4"
        run = assemble.write_run(folder / "run.bin", init, body)
        return assemble.join([run], folder / f"track{suffix}", self.cancel)

    def _finish(self, files: list[list[Path]], audio_only: bool) -> Path:
        if audio_only:
            output = self.folder / "media.m4a"
            return assemble.join([f[0] for f in files], output, self.cancel)
        output = self.folder / f"media.{self.spec.container}"
        if len(files) == 1:
            return remux(files[0], output, cancel=self.cancel)
        periods = [
            remux(tracks, self.folder / f"period{n}.mkv", cancel=self.cancel)
            for n, tracks in enumerate(files)
        ]
        return assemble.join(periods, output, self.cancel)
