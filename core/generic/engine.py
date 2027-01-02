"""Motor genérico: URL directa de media, HLS (y, más adelante, DASH).

Reconoce por contenido, no por extensión: pide el principio de la URL con las
cabeceras y cookies del contexto y decide si es un manifiesto o un archivo.
"""

import html as html_mod
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit

from pydantic import SecretStr

from core.api_schema import Settings
from core.auth.cookies import CookieJar
from core.contracts import (
    CancelToken,
    DownloadSpec,
    EngineError,
    ErrorCode,
    MediaInfo,
    Preset,
    ProgressCallback,
    RequestContext,
    Variant,
)
from core.generic.audio import to_audio
from core.generic.dash import DashDownloader, describe, subtitle_ids
from core.generic.direct import download_direct, extension_for, looks_like_media
from core.generic.hls import HlsDownloader, IsLive, subtitle_tracks
from core.generic.http import Fetcher, HttpStatus
from core.generic.live import Limits, LiveRecorder
from core.generic.mpd_text import MpdError
from core.generic.playlist import MasterPlaylist, MediaPlaylist, parse
from core.generic.resolve import page_resolver
from core.queue.urls import Resolver, system_resolver
from core.sniffer.content import looks_like_hls, looks_like_mpd
from core.sniffer.expiry import is_expired

HEAD_BYTES = 64 * 1024
MAX_HTML_BYTES = 512 * 1024
EXPIRED = (401, 403, 410)
GUEST_PROBES = 3  # cuántas de las mejores calidades se comprueban
MAX_MANIFEST = 8_000_000
Kind = Literal["hls", "dash", "direct"]

_HTML_M3U8_RE = re.compile(
    r"""https?://[^\s"'<>\\]+\.m3u8[^\s"'<>\\]*""", re.IGNORECASE
)
_HTML_SOURCE_MP4_RE = re.compile(
    r"""<(?:source|video)\b[^>]+src=["'](https?://[^"']+\.(?:mp4|webm)[^"']*)["']""",
    re.IGNORECASE,
)
_HTML_TITLE_RE = re.compile(
    r"""<meta[^>]+property=["']og:title["'][^>]+content=["']([^"']+)["']""",
    re.IGNORECASE,
)


def extract_html_media(page: str) -> tuple[str | None, str | None]:
    """Busca un stream `.m3u8` o `<source src=...mp4>` incrustado en HTML."""
    unescaped = html_mod.unescape(page)
    title_match = _HTML_TITLE_RE.search(unescaped)
    title = title_match.group(1).strip() if title_match else None
    m3u8s = _HTML_M3U8_RE.findall(unescaped)
    if m3u8s:
        m3u8s.sort(
            key=lambda u: ("master" not in u.lower(), "playlist" not in u.lower())
        )
        return m3u8s[0], title
    mp4 = _HTML_SOURCE_MP4_RE.search(unescaped)
    if mp4:
        return mp4.group(1), title
    return None, title


class Never:
    def is_set(self) -> bool:
        return False


@dataclass(frozen=True)
class Sniffed:
    """Qué hay detrás de una URL."""

    kind: Kind
    url: str  # tras redirecciones
    text: str | None = None
    content_type: str | None = None
    size: int | None = None
    etag: str | None = None
    head: bytes = b""
    ranges: bool = False  # el servidor admite pedir rangos de bytes
    title: str | None = None


def status_error(error: HttpStatus) -> EngineError:
    """Código accionable para un HTTP que no se reintenta."""
    codes = {
        401: ErrorCode.LOGIN_REQUIRED,
        403: ErrorCode.FORBIDDEN_REFERER,
        410: ErrorCode.TOKEN_EXPIRED,
        451: ErrorCode.GEO_BLOCKED,
    }
    if error.challenge:
        return EngineError(
            ErrorCode.FORBIDDEN_REFERER,
            f"HTTP {error.status}: Cloudflare pide una verificación; ábrelo en el "
            "navegador integrado, supérala y reintenta",
        )
    code = codes.get(error.status, ErrorCode.NETWORK)
    return EngineError(code, f"HTTP {error.status}")


def cookie_header(jar: CookieJar | None, url: str) -> str | None:
    found = jar.for_url(url) if jar else []
    return "; ".join(f"{c.name}={c.value}" for c in found) or None


def title_from(url: str) -> str:
    parts = urlsplit(url)
    stem = Path(unquote(parts.path)).stem
    generic = {"", "index", "master", "playlist", "manifest", "stream", "video"}
    return stem if stem.lower() not in generic else (parts.hostname or "video")


