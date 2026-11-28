"""Validación, normalización y bloqueo de direcciones no públicas.

Límite conocido: solo se comprueba la URL que entrega el usuario. yt-dlp sigue
sus propias redirecciones, así que ahí no se puede revalidar cada salto.
"""

import hashlib
import ipaddress
import re
import socket
from collections.abc import Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from core.contracts import EngineError, ErrorCode, MediaInfo

_TRACKING = re.compile(r"(?i)^(utm_\w+|fbclid|gclid)$")
_SECOND_LEVEL = {"co", "com", "net", "org", "gov", "edu", "ac"}

Resolver = Callable[[str], list[str]]


def parse_input(text: str) -> list[str]:
    """Una URL por línea, sin vacías ni repetidas."""
    lines = (line.strip() for line in text.splitlines())
    return list(dict.fromkeys(line for line in lines if line))


def _split(url: str) -> tuple[str, str, int | None]:
    try:
        parts = urlsplit(url.strip())
        host, port = (parts.hostname or "").rstrip("."), parts.port
    except ValueError:
        raise EngineError(ErrorCode.UNSUPPORTED_URL, "URL mal formada") from None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not host or any(c.isspace() for c in url):
        raise EngineError(ErrorCode.UNSUPPORTED_URL, "solo URLs http o https")
    return scheme, host, port


def normalize_url(url: str) -> str:
    """Clave para detectar duplicados; no es la URL que se descarga."""
    scheme, host, port = _split(url)
    parts = urlsplit(url.strip())
    netloc = f"[{host}]" if ":" in host else host
    if port and port != {"http": 80, "https": 443}[scheme]:
        netloc += f":{port}"
    query = parse_qsl(parts.query, keep_blank_values=True)
    kept = sorted((k, v) for k, v in query if not _TRACKING.match(k))
    return urlunsplit((scheme, netloc, parts.path or "/", urlencode(kept), ""))


def unique_id(info: MediaInfo, url: str) -> MediaInfo:
    """El extractor genérico usa como ID el nombre del archivo, que se repite.

    Dos `master.m3u8` de sitios distintos no son el mismo video: se usa un
    resumen de la URL normalizada.
    """
    if info.extractor != "Generic":
        return info
    digest = hashlib.sha1(normalize_url(url).encode()).hexdigest()[:10]
    return info.model_copy(update={"media_id": digest})


def domain_of(url: str) -> str:
    """Dominio para el límite de un trabajo a la vez (aproximado)."""
    host = _split(url)[1]
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    labels = host.split(".")
    size = 2
    if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL:
        size = 3
    return ".".join(labels[-size:])


def system_resolver(host: str) -> list[str]:
    """Direcciones IP de un nombre."""
    return [str(item[4][0]) for item in socket.getaddrinfo(host, None)]


def check_public(
    url: str, allow_private: bool = False, resolve: Resolver = system_resolver
) -> None:
    """Lanza `BLOCKED_ADDRESS` si apunta a localhost o a una red privada."""
    host = _split(url)[1]
    if allow_private:
        return
    try:
        addresses = resolve(host)
    except (OSError, UnicodeError):
        raise EngineError(ErrorCode.NETWORK, f"no se pudo resolver {host}") from None
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise EngineError(ErrorCode.BLOCKED_ADDRESS, host)
