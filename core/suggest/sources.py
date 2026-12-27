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
CHECK_WORD = "amateur"  # palabra de prueba para fuentes +18
CHECK_WORD_GENERAL = "love"  # palabra de prueba para fuentes generales
DIAGNOSTIC_DIR = "fuentes-diagnostico"  # páginas que no se entendieron
MAX_SAVED_CHARS = 600_000
TINY_PAGE_BYTES = 2000  # menos que esto no es una página de resultados
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_CLOCK = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b")
_VIDEOISH = re.compile(r"video|watch|/v/|/out/n/|viewkey|\d{4,}", re.IGNORECASE)
_NOT_VIDEO = re.compile(
    r"/categor(?:y|ies)/|/video\?c=|/tags?/|/channels?/|/pornstars?/|/gif/",
    re.IGNORECASE,
)
_PLACEHOLDER = re.compile(r"blank\.|spacer\.|pixel\.|transparent|1x1", re.IGNORECASE)
_SPACES = re.compile(r"\s+")
_BG_URL = re.compile(
    r"background-image\s*:\s*url\(\s*['\"]?([^'\"\)\s]+)['\"]?\s*\)", re.IGNORECASE
)
_BG_ATTRS = ("data-setbg", "data-bg", "data-background", "data-poster")
# Trozos del dominio que delatan un sitio +18. Solo sirven para marcar de más: una
# fuente marcada por error se salta en los ánimos generales, nunca al revés.
ADULT_HOSTS = (
    "porn",
    "xxx",
    "xvideos",
    "xnxx",
    "xhamster",
    "redtube",
    "youporn",
    "tube8",
    "eporner",
    "tnaflix",
    "spankbang",
    "txxx",
    "hclips",
    "drtuber",
    "beeg",
    "nuvid",
    "empflix",
    "sunporno",
    "fuqer",
    "perfectgirls",
    "motherless",
    "sexvid",
    "letsjerk",
    "fpo.",
)

# Fuentes verificadas que se precargan en una instalación nueva de la app.
DEFAULT_SOURCES: tuple[tuple[str, str, bool], ...] = (
    ("MyAnimeList", "https://myanimelist.net/anime.php?q={q}", False),
    ("Bilibili", "https://www.bilibili.tv/en/search-result?q={q}", False),
    ("XVideos", "https://www.xvideos.com/?k={q}", True),
    ("XNXX", "https://www.xnxx.com/search/{q}", True),
    ("Pornhub", "https://www.pornhub.com/video/search?search={q}", True),
    ("Eporner", "https://www.eporner.com/search/{q}/", True),
    ("YouPorn", "https://www.youporn.com/search/?query={q}", True),
    ("TNAFlix", "https://www.tnaflix.com/search.php?what={q}", True),
    ("Nuvid", "https://www.nuvid.com/search/videos/{q}", True),
    ("PornTrex", "https://www.porntrex.com/search/{q}/", True),
    ("FPO", "https://www.fpo.xxx/search/{q}/", True),
    ("PornOne", "https://pornone.com/search?q={q}", True),
    ("4Tube", "https://www.4tube.com/search?q={q}", True),
    ("FamilyPornTV", "https://familyporn.tv/search/{q}/", True),
    ("TabooDude", "https://taboodude.com/?s={q}", True),
)


def seed_defaults(path: Path) -> bool:
    """Si aún no existe `fuentes.json`, crea la lista inicial verificada."""
    if path.exists():
        return False
    items = [
        Source(name=name, template=template, adult=adult, enabled=True)
        for name, template, adult in DEFAULT_SOURCES
    ]
    SourceStore(path).write(items)
    return True


def valid(template: str) -> bool:
    parts = urlsplit(template)
    return (
        parts.scheme in ("http", "https") and bool(parts.hostname) and "{q}" in template
    )


def looks_adult(template: str) -> bool:
    """Si el dominio de la plantilla es de un sitio +18 conocido."""
    host = (urlsplit(template).hostname or "").lower()
    return any(word in host for word in ADULT_HOSTS)


def search_url(template: str, query: str) -> str:
    return template.replace("{q}", quote_plus(query))


