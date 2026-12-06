"""Descarga de HLS: elige calidad y pista de audio, baja los segmentos y los une.

El maestro se resuelve a una lista de medios por pista (video y, si el audio va
aparte, audio). Cada pista se baja con `pieces.fetch_all`, se une por tramos con
ffmpeg (`-c copy`) y, si hay dos pistas, se mezclan en un único archivo.
"""

import hashlib
import json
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
)
from core.generic import assemble
from core.generic.http import Fetcher, HttpStatus
from core.generic.pieces import Piece, Tracker, fetch_all
from core.generic.playlist import (
    MapInit,
    MasterPlaylist,
    MediaPlaylist,
    Rendition,
    StreamVariant,
    parse,
)
from core.generic.refresh import Refresher
from core.generic.subtitles import MAX_BYTES as MAX_SUB
from core.generic.subtitles import assign_ids, to_vtt
from core.postprocess.ffmpeg import remux


class IsLive(Exception):
    """La lista no termina: se graba con `live.LiveRecorder`."""


MAX_PLAYLIST = 8_000_000
INIT_BASE = 10_000_000  # índices de las inicializaciones, aparte de los segmentos
Note = Callable[[str], None]


def choose_variant(master: MasterPlaylist, spec: DownloadSpec) -> StreamVariant:
    """Por id (`v<n>`), o según el preajuste: mejor, tope de altura o la más ligera."""
    if spec.variant_id and spec.variant_id.startswith("v"):
        index = int(spec.variant_id[1:] or -1)
        if 0 <= index < len(master.variants):
            return master.variants[index]
    options = master.variants
    caps = {Preset.P1080: 1080, Preset.P720: 720}
    if spec.preset in caps:
        fits = [v for v in options if v.height is None or v.height <= caps[spec.preset]]
        options = fits or [min(options, key=lambda v: v.height or 0)]
    if spec.preset is Preset.AUDIO:
        return min(options, key=lambda v: v.bandwidth)
    return max(options, key=lambda v: (v.bandwidth, v.height or 0))


def subtitle_tracks(master: MasterPlaylist) -> list[tuple[str, Rendition]]:
    """Pistas de subtítulos con lista propia, con su id (idioma o nombre)."""
    found = [r for r in master.renditions if r.type == "SUBTITLES" and r.uri]
    ids = assign_ids([r.language or r.name for r in found])
    return list(zip(ids, found, strict=True))


def choose_audio(master: MasterPlaylist, variant: StreamVariant) -> Rendition | None:
    """Pista de audio aparte de la calidad elegida (la marcada por defecto)."""
    group = [
        r
        for r in master.renditions
        if r.type == "AUDIO" and r.uri and r.group == variant.audio_group
    ]
    return next((r for r in group if r.default), group[0] if group else None)


@dataclass
class Run:
    """Tramo continuo: misma inicialización y sin discontinuidad."""

    init: MapInit | None
    pieces: list[Piece]


def plan(playlist: MediaPlaylist) -> tuple[list[Run], list[Piece]]:
    """Tramos y todas las piezas a bajar (inicializaciones primero)."""
    runs: list[Run] = []
    for index, seg in enumerate(playlist.segments):
        piece = Piece(
            index, seg.sequence, seg.uri, seg.byterange, seg.key, seg.duration
        )
        if not runs or seg.discontinuity or runs[-1].init != seg.init:
            runs.append(Run(seg.init, []))
        runs[-1].pieces.append(piece)
    inits: dict[tuple[str, object], Piece] = {}
    for run in runs:
        if run.init:
            key = (run.init.uri, run.init.byterange)
            inits.setdefault(
                key, Piece(INIT_BASE + len(inits), 0, run.init.uri, run.init.byterange)
            )
    every = [*inits.values(), *(p for r in runs for p in r.pieces)]
    return runs, every


def init_piece(run: Run, every: list[Piece]) -> Piece | None:
    if not run.init:
        return None
    return next(
        p
        for p in every
        if p.index >= INIT_BASE
        and p.url == run.init.uri
        and p.span == run.init.byterange
    )


