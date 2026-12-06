"""Videos parecidos a los últimos descargados, buscados con yt-dlp (YouTube).

Una sola ejecución de yt-dlp con una búsqueda por semilla (`ytsearchN:título`);
no descarga nada. El título de la semilla sale hacia el buscador, por eso la app
solo lo hace cuando se abre la pestaña o se pide actualizar.
"""

import json
import re
import subprocess
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from core.auth.redact import redact
from core.engine.ytdlp import default_binary

SEARCH_TIMEOUT_S = 90
QUERY_MAX = 80
_NOISE = re.compile(r"[\[(][^\])]*[\])]")  # «(Official Video)», «[4K]»…
_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class Seed:
    """Una descarga reciente a partir de la que se busca."""

    title: str
    url: str


@dataclass(frozen=True)
class Found:
    """Un video encontrado y la semilla que lo motivó."""

    title: str
    url: str
    site: str
    thumbnail: str | None
    duration_s: float | None
    reason: str


def clean_query(title: str) -> str:
    """El título sin adornos entre paréntesis ni saltos, recortado."""
    text = _SPACES.sub(" ", _NOISE.sub(" ", title)).strip()
    return (text or title.strip())[:QUERY_MAX].strip()


def normalize(url: str) -> str:
    """Clave para saber si dos URLs son el mismo video."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    if host == "youtu.be":
        return f"youtube:{parts.path.strip('/')}"
    if host.endswith("youtube.com"):
        video = parse_qs(parts.query).get("v")
        if video:
            return f"youtube:{video[0]}"
    return f"{host}{parts.path.rstrip('/')}?{parts.query}".lower()


def _thumbnail(entry: dict[str, object]) -> str | None:
    thumbs = entry.get("thumbnails")
    if isinstance(thumbs, list) and thumbs:
        last = thumbs[-1]
        if isinstance(last, dict) and isinstance(last.get("url"), str):
            return str(last["url"])
    return None


def _duration(entry: dict[str, object]) -> float | None:
    value = entry.get("duration")
    return float(value) if isinstance(value, int | float) and value > 0 else None


def parse(
    output: str, seeds: dict[str, Seed], known: set[str], per_seed: int
) -> list[Found]:
    """Resultados por semilla (clave: su consulta) sin repetidos ni ya conocidos."""
    seen = set(known)
    found: list[Found] = []
    order = list(seeds.values())
    for position, line in enumerate(line for line in output.splitlines() if line):
        try:
            data = json.loads(line)
            entries = data["entries"]
            # yt-dlp pone la consulta en `id`/`title`, pero no siempre idéntica a la
            # enviada: si no coincide, vale el orden (una línea por consulta)
            seed = seeds.get(str(data.get("id"))) or seeds.get(str(data.get("title")))
            if seed is None and len(order) > position:
                seed = order[position]
            if seed is None:
                continue
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        taken = 0
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            url, title = entry.get("url"), entry.get("title")
            if not isinstance(url, str) or not isinstance(title, str):
                continue
            key = normalize(url)
            if key in seen or title.casefold() == seed.title.casefold():
                continue
            seen.add(key)
            found.append(
                Found(
                    title=title,
                    url=url,
                    site="youtube",
                    thumbnail=_thumbnail(entry),
                    duration_s=_duration(entry),
                    reason=seed.title,
                )
            )
            taken += 1
            if taken >= per_seed:
                break
    return found


class RelatedSearch:
    """`command` permite sustituir el binario en pruebas."""

    def __init__(self, command: list[str] | None = None, proxy: str | None = None):
        self.command = command or [str(default_binary())]
        self.proxy = proxy

    def search(
        self, seeds: list[Seed], known: set[str], per_seed: int = 4
    ) -> list[Found]:
        """Vacío si no hay semillas; lanza `RuntimeError` si yt-dlp falla del todo."""
        queries = {clean_query(seed.title): seed for seed in seeds if seed.title}
        queries.pop("", None)
        if not queries:
            return []
        args = [
            *self.command,
            "--ignore-config",
            "--no-plugin-dirs",
            "--encoding",
            "utf-8",
            "--dump-single-json",
            "--flat-playlist",
            "--ignore-errors",
            "--no-warnings",
            *(["--proxy", self.proxy] if self.proxy else []),
            *(f"ytsearch{per_seed + 3}:{query}" for query in queries),
        ]
        try:
            done = subprocess.run(
                args,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=SEARCH_TIMEOUT_S,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as error:
            raise RuntimeError(type(error).__name__) from None
        found = parse(done.stdout, queries, known, per_seed)
        if not found and done.returncode:
            raise RuntimeError(redact(done.stderr.strip()[-300:]))
        return found
