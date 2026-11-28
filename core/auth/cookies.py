"""Jarra de cookies compartida, en formato Netscape (cookies.txt).

El archivo vive en el directorio de configuración. En Linux se crea con 0600;
en Windows hereda la ACL del usuario de `%APPDATA%`.
"""

import os
import tempfile
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from core.api_schema import CookieDomain

_HEADER = "# Netscape HTTP Cookie File"
_HTTP_ONLY = "#HttpOnly_"


class CookieError(Exception):
    """cookies.txt no válido. El mensaje nunca incluye valores."""


@dataclass(frozen=True)
class Cookie:
    """Una cookie; `expires` igual a 0 significa cookie de sesión."""

    domain: str
    name: str
    value: str = field(repr=False)
    path: str = "/"
    secure: bool = False
    expires: int = 0
    subdomains: bool = False
    http_only: bool = False

    @property
    def host(self) -> str:
        """Dominio sin el punto inicial, en minúsculas."""
        return self.domain.lstrip(".").lower()

    @property
    def key(self) -> tuple[str, str, str]:
        """Identidad para reemplazar versiones anteriores."""
        return self.host, self.path, self.name

    def expired(self, now: float) -> bool:
        """Indica si ya venció."""
        return 0 < self.expires <= now

    def matches(self, host: str, path: str, secure: bool) -> bool:
        """Reglas de dominio, ruta y conexión segura."""
        domain_ok = host == self.host or (
            self.subdomains and host.endswith(f".{self.host}")
        )
        prefix = self.path.rstrip("/")
        path_ok = path == self.path or path.startswith(f"{prefix}/")
        return domain_ok and path_ok and (secure or not self.secure)


def parse_netscape(text: str) -> list[Cookie]:
    """Interpreta el contenido de un cookies.txt."""
    cookies = []
    for number, line in enumerate(text.lstrip("﻿").splitlines(), start=1):
        http_only = line.startswith(_HTTP_ONLY)
        line = line.removeprefix(_HTTP_ONLY)
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 7 or not parts[0].strip("."):
            raise CookieError(f"línea {number}: formato no válido")
        domain, subdomains, path, secure, expires, name, value = parts
        try:
            until = int(float(expires or 0))
        except (ValueError, OverflowError):
            raise CookieError(f"línea {number}: caducidad no válida") from None
        cookies.append(
            Cookie(
                domain=domain,
                name=name,
                value=value,
                path=path or "/",
                secure=secure.upper() == "TRUE",
                expires=until,
                subdomains=subdomains.upper() == "TRUE",
                http_only=http_only,
            )
        )
    return cookies


def dump_netscape(cookies: Iterable[Cookie]) -> str:
    """Genera el texto de un cookies.txt."""
    lines = [_HEADER]
    for c in cookies:
        parts = [
            c.domain,
            "TRUE" if c.subdomains else "FALSE",
            c.path,
            "TRUE" if c.secure else "FALSE",
            str(c.expires),
            c.name,
            c.value,
        ]
        if any(char in part for part in parts for char in "\t\r\n"):
            raise CookieError("una cookie contiene tabuladores o saltos de línea")
        lines.append((_HTTP_ONLY if c.http_only else "") + "\t".join(parts))
    return "\n".join(lines) + "\n"


def _write_private(path: Path, text: str) -> None:
    """Escritura atómica; `mkstemp` crea el archivo solo para el usuario."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class CookieJar:
    """Jarra única para el navegador, el motor genérico y yt-dlp."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        self._cookies = {c.key: c for c in parse_netscape(text)}

    def _save(self) -> None:
        _write_private(self.path, dump_netscape(self._cookies.values()))

    def add(self, cookies: Iterable[Cookie]) -> None:
        """Añade o reemplaza; una cookie ya vencida borra la guardada."""
        with self._lock:
            now = time.time()
            updated = dict(self._cookies)
            for cookie in cookies:
                if cookie.expired(now):
                    updated.pop(cookie.key, None)
                else:
                    updated[cookie.key] = cookie
            dump_netscape(updated.values())  # valida antes de aceptar el cambio
            self._cookies = updated
            self._save()

    def import_text(self, text: str) -> None:
        """Importa un cookies.txt completo."""
        self.add(parse_netscape(text))

    def remove_domain(self, domain: str) -> None:
        """Borra un dominio y sus subdominios."""
        host = domain.lstrip(".").lower()
        with self._lock:
            self._cookies = {
                key: c
                for key, c in self._cookies.items()
                if c.host != host and not c.host.endswith(f".{host}")
            }
            self._save()

    def for_url(self, url: str) -> list[Cookie]:
        """Cookies vigentes que se enviarían a esa URL."""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        now = time.time()
        with self._lock:
            found = [
                c
                for c in self._cookies.values()
                if not c.expired(now)
                and c.matches(host, parts.path or "/", parts.scheme == "https")
            ]
        return sorted(found, key=lambda c: len(c.path), reverse=True)

    def header_for(self, url: str) -> str | None:
        """Valor de la cabecera `Cookie`, o `None` si no hay ninguna."""
        pairs = [f"{c.name}={c.value}" for c in self.for_url(url)]
        return "; ".join(pairs) or None

    def domains(self) -> list[CookieDomain]:
        """Resumen por dominio, sin valores."""
        now = time.time()
        grouped: dict[str, list[Cookie]] = {}
        with self._lock:
            for cookie in self._cookies.values():
                if not cookie.expired(now):
                    grouped.setdefault(cookie.host, []).append(cookie)
        result = []
        for host, items in sorted(grouped.items()):
            until = max((c.expires for c in items), default=0)
            expires_at = datetime.fromtimestamp(until, UTC) if until else None
            result.append(
                CookieDomain(domain=host, count=len(items), expires_at=expires_at)
            )
        return result

    @contextmanager
    def temporary_copy(self) -> Iterator[Path]:
        """Copia desechable para `--cookies`, porque yt-dlp escribe en ella."""
        with self._lock:
            text = dump_netscape(self._cookies.values())
        with tempfile.TemporaryDirectory(prefix="descargador-") as folder:
            copy = Path(folder) / "cookies.txt"
            _write_private(copy, text)
            yield copy
