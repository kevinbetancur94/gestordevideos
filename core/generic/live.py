"""Grabación de HLS en directo: recarga la lista, baja lo nuevo y lo une al terminar.

Termina con `#EXT-X-ENDLIST`, cuando el usuario pide terminar, tras `stale_cycles`
recargas sin segmentos nuevos o al alcanzar el tope de horas o de bytes. Lo grabado
queda siempre reproducible: se une lo que haya. Cancelar o pausar sí interrumpe.
Los huecos (la lista avanzó más de lo que se pudo bajar, un 404) se avisan y se salta.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.contracts import (
    CancelToken,
    DownloadSpec,
    EngineError,
    ErrorCode,
    Preset,
    Progress,
)
from core.generic import assemble
from core.generic.hls import INIT_BASE, MAX_PLAYLIST, choose_audio, choose_variant
from core.generic.http import Fetcher, HttpStatus
from core.generic.pieces import Piece, Tracker, fetch_all
from core.generic.playlist import MasterPlaylist, MediaPlaylist, Segment, parse
from core.postprocess.ffmpeg import remux

MISSING = Path("/__falta__")
Note = Callable[[str], None]


class Never:
    def is_set(self) -> bool:
        return False


@dataclass(frozen=True)
class Limits:
    max_seconds: float
    max_bytes: int
    stale_cycles: int


@dataclass
class LiveTrack:
    """Una pista que se graba: su lista y lo ya bajado, por tramos."""

    name: str
    url: str
    folder: Path
    runs: list[dict[str, Any]] = field(default_factory=list)
    last: int = -1
    stale: int = 0
    ended: bool = False
    current: tuple[object, ...] | None = None
    target: float = 4.0

    @property
    def state(self) -> Path:
        return self.folder / "live.json"

    def load(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        for leftover in self.folder.glob("*.part"):
            leftover.unlink()
        try:
            data = json.loads(self.state.read_text())
            self.runs, self.last = data["runs"], int(data["last"])
        except (OSError, ValueError, KeyError):
            self.runs, self.last = [], -1

    def save(self) -> None:
        self.state.write_text(json.dumps({"runs": self.runs, "last": self.last}))


def lenient(fetch: Callable[[Piece], Path]) -> Callable[[Piece], Path]:
    """Un segmento que ya no existe (404/410) se salta; el resto sí falla."""

    def one(piece: Piece) -> Path:
        try:
            return fetch(piece)
        except HttpStatus as error:
            if error.status in (404, 410) and piece.index < INIT_BASE:
                return MISSING
            raise

    return one


class LiveRecorder:
    def __init__(
        self,
        fetcher: Fetcher,
        spec: DownloadSpec,
        folder: Path,
        cancel: CancelToken,
        finish: Callable[[], bool],
        report: Callable[[Progress], None],
        limits: Limits,
        concurrency: int = 4,
        note: Note = lambda message: None,
        sleep: Callable[[float], None] = time.sleep,
        min_wait: float = 1.0,
    ) -> None:
        self.fetcher, self.spec, self.folder = fetcher, spec, folder
        self.cancel, self.finish, self.limits = cancel, finish, limits
        self.concurrency, self.note, self.sleep = concurrency, note, sleep
        self.min_wait = min_wait
        self.tracker = Tracker(None, report)
        self.started = time.monotonic()

    def run(self, url: str) -> list[Path]:
        tracks = self._tracks(url)
        for track in tracks:
            track.load()
        self.tracker.bytes = sum(
            f.stat().st_size for t in tracks for f in t.folder.glob("*.seg")
        )
        self.tracker.done = sum(len(r["pieces"]) for t in tracks for r in t.runs)
        reason = self._loop(tracks)
        self.note(f"grabación terminada: {reason}")
        files = [self._join(t) for t in tracks]
        return [self._finish(files)]

    # --- pasos

    def _tracks(self, url: str) -> list[LiveTrack]:
        body, final = self.fetcher.get(url, self.cancel, limit=MAX_PLAYLIST)
        top = parse(body.decode("utf-8", "replace"), final)
        if not isinstance(top, MasterPlaylist):
            return [LiveTrack("video", final, self.folder / "video")]
        if not top.variants:
            raise EngineError(ErrorCode.UNSUPPORTED_URL, "maestro sin calidades")
        variant = choose_variant(top, self.spec)
        tracks = [LiveTrack("video", variant.uri, self.folder / "video")]
        rendition = choose_audio(top, variant)
        if rendition and rendition.uri:
            tracks.append(LiveTrack("audio", rendition.uri, self.folder / "audio"))
        return tracks

    def _loop(self, tracks: list[LiveTrack]) -> str:
        while True:
            for track in tracks:
                try:
                    self._cycle(track)
                except HttpStatus as error:
                    if not self.tracker.done or error.status not in (
                        401,
                        403,
                        404,
                        410,
                    ):
                        raise
                    return f"el directo cerró la lista (HTTP {error.status})"
            if all(t.ended for t in tracks):
                return "fin de la emisión"
            if self.finish():
                return "detenida por el usuario"
            if self.tracker.bytes >= self.limits.max_bytes:
                return "tope de tamaño"
            if time.monotonic() - self.started >= self.limits.max_seconds:
                return "tope de duración"
            if min(t.stale for t in tracks) >= self.limits.stale_cycles:
                return "la emisión dejó de avanzar"
            self._wait(min(max(t.target / 2, self.min_wait) for t in tracks))

    def _wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.cancel.is_set() or self.finish():
                return
            self.sleep(min(0.2, max(end - time.monotonic(), 0)))
        if self.cancel.is_set():
            return

    def _cycle(self, track: LiveTrack) -> None:
        if track.ended:
            return
        body, final = self.fetcher.get(track.url, self.cancel, limit=MAX_PLAYLIST)
        playlist = parse(body.decode("utf-8", "replace"), final)
        if not isinstance(playlist, MediaPlaylist):
            raise EngineError(ErrorCode.UNSUPPORTED_URL, "se esperaba una lista")
        track.target = playlist.target_duration
        track.ended = playlist.endlist
        fresh = [s for s in playlist.segments if s.sequence > track.last]
        if not fresh:
            track.stale += 1
            return
        track.stale = 0
        if track.last >= 0 and fresh[0].sequence > track.last + 1:
            lost = fresh[0].sequence - track.last - 1
            self.note(f"hueco en {track.name}: faltan {lost} segmentos")
        self._download(track, fresh)

    def _download(self, track: LiveTrack, fresh: list[Segment]) -> None:
        pieces: list[Piece] = []
        slots: list[tuple[Piece, dict[str, Any]]] = []
        for seg in fresh:
            ident = (seg.init.uri, seg.init.byterange) if seg.init else None
            if not track.runs or seg.discontinuity or track.current != (ident,):
                init = None
                if seg.init:
                    init = Piece(
                        INIT_BASE + len(track.runs), 0, seg.init.uri, seg.init.byterange
                    )
                    pieces.append(init)
                track.runs.append(
                    {"init": init.filename if init else None, "pieces": []}
                )
                track.current = (ident,)
            piece = Piece(seg.sequence, seg.sequence, seg.uri, seg.byterange, seg.key)
            pieces.append(piece)
            slots.append((piece, track.runs[-1]))
        paths = fetch_all(
            pieces, track.folder, self.fetcher, self.cancel, self.concurrency,
            self.tracker, lenient,
        )  # fmt: skip
        bad = {
            p.index for p, path in zip(pieces, paths, strict=True) if path == MISSING
        }
        for piece, run in slots:
            if piece.index in bad:
                self.note(f"segmento {piece.index} ya no está en {track.name}")
            else:
                run["pieces"].append(piece.filename)
        track.last = fresh[-1].sequence
        track.save()

    def _join(self, track: LiveTrack) -> Path:
        files: list[Path] = []
        for number, run in enumerate(track.runs):
            names = run["pieces"]
            if not names:
                continue
            init = run["init"]
            joined = track.folder / f"run{number:05d}.bin"
            assemble.write_run(
                joined,
                track.folder / str(init) if init else None,
                [track.folder / n for n in names],
            )
            files.append(joined)
        if not files:
            raise EngineError(ErrorCode.NETWORK, "el directo no entregó segmentos")
        suffix = ".mp4" if any(r["init"] for r in track.runs) else ".ts"
        return assemble.join(files, track.folder / f"track{suffix}", Never())

    def _finish(self, tracks: list[Path]) -> Path:
        if self.spec.preset is Preset.AUDIO:
            output = self.folder / "media.m4a"
            args = ["-nostdin", "-v", "error", "-y", "-i", str(tracks[-1].resolve())]
            args += ["-vn", "-c", "copy", str(output.resolve())]
            assemble.run_ffmpeg(args, Never())
            return output
        output = self.folder / f"media.{self.spec.container}"
        return remux(tracks, output, cancel=Never())
