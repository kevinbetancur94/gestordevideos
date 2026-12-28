"""Análisis con el binario oficial de yt-dlp (opciones en docs/yt-dlp-help.txt).

Diagnóstico manual: `python -m core.engine.ytdlp URL`.
"""

import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from core.auth.cookies import Cookie, CookieJar, dump_netscape, parse_netscape
from core.auth.redact import redact
from core.contracts import (
    EngineError,
    ErrorCode,
    MediaInfo,
    RequestContext,
    Variant,
)
from core.engine import threads
from core.engine.parse import classify_error, parse_info

ANALYZE_TIMEOUT_S = 180


def needs_impersonate(error: EngineError) -> bool:
    """El sitio devolvió 403 o muro anti-bot: vale reintentar imitando Chrome."""
    text = error.detail.lower()
    return error.code in (
        ErrorCode.FORBIDDEN_REFERER,
        ErrorCode.NETWORK,
        ErrorCode.EXTRACTOR_OUTDATED,
        ErrorCode.UNKNOWN,
    ) and any(
        mark in text
        for mark in (
            "403",
            "cloudflare",
            "impersonat",
            "challenge",
            "unable to extract webpage",
        )
    )


def browser_cookie_args(browser: str) -> list[str]:
    return ["--cookies-from-browser", browser] if browser else []


def browser_cookies_failed(args: list[str], error: EngineError) -> bool:
    """Chrome/Edge abierto en Windows puede bloquear su base de cookies (DPAPI)."""
    if "--cookies-from-browser" not in args:
        return False
    text = error.detail.lower()
    return any(
        mark in text
        for mark in (
            "cookie database",
            "could not copy",
            "dpapi",
            "failed to decrypt",
            "keyring",
            "could not find",
        )
    )


def without_browser_cookies(args: list[str]) -> list[str]:
    """Los mismos argumentos sin `--cookies-from-browser`."""
    out: list[str] = []
    skip = 0
    for token in args:
        if skip:
            skip -= 1
            continue
        if token == "--cookies-from-browser":
            skip = 1
            continue
        out.append(token)
    return out


def default_binary() -> Path:
    """Ubicación del binario en el directorio de datos del usuario."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")
        name = "yt-dlp.exe"
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
        name = "yt-dlp"
    return Path(base) / "descargador" / "bin" / name


def context_args(context: RequestContext) -> list[str]:
    """Opciones de red y cabeceras. La cookie nunca va en la línea de comandos."""
    args: list[str] = []
    headers = {
        "Referer": context.referer,
        "Origin": context.origin,
        "User-Agent": context.user_agent,
    }
    for name, value in headers.items():
        if value:
            args += ["--add-headers", f"{name}:{value}"]
    if context.proxy:
        args += ["--proxy", context.proxy]
    if context.no_check_certificate:
        args.append("--no-check-certificates")
    return args


def _manual_cookies(url: str, context: RequestContext) -> list[Cookie]:
    host = urlsplit(url).hostname
    if not context.cookie or not host:
        return []
    pairs = context.cookie.get_secret_value().split(";")
    split = (pair.strip().partition("=") for pair in pairs)
    return [
        Cookie(f".{host}", name, value, subdomains=True)
        for name, separator, value in split
        if separator and name
    ]


class YtDlpAnalyzer:
    """Ejecuta el análisis. `command` permite sustituir el binario en pruebas."""

    def __init__(
        self,
        command: list[str] | None = None,
        jar: CookieJar | None = None,
        cookies_browser: str = "",
    ) -> None:
        self.command = command or [str(default_binary())]
        self.jar = jar
        self.cookies_browser = cookies_browser
        self._analyze_cache: dict[
            tuple[str, str | None, str | None, str], tuple[float, MediaInfo]
        ] = {}
        self._cache_lock = threading.Lock()

    @contextmanager
    def _cookie_args(self, url: str, context: RequestContext) -> Iterator[list[str]]:
        manual = _manual_cookies(url, context)
        if not self.jar:
            yield []
            return
        with self.jar.temporary_copy() as copy:
            if manual:
                stored = parse_netscape(copy.read_text(encoding="utf-8"))
                merged = {c.key: c for c in [*stored, *manual]}
                copy.write_text(dump_netscape(merged.values()), encoding="utf-8")
            yield ["--cookies", str(copy)]

    def analyze(self, url: str, context: RequestContext | None = None) -> MediaInfo:
        """Analiza sin descargar. Lanza `EngineError` con detalle redactado."""
        context = context or RequestContext()
        if urlsplit(url).scheme not in ("http", "https"):
            raise EngineError(ErrorCode.UNSUPPORTED_URL, "solo http o https")
        if threads.is_threads(url):
            found = threads.resolve(url, proxy=context.proxy)
            if found is None:
                raise EngineError(
                    ErrorCode.UNSUPPORTED_URL,
                    "no se encontró video en esa publicación de Threads",
                )
            return MediaInfo(
                url=url,
                engine="yt-dlp",
                extractor="Threads",
                title=found.title,
                thumbnails=[found.thumbnail] if found.thumbnail else [],
                variants=[
                    Variant(
                        id="mp4",
                        has_video=True,
                        has_audio=True,
                        video_codec="h264",
                        audio_codec="aac",
                    )
                ],
            )
        if context.cookie and not self.jar:
            raise ValueError("una cookie manual necesita la jarra")
        cache_key = (url, context.proxy, context.referer, self.cookies_browser)
        if context.cookie is None:
            with self._cache_lock:
                hit = self._analyze_cache.get(cache_key)
                if hit is not None and time.monotonic() - hit[0] < 300.0:
                    return hit[1]
        with self._cookie_args(url, context) as cookies:
            args = [
                *self.command,
                "--ignore-config",
                "--no-plugin-dirs",
                "--encoding",
                "utf-8",
                "--dump-single-json",
                "--flat-playlist",
                "--sleep-requests",
                "1",
                *context_args(context),
                *browser_cookie_args(self.cookies_browser),
                *cookies,
                url,
            ]
            output = self._run_with_fallbacks(args)
        try:
            info = parse_info(json.loads(output), url)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise EngineError(
                ErrorCode.UNKNOWN, f"respuesta no válida: {type(error).__name__}"
            ) from None
        if context.cookie is None:
            with self._cache_lock:
                self._analyze_cache[cache_key] = (time.monotonic(), info)
                if len(self._analyze_cache) > 50:
                    self._analyze_cache.pop(next(iter(self._analyze_cache)))
        return info

    def _run_with_fallbacks(self, args: list[str]) -> str:
        try:
            return self._run(args)
        except EngineError as error:
            if browser_cookies_failed(args, error):
                return self._run_with_fallbacks(without_browser_cookies(args))
            if needs_impersonate(error) and "--impersonate" not in args:
                return self._run_with_fallbacks(
                    [*args[:-1], "--impersonate", "chrome", args[-1]]
                )
            raise

    def _run(self, args: list[str]) -> str:
        try:
            done = subprocess.run(
                args,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=ANALYZE_TIMEOUT_S,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except FileNotFoundError:
            raise EngineError(ErrorCode.YTDLP_MISSING, self.command[0]) from None
        except subprocess.TimeoutExpired:
            raise EngineError(ErrorCode.TIMEOUT, "análisis sin respuesta") from None
        if done.returncode:
            detail = redact(done.stderr.strip()[-2000:])
            raise EngineError(classify_error(done.stderr), detail)
        return done.stdout


if __name__ == "__main__":
    print(YtDlpAnalyzer().analyze(sys.argv[1]).model_dump_json(indent=2))
