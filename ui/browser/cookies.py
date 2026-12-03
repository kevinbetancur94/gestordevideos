"""Espejo de las cookies del navegador embebido.

`QWebEngineCookieStore` avisa de cada cambio pero no se puede consultar de forma
síncrona; el espejo las guarda para (a) poner la cabecera `Cookie` a cada
candidato y (b) exportarlas como cookies.txt a la jarra compartida.
"""

from datetime import UTC, datetime
from urllib.parse import urlsplit

from PySide6.QtNetwork import QNetworkCookie

Key = tuple[str, str, str]  # dominio, ruta, nombre


def _key(cookie: QNetworkCookie) -> Key:
    return cookie.domain(), cookie.path(), bytes(cookie.name().data()).decode()


def _expiry(cookie: QNetworkCookie) -> int:
    if cookie.isSessionCookie():
        return 0
    return int(cookie.expirationDate().toSecsSinceEpoch())


class CookieMirror:
    """Cookies vistas, con su cabecera y su exportación."""

    def __init__(self) -> None:
        self._items: dict[Key, QNetworkCookie] = {}

    def __len__(self) -> int:
        return len(self._items)

    def add(self, cookie: QNetworkCookie) -> None:
        self._items[_key(cookie)] = QNetworkCookie(cookie)

    def remove(self, cookie: QNetworkCookie) -> None:
        self._items.pop(_key(cookie), None)

    def header_for(self, url: str, now: datetime | None = None) -> str | None:
        """`a=1; b=2` con lo que el navegador enviaría a esa URL."""
        parts = urlsplit(url)
        host, path = (parts.hostname or "").lower(), parts.path or "/"
        moment = now or datetime.now(UTC)
        pairs = []
        for cookie in self._items.values():
            expiry = _expiry(cookie)
            if expiry and expiry <= moment.timestamp():
                continue
            if cookie.isSecure() and parts.scheme != "https":
                continue
            domain = cookie.domain().lower()
            bare = domain.lstrip(".")
            if host != bare and not (
                domain.startswith(".") and host.endswith("." + bare)
            ):
                continue
            if not path.startswith(cookie.path() or "/"):
                continue
            name = bytes(cookie.name().data()).decode()
            pairs.append(f"{name}={bytes(cookie.value().data()).decode()}")
        return "; ".join(pairs) or None

    def netscape(self) -> str:
        """Formato cookies.txt (el que importa la API)."""
        lines = ["# Netscape HTTP Cookie File"]
        for cookie in self._items.values():
            domain = cookie.domain()
            fields = (
                domain,
                "TRUE" if domain.startswith(".") else "FALSE",
                cookie.path() or "/",
                "TRUE" if cookie.isSecure() else "FALSE",
                str(_expiry(cookie)),
                bytes(cookie.name().data()).decode(),
                bytes(cookie.value().data()).decode(),
            )
            lines.append("\t".join(fields))
        return "\n".join(lines) + "\n"