class GenericEngine:
    """Implementa `DownloadEngine` para lo que yt-dlp no resuelve."""

    name = "generic"

    def __init__(
        self,
        settings: Settings,
        jar: CookieJar | None = None,
        resolve: Resolver = system_resolver,
    ) -> None:
        self.settings, self.jar, self.resolve = settings, jar, resolve
        self.pause: Callable[[float], None] = time.sleep
        self.fragments = settings.fragment_concurrency
        self.retries = settings.segment_retries

    def _fetcher(self, url: str, context: RequestContext) -> Fetcher:
        if context.cookie is None and (header := cookie_header(self.jar, url)):
            context = context.model_copy(update={"cookie": SecretStr(header)})
        return Fetcher(
            context,
            url,
            retries=self.retries,
            allow_private=self.settings.allow_private_networks,
            resolve=self.resolve,
        )

    def sniff(self, fetcher: Fetcher, url: str, *, _from_html: bool = False) -> Sniffed:
        """Pide el principio de la URL y la clasifica por contenido."""
        with fetcher.open(url) as response:
            kind_type = response.headers.get("content-type")
            chunks = response.iter_bytes(HEAD_BYTES)
            head = next(chunks, b"")
            final = str(response.url)
            size = response.headers.get("content-length")
            etag = response.headers.get("etag")
            ranges = "bytes" in response.headers.get("accept-ranges", "").lower()
            start = head.decode("utf-8", "ignore")
            if looks_like_hls(start) or looks_like_mpd(start):
                rest = b"".join(chunks)
                text = (head + rest).decode("utf-8", "replace")
                kind: Kind = "hls" if looks_like_hls(text) else "dash"
                return Sniffed(kind, final, text, kind_type)
            if not _from_html and kind_type and "html" in kind_type.lower():
                buf = bytearray(head)
                for chunk in chunks:
                    buf.extend(chunk)
                    if len(buf) >= MAX_HTML_BYTES:
                        break
                embedded, page_title = extract_html_media(
                    buf.decode("utf-8", "replace")
                )
                if embedded:
                    found = self.sniff(fetcher, embedded, _from_html=True)
                    if page_title and not found.title:
                        return Sniffed(
                            found.kind,
                            found.url,
                            found.text,
                            found.content_type,
                            found.size,
                            found.etag,
                            found.head,
                            found.ranges,
                            page_title,
                        )
                    return found
        if not looks_like_media(kind_type, head):
            raise EngineError(
                ErrorCode.UNSUPPORTED_URL, "no es un video ni un manifiesto"
            )
        total = int(size) if size and size.isdigit() else None
        return Sniffed("direct", final, None, kind_type, total, etag, head[:16], ranges)

    # --- DownloadEngine

    def analyze(self, url: str, context: RequestContext) -> MediaInfo:
        fetcher = self._fetcher(url, context)
        try:
            found = self.sniff(fetcher, url)
            if found.kind == "direct":
                return self._direct_info(url, found)
            if found.kind == "dash":
                return self._dash_info(url, found)
            return self._hls_info(fetcher, url, found)
        except HttpStatus as error:
            raise status_error(error) from None
        finally:
            fetcher.close()

    def _direct_info(self, url: str, found: Sniffed) -> MediaInfo:
        variant = Variant(
            id="v0", has_video=True, has_audio=True, size_bytes=found.size
        )
        return MediaInfo(
            url=url,
            engine=self.name,
            extractor="generic",
            title=found.title or title_from(found.url),
            variants=[variant],
        )

    def _dash_info(self, url: str, found: Sniffed) -> MediaInfo:
        assert found.text is not None
        try:
            variants, duration, live = describe(found.text, found.url)
        except MpdError as error:
            raise EngineError(ErrorCode.UNSUPPORTED_URL, str(error)) from None
        return MediaInfo(
            url=url,
            engine=self.name,
            extractor="generic",
            title=found.title or title_from(found.url),
            duration_s=None if live else duration,
            variants=variants,
            subtitles=subtitle_ids(found.text, found.url),
            is_live=live,
        )

    def _hls_info(self, fetcher: Fetcher, url: str, found: Sniffed) -> MediaInfo:
        assert found.text is not None
        top = parse(found.text, found.url)
        never = Never()
        if isinstance(top, MasterPlaylist):
            denied = self._denied(fetcher, top)
            variants = [
                Variant(
                    id=f"v{i}",
                    has_video=True,
                    has_audio=bool(v.audio_group) or "mp4a" in (v.codecs or ""),
                    height=v.height,
                    bitrate_bps=v.bandwidth or None,
                    video_codec=(v.codecs or "").split(",")[0] or None,
                    accessible=v.uri not in denied,
                )
                for i, v in enumerate(top.variants)
            ]
            limited = bool(denied)
            subtitles = [sid for sid, _ in subtitle_tracks(top)]
            open_ones = [v for v in top.variants if v.uri not in denied]
            best = max(open_ones, key=lambda v: v.bandwidth, default=None)
            media = None
            if best:
                body, final = fetcher.get(best.uri, never, limit=MAX_MANIFEST)
                parsed = parse(body.decode("utf-8", "replace"), final)
                media = parsed if isinstance(parsed, MediaPlaylist) else None
        else:
            media = top
            limited = False
            subtitles = []
            variants = [Variant(id="v0", has_video=True, has_audio=True)]
        live = media is not None and not media.endlist
        duration = media.duration if media and media.endlist else None
        return MediaInfo(
            url=url,
            engine=self.name,
            extractor="generic",
            title=found.title or title_from(found.url),
            duration_s=duration,
            variants=variants,
            subtitles=subtitles,
            is_live=live,
            guest_quality_limited=limited,
        )

    def _denied(self, fetcher: Fetcher, master: MasterPlaylist) -> set[str]:
        """Calidades altas cuya lista responde 401/403 (solo con sesión iniciada)."""
        denied: set[str] = set()
        top = sorted(master.variants, key=lambda v: v.bandwidth, reverse=True)
        for variant in top[:GUEST_PROBES]:
            try:
                fetcher.get(variant.uri, Never(), limit=MAX_MANIFEST)
            except HttpStatus as error:
                if error.status in (401, 403):
                    denied.add(variant.uri)
        return denied

    def _hls(
        self,
        fetcher: Fetcher,
        spec: DownloadSpec,
        url: str,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
        resolver: Callable[[], str | None] | None,
    ) -> list[Path]:
        job = HlsDownloader(
            fetcher, spec, work_dir, cancel, on_progress, self.fragments,
            resolver=resolver, max_refresh=self.retries,
        )  # fmt: skip
        try:
            return job.run(url)
        except IsLive:
            return self._record(fetcher, spec, url, work_dir, on_progress, cancel)
        except HttpStatus as error:  # caducó el propio manifiesto
            fresh = (
                resolver()
                if resolver and error.status in EXPIRED and not error.challenge
                else None
            )
            if not fresh:
                raise
            return job.run(fresh)

    def _record(
        self,
        fetcher: Fetcher,
        spec: DownloadSpec,
        url: str,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
    ) -> list[Path]:
        """Directo HLS: graba hasta el fin, el tope o la orden de terminar."""
        s = self.settings
        limits = Limits(
            s.live_max_hours * 3600, int(s.live_max_gb * 1e9), s.live_stale_cycles
        )
        finish = getattr(cancel, "wants_finish", lambda: False)
        job = LiveRecorder(
            fetcher, spec, work_dir, cancel, finish, on_progress, limits,
            self.fragments,
        )  # fmt: skip
        return job.run(url)

    def download(
        self,
        spec: DownloadSpec,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
    ) -> list[Path]:
        files = self._download(spec, work_dir, on_progress, cancel)
        if spec.preset is Preset.AUDIO and files:
            return [to_audio(files[0], spec.audio_format, cancel), *files[1:]]
        return files

    def _download(
        self,
        spec: DownloadSpec,
        work_dir: Path,
        on_progress: ProgressCallback,
        cancel: CancelToken,
    ) -> list[Path]:
        fetcher = self._fetcher(spec.url, spec.context)
        resolver = None
        if spec.context.referer:  # con la página se puede pedir un manifiesto nuevo
            resolver = page_resolver(
                fetcher, spec.context.referer, spec.url, cancel, self.pause
            )
        try:
            url = spec.url
            if resolver and is_expired(url):
                url = resolver() or url
            try:
                found = self.sniff(fetcher, url)
            except HttpStatus as error:
                fresh = (
                    resolver()
                    if resolver and error.status in EXPIRED and not error.challenge
                    else None
                )
                if not fresh:
                    raise
                url = fresh
                found = self.sniff(fetcher, url)
            if found.kind == "direct":
                ext = extension_for(
                    urlsplit(found.url).path, found.content_type, found.head
                )
                return [
                    download_direct(
                        fetcher,
                        found.url,
                        work_dir,
                        cancel,
                        on_progress,
                        ext,
                        found.etag,
                        found.size,
                        self.fragments,
                        found.ranges,
                    )  # fmt: skip
                ]
            if found.kind == "dash":
                assert found.text is not None
                job = DashDownloader(
                    fetcher, spec, work_dir, cancel, on_progress, self.fragments
                )
                return job.run(found.text, found.url)
            return self._hls(
                fetcher, spec, url, work_dir, on_progress, cancel, resolver
            )
        except HttpStatus as error:
            raise status_error(error) from None
        finally:
            fetcher.close()
