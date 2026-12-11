"""Fuentes de búsqueda que configura la persona: se pide la página de resultados de
un sitio y se sacan los videos que enlaza (título, miniatura, duración).

Es una heurística sobre HTML: sirve a muchos sitios, pero uno con un diseño muy
particular, un captcha o inicio de sesión puede dar menos o ningún resultado.
"""

import json
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlsplit

from pydantic import ValidationError

from core.api_schema import Source
from core.suggest.related import Found, normalize

FILE = "fuentes.json"
MAX_SOURCES = 40
MAX_PAGE_BYTES = 3_000_000
PER_PAGE = 6
CHECK_WORD = "amateur"  # palabra de prueba: casi todo sitio tiene resultados
TINY_PAGE_BYTES = 2000  # menos que esto no es una página de resultados
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_CLOCK = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b")
_VIDEOISH = re.compile(r"video|watch|/v/|/out/n/|viewkey|\d{4,}", re.IGNORECASE)
_SPACES = re.compile(r"\s+")


def valid(template: str) -> bool:
    parts = urlsplit(template)
    return (
        parts.scheme in ("http", "https") and bool(parts.hostname) and "{q}" in template
    )


def search_url(template: str, query: str) -> str:
    return template.replace("{q}", quote_plus(query))


class SourceStore:
    """Un archivo local; lo dañado o inválido se ignora."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> list[Source]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        raw = data.get("items") if isinstance(data, dict) else None
        found: list[Source] = []
        for entry in raw if isinstance(raw, list) else []:
            try:
                source = Source.model_validate(entry)
            except ValidationError:
                continue
            if valid(source.template):
                found.append(source)
        return found[:MAX_SOURCES]

    def write(self, items: list[Source]) -> list[Source]:
        clean = [
            Source(
                name=s.name.strip() or urlsplit(s.template).hostname or "?",
                template=s.template.strip(),
                enabled=s.enabled,
            )
            for s in items
            if valid(s.template.strip())
        ][:MAX_SOURCES]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(FILE + ".tmp")
        body = {"items": [s.model_dump() for s in clean]}
        temp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self.path)
        return clean


class _Links(HTMLParser):
    """Enlaces que contienen una imagen: así suelen ser las tarjetas de video."""

    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.cards: list[tuple[str, str, str, str]] = []
        self._href: str | None = None
        self._label = ""
        self._text: list[str] = []
        self._thumb: str | None = None
        self._alt = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "a" and a.get("href"):
            self._href, self._label = a["href"], a.get("title", "")
            self._text, self._thumb, self._alt = [], None, ""
        elif tag == "img" and self._href is not None:
            src = a.get("data-src") or a.get("data-original") or a.get("src", "")
            if src and not src.startswith("data:"):
                self._thumb = urljoin(self.base, src)
            elif a.get("data-mediumthumb") or a.get("data-thumb"):
                self._thumb = urljoin(
                    self.base, a.get("data-mediumthumb") or a["data-thumb"]
                )
            self._alt = a.get("alt") or a.get("title") or ""

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != "a" or self._href is None:
            return
        text = _SPACES.sub(" ", " ".join(self._text)).strip()
        if self._thumb:
            self.cards.append(
                (self._href, self._label or self._alt or text, text, self._thumb)
            )
        self._href = None


def _seconds(text: str) -> float | None:
    found = _CLOCK.search(text)
    if not found:
        return None
    first, second, third = found.groups()
    if third is None:
        return int(first) * 60 + int(second)
    return int(first) * 3600 + int(second) * 60 + int(third)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def extract(
    html: str, page_url: str, reason: str, limit: int = PER_PAGE
) -> list[Found]:
    """Videos de una página de resultados; vacío si no se reconoce ninguno."""
    parser = _Links(page_url)
    parser.feed(html)
    here = _host(page_url)
    cards: list[tuple[str, str, str, str]] = []
    for href, label, text, thumb in parser.cards:
        url = urljoin(page_url, href)
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or _host(url) != here
            or parts.path in ("", "/")
            or not label.strip()
        ):
            continue
        cards.append((url, label.strip(), text, thumb))
    likely = [
        c
        for c in cards
        if _VIDEOISH.search(urlsplit(c[0]).path + "?" + urlsplit(c[0]).query)
    ]
    chosen = likely or cards
    found: list[Found] = []
    seen: set[str] = set()
    for url, label, text, thumb in chosen:
        key = normalize(url)
        if key in seen:
            continue
        seen.add(key)
        found.append(
            Found(
                title=label[:200],
                url=url,
                site=here,
                thumbnail=thumb,
                duration_s=_seconds(text),
                reason=reason,
            )
        )
        if len(found) >= limit:
            break
    return found
