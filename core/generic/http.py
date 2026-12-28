"""Peticiones del motor genérico: cabeceras del contexto, redirecciones validadas,
reintentos con retroceso, límite de velocidad y cancelación.

La cookie solo viaja a hosts de la misma familia que la URL original (los
segmentos pueden estar en otro CDN y la cookie no es suya).
"""

import ipaddress
import random
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from urllib.parse import urljoin, urlsplit

import httpx

from core.contracts import CancelToken, EngineError, ErrorCode, RequestContext
from core.engine.download import DownloadCanceled
from core.generic.playlist import ByteRange
from core.queue.urls import Resolver, check_public, system_resolver

MAX_REDIRECTS = 5
TIMEOUT_S = 20.0
BACKOFF_S = 0.5
CHUNK = 64 * 1024
RETRYABLE = (429, 500, 502, 503, 504)
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class HttpStatus(Exception):
    """Respuesta HTTP que no se reintenta (403, 404, 410...)."""

    def __init__(self, status: int, url: str, challenge: bool = False) -> None:
        super().__init__(f"HTTP {status}")
        self.status, self.url = status, url
        self.challenge = challenge  # reto de Cloudflare: no es caducidad ni reintento


class Throttle:
    """Límite de velocidad compartido entre hilos (cubo simple)."""

    def __init__(self, bps: int | None) -> None:
        self.bps = bps
        self._lock = threading.Lock()
        self._next = time.monotonic()

    def wait(self, size: int) -> None:
        if not self.bps:
            return
        with self._lock:
            now = time.monotonic()
            self._next = max(self._next, now) + size / self.bps
            delay = self._next - now
        if delay > 0:
            time.sleep(min(delay, 5.0))


_SECOND_LEVEL = {"co", "com", "net", "org", "gov", "edu", "ac"}


def family(host: str) -> str:
    """Dominio registrable aproximado para compartir cookies entre subdominios."""
    clean = host.lower().rstrip(".")
    try:
        return str(ipaddress.ip_address(clean))
    except ValueError:
        pass
    labels = clean.split(".")
    if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


class Fetcher:
    """Cliente con el contexto de la descarga. Seguro entre hilos."""

    def __init__(
        self,
        context: RequestContext,
        origin_url: str,
        *,
        retries: int = 3,
        allow_private: bool = False,
        resolve: Resolver = system_resolver,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.context, self.retries = context, retries
        self.allow_private, self.resolve, self.sleep = allow_private, resolve, sleep
        self._extra_headers = dict(extra_headers or {})
        self._family = family(urlsplit(origin_url).hostname or "")
        self.throttle = Throttle(context.rate_limit_bps)
        self.client = client or httpx.Client(
            timeout=TIMEOUT_S,
            trust_env=False,
            verify=not context.no_check_certificate,
            proxy=context.proxy,
        )

    def close(self) -> None:
        self.client.close()

    def headers_for(self, url: str) -> dict[str, str]:
        c = self.context
        found = {
            "Referer": c.referer,
            "Origin": c.origin,
            "User-Agent": c.user_agent or DEFAULT_USER_AGENT,
        }
        host = urlsplit(url).hostname or ""
        if c.cookie and family(host) == self._family:
            found["Cookie"] = c.cookie.get_secret_value()
        headers = {name: value for name, value in found.items() if value}
        headers["Accept"] = "*/*"
        headers.update(self._extra_headers)
        return headers

    @contextmanager
    def open(
        self, url: str, span: ByteRange | None = None, start: int = 0
    ) -> Iterator[httpx.Response]:
        """GET en streaming; sigue redirecciones revalidando cada salto."""
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            check_public(current, self.allow_private, self.resolve)
            headers = self.headers_for(current)
            if span:
                end = span.offset + span.length - 1
                headers["Range"] = f"bytes={span.offset + start}-{end}"
            elif start:
                headers["Range"] = f"bytes={start}-"
            with self.client.stream("GET", current, headers=headers) as response:
                if response.is_redirect and (
                    target := response.headers.get("location")
                ):
                    current = urljoin(current, target)
                    continue
                if response.status_code >= 400:
                    mitigated = response.headers.get("cf-mitigated", "").lower()
                    raise HttpStatus(
                        response.status_code, current, mitigated == "challenge"
                    )
                yield response
                return
        raise EngineError(ErrorCode.NETWORK, "demasiadas redirecciones")

    def get(
        self,
        url: str,
        cancel: CancelToken,
        span: ByteRange | None = None,
        limit: int | None = None,
    ) -> tuple[bytes, str]:
        """Cuerpo completo y URL final, con reintentos por fallos transitorios."""

        def once() -> tuple[bytes, str]:
            with self.open(url, span) as response:
                body = bytearray()
                for chunk in response.iter_bytes(CHUNK):
                    if cancel.is_set():
                        raise DownloadCanceled
                    self.throttle.wait(len(chunk))
                    body += chunk
                    if limit and len(body) > limit:
                        raise EngineError(ErrorCode.UNSUPPORTED_URL, "respuesta enorme")
                return bytes(body), str(response.url)

        return self.retrying(once, cancel)

    def retrying[T](self, action: Callable[[], T], cancel: CancelToken) -> T:
        """Repite fallos transitorios con retroceso exponencial y jitter."""
        last: Exception | None = None
        for attempt in range(self.retries):
            if cancel.is_set():
                raise DownloadCanceled
            try:
                return action()
            except HttpStatus as error:
                if error.challenge or error.status not in RETRYABLE:
                    raise
                last = error
            except httpx.TransportError as error:
                last = error
            self.sleep(BACKOFF_S * 2**attempt * (0.5 + random.random()))
        if isinstance(last, httpx.TimeoutException):
            raise EngineError(ErrorCode.TIMEOUT, "sin respuesta a tiempo")
        if isinstance(last, HttpStatus):
            raise last
        raise EngineError(ErrorCode.NETWORK, f"{type(last).__name__}")