def check_word(source: Source) -> str:
    """Palabra de prueba acorde al tipo de fuente."""
    return CHECK_WORD if source.adult else CHECK_WORD_GENERAL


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
            if isinstance(entry, dict) and "adult" not in entry:
                source.adult = looks_adult(source.template)  # archivo anterior
            if valid(source.template):
                found.append(source)
        return found[:MAX_SOURCES]

    def write(self, items: list[Source]) -> list[Source]:
        clean = [
            Source(
                name=s.name.strip() or urlsplit(s.template).hostname or "?",
                template=s.template.strip(),
                enabled=s.enabled,
                adult=s.adult or looks_adult(s.template.strip()),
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
    """Todos los enlaces con su título, texto y miniatura (si traen imagen).

    En muchos sitios la imagen y el título son dos enlaces al mismo video; se unen
    después, por dirección.
    """

    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.anchors: list[
            tuple[str, str, str, str]
        ] = []  # href, título, texto, imagen
        self.scripts: list[str] = []
        self.title = ""
        self._href: str | None = None
        self._label = ""
        self._text: list[str] = []
        self._thumb = ""
        self._alt = ""
        self._in: str | None = None
        self._script: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "a" and a.get("href"):
            self._href, self._label = a["href"], a.get("title", "")
            self._text, self._thumb, self._alt = [], "", ""
        elif tag == "img" and self._href is not None:
            candidates = (
                a.get("data-src", ""),
                a.get("data-original", ""),
                a.get("data-mediumthumb", ""),
                a.get("data-thumb", ""),
                a.get("data-image", ""),
                a.get("src", ""),
            )
            src = next(
                (
                    c
                    for c in candidates
                    if c and not c.startswith("data:") and not _PLACEHOLDER.search(c)
                ),
                "",
            )
            if src:
                self._thumb = urljoin(self.base, src)
            elif a.get("data-srcset") or a.get("srcset"):
                first = (a.get("data-srcset") or a["srcset"]).split(",")[0].split()[0]
                if first and not first.startswith("data:"):
                    self._thumb = urljoin(self.base, first)
            self._alt = a.get("alt") or a.get("title") or ""
        elif tag == "script" and "ld+json" in a.get("type", "").lower():
            self._in, self._script = "script", []
        elif tag == "title":
            self._in = "title"
        elif self._href is not None and not self._thumb:
            bg = next((a[k] for k in _BG_ATTRS if a.get(k)), "")
            if not bg and a.get("style"):
                match = _BG_URL.search(a["style"])
                bg = match.group(1) if match else ""
            if bg and not bg.startswith("data:"):
                self._thumb = urljoin(self.base, bg)

    def handle_data(self, data: str) -> None:
        if self._in == "script":
            self._script.append(data)
        elif self._in == "title":
            self.title += data
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in == "script":
            self.scripts.append("".join(self._script))
            self._in = None
        elif tag == "title":
            self._in = None
        if tag != "a" or self._href is None:
            return
        text = _SPACES.sub(" ", " ".join(self._text)).strip()
        self.anchors.append((self._href, self._label or self._alt, text, self._thumb))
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


_ONLY_CLOCK = re.compile(r"^\s*\d{1,2}:\d{2}(?::\d{2})?\s*$")
_ISO = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$")
_GATES = re.compile(
    r"just a moment|attention required|captcha|verify|robot|access denied|"
    r"age verification|verificaci",
    re.IGNORECASE,
)


def page_title(html: str) -> str:
    """El `<title>` de la página (vacío si no tiene): dice si es un muro anti-robots."""
    parser = _Links("")
    parser.feed(html)
    return _SPACES.sub(" ", parser.title).strip()[:80]


def page_stats(html: str, page_url: str) -> tuple[int, int]:
    """Cuántos enlaces tiene la página y cuántos con imagen."""
    parser = _Links(page_url)
    parser.feed(html)
    return len(parser.anchors), sum(1 for a in parser.anchors if a[3])


def looks_gated(html: str) -> bool:
    """El título de la página parece una comprobación anti-robots o de edad."""
    return bool(_GATES.search(page_title(html)))


def _iso_seconds(text: str) -> float | None:
    found = _ISO.match(text.strip())
    if not found or not any(found.groups()):
        return None
    hours, minutes, seconds = found.groups()
    return int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(seconds or 0)


def _ld_videos(node: object) -> list[dict[str, object]]:
    """Objetos `VideoObject` de un JSON-LD, estén donde estén."""
    if isinstance(node, list):
        return [v for item in node for v in _ld_videos(item)]
    if not isinstance(node, dict):
        return []
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    own = [node] if "VideoObject" in kinds else []
    return own + [v for value in node.values() for v in _ld_videos(value)]


def _ld_cards(scripts: list[str], page_url: str) -> list[tuple[str, str, str, str]]:
    cards: list[tuple[str, str, str, str]] = []
    for raw in scripts:
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        for video in _ld_videos(data):
            name = str(video.get("name") or "").strip()
            link = video.get("url") or video.get("contentUrl") or video.get("embedUrl")
            thumb = video.get("thumbnailUrl")
            if isinstance(thumb, list):
                thumb = thumb[0] if thumb else ""
            if not (
                name and isinstance(link, str) and isinstance(thumb, str) and thumb
            ):
                continue
            length = _iso_seconds(str(video.get("duration") or ""))
            clock = f"{int(length) // 60}:{int(length) % 60:02d}" if length else ""
            cards.append(
                (urljoin(page_url, link), name, clock, urljoin(page_url, thumb))
            )
    return cards


def extract(
    html: str, page_url: str, reason: str, limit: int = PER_PAGE
) -> list[Found]:
    """Videos de una página de resultados; vacío si no se reconoce ninguno."""
    parser = _Links(page_url)
    parser.feed(html)
    here = _host(page_url)
    groups: dict[str, dict[str, object]] = {}
    for href, label, text, thumb in parser.anchors:
        url = urljoin(page_url, href)
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or _host(url) != here
            or parts.path in ("", "/")
        ):
            continue
        group = groups.setdefault(url, {"label": "", "texts": [], "thumb": ""})
        if not group["label"] and label.strip() and not _ONLY_CLOCK.match(label):
            group["label"] = label.strip()
        group["thumb"] = group["thumb"] or thumb
        cast_texts: list[str] = group["texts"]  # type: ignore[assignment]
        cast_texts.append(text)
    cards: list[tuple[str, str, str, str]] = []
    for url, group in groups.items():
        texts: list[str] = group["texts"]  # type: ignore[assignment]
        title = str(group["label"]) or max(
            (t for t in texts if t and not _ONLY_CLOCK.match(t)), key=len, default=""
        )
        if group["thumb"] and title.strip():
            cards.append((url, title.strip(), " ".join(texts), str(group["thumb"])))
    if not cards:
        cards = [c for c in _ld_cards(parser.scripts, page_url) if _host(c[0]) == here]
    likely = [
        c
        for c in cards
        if (tail := urlsplit(c[0]).path + "?" + urlsplit(c[0]).query)
        and _VIDEOISH.search(tail)
        and not _NOT_VIDEO.search(tail)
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