class HlsDownloader:
    """Una descarga HLS completa de un maestro o de una lista de medios."""

    def __init__(
        self,
        fetcher: Fetcher,
        spec: DownloadSpec,
        folder: Path,
        cancel: CancelToken,
        report: Callable[[Progress], None],
        concurrency: int = 4,
        note: Note = lambda message: None,
        resolver: Callable[[], str | None] | None = None,
        max_refresh: int = 3,
    ) -> None:
        self.fetcher, self.spec, self.folder = fetcher, spec, folder
        self.cancel, self.report, self.note = cancel, report, note
        self.concurrency = concurrency
        self._sha: dict[str, str] = {}
        self._master: MasterPlaylist | None = None
        self.resolver = resolver
        self.refresher = Refresher(
            self._reload if resolver else None, max_refresh, note
        )

    def run(self, url: str) -> list[Path]:
        """Devuelve el archivo final (`media.mp4`, `media.mkv`...)."""
        loaded = self._load(url)
        video, audio = loaded["video"], loaded.get("audio")
        if not video.endlist:
            raise IsLive
        total = len(video.segments) + (len(audio.segments) if audio else 0)
        tracker = Tracker(total, self.report)
        tracks = [self._track(video, "video", tracker)]
        if audio:
            tracks.append(self._track(audio, "audio", tracker))
        return [self._finish(tracks), *self._subtitles()]

    # --- pasos

    def _load(self, url: str) -> dict[str, MediaPlaylist]:
        """Pistas (video y, si va aparte, audio) a partir de un maestro o una lista."""
        text, final = self._text(url)
        top = parse(text, final)
        if not isinstance(top, MasterPlaylist):
            return {"video": self._remember(top, text, final)}
        if not top.variants:
            raise EngineError(ErrorCode.UNSUPPORTED_URL, "maestro sin calidades")
        self._master = top
        variant = choose_variant(top, self.spec)
        try:
            loaded = {"video": self._media(variant.uri)}
        except HttpStatus as error:
            if error.status not in (401, 403):
                raise
            # no se baja la calidad baja en silencio: se pide iniciar sesión
            raise EngineError(
                ErrorCode.LOGIN_REQUIRED, "la calidad elegida exige iniciar sesión"
            ) from None
        rendition = choose_audio(top, variant)
        if rendition and rendition.uri:
            loaded["audio"] = self._media(rendition.uri)
        return loaded

    def _subtitles(self) -> list[Path]:
        """Los subtítulos pedidos; si uno falla se avisa y la descarga sigue."""
        wanted = set(self.spec.subtitle_ids)
        if not wanted or self._master is None:
            return []
        files: list[Path] = []
        for sid, rendition in subtitle_tracks(self._master):
            if sid not in wanted or rendition.uri is None:
                continue
            try:
                lista = self._media(rendition.uri)
                bodies = [
                    self.fetcher.get(seg.uri, self.cancel, limit=MAX_SUB)[0]
                    for seg in lista.segments
                ]
                target = self.folder / f"media.{sid}.vtt"
                target.write_text(to_vtt(bodies), encoding="utf-8")
                files.append(target)
            except (HttpStatus, EngineError, ValueError) as error:
                self.note(f"subtítulo {sid} omitido: {error}")
        return files

    def _reload(self) -> dict[str, list[Piece]]:
        """Pide a quien resuelve una URL nueva del manifiesto y rehace las piezas."""
        assert self.resolver is not None
        fresh = self.resolver()
        if not fresh:
            raise EngineError(ErrorCode.TOKEN_EXPIRED, "no se pudo re-resolver")
        return {name: plan(pl)[1] for name, pl in self._load(fresh).items()}

    def _text(self, url: str) -> tuple[str, str]:
        body, final = self.fetcher.get(url, self.cancel, limit=MAX_PLAYLIST)
        return body.decode("utf-8", "replace"), final

    def _media(self, url: str) -> MediaPlaylist:
        text, final = self._text(url)
        playlist = parse(text, final)
        if not isinstance(playlist, MediaPlaylist):
            raise EngineError(
                ErrorCode.UNSUPPORTED_URL, "se esperaba una lista de medios"
            )
        return self._remember(playlist, text, final)

    def _remember(self, playlist: MediaPlaylist, text: str, url: str) -> MediaPlaylist:
        """Guarda la URL final y la huella de la lista, para reanudar con criterio."""
        playlist.url = url
        self._sha[url] = hashlib.sha256(text.encode()).hexdigest()
        return playlist

    def _track(self, playlist: MediaPlaylist, name: str, tracker: Tracker) -> Path:
        folder = self.folder / name
        runs, pieces = plan(playlist)
        self._align(folder, playlist, pieces)
        have = sum((folder / p.filename).exists() for p in pieces)
        tracker.done += have
        self.refresher.register(name, pieces)
        paths = fetch_all(
            pieces,
            folder,
            self.fetcher,
            self.cancel,
            self.concurrency,
            tracker,
            lambda fetch: self.refresher.guard(name, fetch),
        )
        by_index = dict(zip((p.index for p in pieces), paths, strict=True))
        files: list[Path] = []
        for number, run in enumerate(runs):
            init = init_piece(run, pieces)
            joined = folder / f"run{number:05d}.bin"
            assemble.write_run(
                joined,
                by_index[init.index] if init else None,
                [by_index[p.index] for p in run.pieces],
            )
            files.append(joined)
        suffix = ".mp4" if any(r.init for r in runs) else ".ts"
        return assemble.join(files, folder / f"track{suffix}", self.cancel)

    def _align(
        self, folder: Path, playlist: MediaPlaylist, pieces: list[Piece]
    ) -> None:
        """Reanudar solo lo que sigue valiendo; avisar si la lista cambió."""
        folder.mkdir(parents=True, exist_ok=True)
        sidecar = folder / "resume.json"
        sha = self._sha.get(playlist.url, "")
        if sidecar.exists():
            try:
                old = json.loads(sidecar.read_text())
            except (OSError, ValueError):
                old = {}
            if old.get("sha") != sha:
                keep = {p.filename for p in pieces}
                stale = [f for f in folder.glob("*.seg") if f.name not in keep]
                for file in stale:
                    file.unlink()
                reused = sum((folder / p.filename).exists() for p in pieces)
                self.note(
                    f"la lista cambió: se reutilizan {reused} de {len(pieces)} piezas"
                )
        for leftover in folder.glob("*.part"):
            leftover.unlink()
        sidecar.write_text(
            json.dumps({"sha": sha, "media_sequence": playlist.media_sequence})
        )

    def _finish(self, tracks: list[Path]) -> Path:
        container = self.spec.container
        if self.spec.preset is Preset.AUDIO:
            output = self.folder / "media.m4a"
            args = ["-nostdin", "-v", "error", "-y", "-i", str(tracks[-1].resolve())]
            assemble.run_ffmpeg(
                [*args, "-vn", "-c", "copy", str(output.resolve())], self.cancel
            )
            return output
        output = self.folder / f"media.{container}"
        return remux(tracks, output, cancel=self.cancel)
