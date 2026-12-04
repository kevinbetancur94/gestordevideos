"""Re-resolver una página: buscar de nuevo el manifiesto con las cookies guardadas.

Sin navegador: se pide la página con el Referer y la cookie de la captura y se
buscan en su texto las URL de manifiestos (HLS/DASH). Elige la que mejor encaja con
la caducada. Entre peticiones de resolución se pausa 1 a 3 s (antibot).
"""

import random
import re
import time
from collections.abc import Callable
from urllib.parse import urljoin, urlsplit

from core.contracts import CancelToken
from core.generic.http import Fetcher

MAX_PAGE = 3_000_000
FOUND = re.compile(r"""https?:(?:\\?/){2}[^"'\s<>\\]+?\.(?:m3u8|mpd)[^"'\s<>]*""", re.I)
RELATIVE = re.compile(r"""["']([^"'\s<>]+\.(?:m3u8|mpd)[^"'\s<>]*)["']""", re.I)


def clean(raw: str) -> str:
    return (
        raw.replace("\\/", "/")
        .replace("\\u0026", "&")
        .replace("&amp;", "&")
        .rstrip("\\")
    )


def find_manifests(text: str, base: str) -> list[str]:
    """URL de manifiestos en el texto, sin repetir y en orden de aparición."""
    found = [clean(m) for m in FOUND.findall(text)]
    found += [urljoin(base, clean(m)) for m in RELATIVE.findall(text)]
    return list(dict.fromkeys(found))


def _path(url: str) -> str:
    return urlsplit(url).path


def best_match(found: list[str], old: str) -> str | None:
    """La misma ruta, si no el mismo host y extensión, si no la única."""
    same = [u for u in found if _path(u) == _path(old)]
    if same:
        return same[0]
    host, suffix = urlsplit(old).hostname, _path(old).rsplit(".", 1)[-1].lower()
    near = [
        u
        for u in found
        if urlsplit(u).hostname == host and _path(u).lower().endswith(suffix)
    ]
    if near:
        return near[0]
    return found[0] if len(found) == 1 else None


def page_resolver(
    fetcher: Fetcher,
    page_url: str,
    old_url: str,
    cancel: CancelToken,
    sleep: Callable[[float], None] = time.sleep,
) -> Callable[[], str | None]:
    """Función sin argumentos que devuelve el manifiesto nuevo, o `None`."""

    def resolve() -> str | None:
        sleep(random.uniform(1.0, 3.0))
        body, final = fetcher.get(page_url, cancel, limit=MAX_PAGE)
        found = find_manifests(body.decode("utf-8", "replace"), final)
        return best_match(found, old_url)

    return resolve
