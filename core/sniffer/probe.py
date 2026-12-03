"""Sondeo de un candidato: se pide con sus cabeceras y se confirma por contenido.

El interceptor de Qt solo ve peticiones, no respuestas, así que lo único que
dice si algo es un manifiesto es pedirlo con los mismos headers, el mismo
User-Agent y las mismas cookies que usó el navegador. Un 403 se muestra
marcado, nunca como válido. Cada salto de redirección se vuelve a comprobar
contra redes privadas, y la cookie no viaja a otro host.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from urllib.parse import urljoin, urlsplit

import httpx

from core.contracts import EngineError, RequestContext
from core.queue.urls import Resolver, check_public, system_resolver
from core.sniffer.classify import Kind
from core.sniffer.content import (
    Manifest,
    looks_like_hls,
    looks_like_mpd,
    parse_hls,
    parse_mpd,
)
from core.sniffer.expiry import is_expired

Status = Literal["valid", "forbidden", "drm", "expired", "error"]
MAX_BYTES = 2_000_000
MAX_REDIRECTS = 5
TIMEOUT_S = 10.0
GONE = (404, 410)
DENIED = (401, 403)
VIDEO_TYPES = ("video/", "application/octet-stream", "binary/octet-stream")


@dataclass(frozen=True)
class ProbeResult:
    """Qué se encontró. `kind` es `None` si el contenido no es media."""

    status: Status
    kind: Kind | None = None
    manifest: Manifest | None = None
    http_status: int | None = None
    detail: str = ""


Probe = Callable[[str, Kind | None, RequestContext], ProbeResult]


def _headers(context: RequestContext) -> dict[str, str]:
    found = {
        "Referer": context.referer,
        "Origin": context.origin,
        "User-Agent": context.user_agent,
        "Cookie": context.cookie.get_secret_value() if context.cookie else None,
    }
    headers = {name: value for name, value in found.items() if value}
    headers["Accept"] = "*/*"
    return headers


def _fetch(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    check: Callable[[str], None],
) -> tuple[httpx.Response, bytes]:
    """GET con redirecciones a mano, validadas, y lectura acotada."""
    current, sent = url, dict(headers)
    for _ in range(MAX_REDIRECTS + 1):
        check(current)
        with client.stream("GET", current, headers=sent) as response:
            if response.is_redirect and (target := response.headers.get("location")):
                following = urljoin(current, target)
                if urlsplit(following).hostname != urlsplit(current).hostname:
                    sent.pop("Cookie", None)  # la cookie es del sitio original
                current = following
                continue
            body = b""
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) >= MAX_BYTES:
                    break
            return response, body[:MAX_BYTES]
    raise httpx.TooManyRedirects("demasiadas redirecciones")


def _by_content(text: str) -> ProbeResult | None:
    """`None` si no es un manifiesto."""
    if looks_like_hls(text):
        manifest = parse_hls(text)
    elif looks_like_mpd(text):
        manifest = parse_mpd(text)
    else:
        return None
    status: Status = "drm" if manifest.drm else "valid"
    return ProbeResult(status, manifest.kind, manifest, detail=manifest.drm_reason)


def probe_url(
    url: str,
    hint: Kind | None,
    context: RequestContext,
    *,
    allow_private: bool = False,
    resolve: Resolver = system_resolver,
    client: httpx.Client | None = None,
    now: datetime | None = None,
) -> ProbeResult:
    """Sondea una URL; nunca lanza: un fallo es un `ProbeResult` no válido."""
    if is_expired(url, now):
        return ProbeResult("expired", hint, detail="la URL ya caducó")
    own = client or httpx.Client(
        timeout=TIMEOUT_S,
        trust_env=False,
        verify=not context.no_check_certificate,
        proxy=context.proxy,
    )
    headers = _headers(context)
    if hint in ("mp4", "webm"):
        headers["Range"] = "bytes=0-1023"
    try:
        response, body = _fetch(
            own, url, headers, lambda link: check_public(link, allow_private, resolve)
        )
    except EngineError as error:
        return ProbeResult(
            "forbidden", hint, detail=f"dirección bloqueada: {error.detail}"
        )
    except httpx.HTTPError as error:
        return ProbeResult("error", hint, detail=f"sin respuesta: {error}")
    finally:
        if client is None:
            own.close()
    code = response.status_code
    if code in DENIED:
        return ProbeResult("forbidden", hint, http_status=code, detail=f"HTTP {code}")
    if code in GONE:
        return ProbeResult("expired", hint, http_status=code, detail=f"HTTP {code}")
    if code >= 500:  # falla el servidor, no es que nos rechace
        return ProbeResult("error", hint, http_status=code, detail=f"HTTP {code}")
    if code not in (200, 206):
        return ProbeResult("forbidden", hint, http_status=code, detail=f"HTTP {code}")
    if hint in ("mp4", "webm"):
        kind_ok = (
            response.headers.get("content-type", "").lower().startswith(VIDEO_TYPES)
        )
        if kind_ok:
            return ProbeResult("valid", hint, http_status=code)
        return ProbeResult("forbidden", None, http_status=code, detail="no es video")
    try:
        found = _by_content(body.decode("utf-8", errors="replace"))
    except ValueError as error:
        return ProbeResult("forbidden", hint, http_status=code, detail=str(error))
    if found is None:
        return ProbeResult(
            "forbidden", None, http_status=code, detail="no es un manifiesto"
        )
    return ProbeResult(found.status, found.kind, found.manifest, code, found.detail)
