"""Resuelve publicaciones de Threads (`threads.com` / `threads.net`) a su MP4.

`yt-dlp` aún no incluye extractor oficial para Threads, pero la página pública
embebe `video_versions` (con el enlace directo `.mp4`), `og:title` y `og:image`.
"""

import html as html_lib
import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_VIDEO_VERSIONS = re.compile(r'"video_versions"\s*:\s*(\[[^\]]+\])')
_OG_TITLE = re.compile(
    r'property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', re.IGNORECASE
)
_OG_IMAGE = re.compile(
    r'property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', re.IGNORECASE
)


@dataclass(frozen=True)
class ThreadsVideo:
    mp4_url: str
    title: str
    thumbnail: str | None


def is_threads(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in ("threads.com", "threads.net") or host.endswith(
        (".threads.com", ".threads.net")
    )


def parse_html(page: str) -> ThreadsVideo | None:
    """Extrae el primer `.mp4` de `video_versions` junto con título y miniatura."""
    mp4_url: str | None = None
    for raw in _VIDEO_VERSIONS.findall(page):
        try:
            items = json.loads(raw)
        except ValueError:
            continue
        if isinstance(items, list):
            for entry in items:
                if isinstance(entry, dict) and isinstance(entry.get("url"), str):
                    candidate = entry["url"]
                    if candidate.startswith(("http://", "https://")):
                        mp4_url = candidate
                        break
        if mp4_url:
            break
    if not mp4_url:
        return None
    t_match = _OG_TITLE.search(page)
    i_match = _OG_IMAGE.search(page)
    title = (
        " ".join(html_lib.unescape(t_match.group(1)).split())[:160]
        if t_match
        else "Video de Threads"
    )
    thumb = html_lib.unescape(i_match.group(1).strip()) if i_match else None
    return ThreadsVideo(mp4_url=mp4_url, title=title, thumbnail=thumb)


def resolve(url: str, proxy: str | None = None) -> ThreadsVideo | None:
    """Descarga el HTML de Threads y extrae el video directo."""
    headers = {
        "User-Agent": _UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        "Sec-Fetch-Mode": "navigate",
    }
    try:
        with httpx.Client(
            proxy=proxy, follow_redirects=True, timeout=15.0, trust_env=False
        ) as client:
            resp = client.get(url, headers=headers)
            if resp.status_code != 200:
                return None
            return parse_html(resp.text)
    except httpx.HTTPError:
        return None
