"""Análisis con el binario oficial de yt-dlp (opciones en docs/yt-dlp-help.txt).

Diagnóstico manual: `python -m core.engine.ytdlp URL`.
"""

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from core.auth.cookies import Cookie, CookieJar, dump_netscape, parse_netscape
from core.auth.redact import redact
from core.contracts import EngineError, ErrorCode, MediaInfo, RequestContext
from core.engine.parse import classify_error, parse_info

ANALYZE_TIMEOUT_S = 180


def needs_impersonate(error: EngineError) -> bool:
    """El sitio devolvió 403 o muro anti-bot: vale reintentar imitando Chrome."""
    text = error.detail.lower()
    return error.code in (
        ErrorCode.FORBIDDEN_REFERER,
        ErrorCode.NETWORK,
        ErrorCode.UNKNOWN,
    ) and ("403" in text or "cloudflare" in text or "impersonat" in text)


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
        self, command: list[str] | None = None, jar: CookieJar | None = None
    ) -> None:
        self.command = command or [str(default_binary())]
        self.jar = jar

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
        if context.cookie and not self.jar:
            raise ValueError("una cookie manual necesita la jarra")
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
                *cookies,
                url,
            ]
            try:
                output = self._run(args)
            except EngineError as error:
                if needs_impersonate(error) and "--impersonate" not in args:
                    output = self._run(
                        [*args[:-1], "--impersonate", "chrome", args[-1]]
                    )
                else:
                    raise
        try:
            return parse_info(json.loads(output), url)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise EngineError(
                ErrorCode.UNKNOWN, f"respuesta no válida: {type(error).__name__}"
            ) from None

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
