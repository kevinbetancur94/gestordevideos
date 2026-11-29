"""Mueve el resultado a su nombre final y escribe el `.info.json`."""

import json
import re
import shutil
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from core.auth.cookies import Cookie
from core.auth.redact import redact
from core.contracts import MediaInfo
from core.metadata.naming import with_suffix

_MEDIA = (".m3u8", ".mpd", ".mp4", ".webm", ".m4a", ".mp3", ".ts", ".mov", ".mkv")
_SECRET_PARAM = re.compile(
    r"(?i)([?&](?:[\w-]*(?:token|sig|signature|auth|secret|key|session)|hdnea|hdnts"
    r"|policy|key-pair-id|expires?|exp|e)=)[^&#]+"
)


def public_url(url: str) -> str:
    """URL apta para guardar junto al video.

    En una página se conservan los parámetros que identifican el contenido; en
    un manifiesto o archivo de medios se ocultan todos.
    """
    if urlsplit(url).path.lower().endswith(_MEDIA):
        return redact(url)
    url = re.sub(r"(//)[^/@?#]+@", r"\1", url)
    return _SECRET_PARAM.sub(r"\1***", url)


def companion_files(main_path: str | None) -> list[Path]:
    """El archivo final y sus acompañantes; nada con otro nombre."""
    if not main_path:
        return []
    main = Path(main_path)
    stem = main.name.removesuffix(main.suffix)
    pattern = re.compile(re.escape(stem) + r"(\.[\w-]+)?\.(vtt|srt|ass|lrc)")
    found = [main] if main.is_file() else []
    if main.parent.is_dir():
        found += [
            path
            for path in main.parent.iterdir()
            if path.name == f"{stem}.info.json" or pattern.fullmatch(path.name)
        ]
    return found


def place_files(files: Iterable[Path], stem: Path) -> list[Path]:
    """Renombra `media.*` como `stem.*`, conservando idioma y extensión."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    placed = []
    for source in files:
        suffix = source.name.removeprefix("media")
        if suffix == source.name or not suffix.startswith("."):
            raise ValueError(f"archivo inesperado: {source.name}")
        target = with_suffix(stem, suffix)
        # Si cambia de disco se copia a `.part` y se renombra: nunca queda a medias
        # con el nombre definitivo.
        partial = with_suffix(target, ".part")
        shutil.move(source, partial)
        partial.replace(target)
        placed.append(target)
    return placed


def write_info(
    stem: Path,
    info: MediaInfo,
    cookies: Iterable[Cookie] = (),
    resolution: str | None = None,
) -> Path:
    """Escribe `stem.info.json`. De las cookies solo dominios y nombres."""
    used: dict[str, list[str]] = {}
    for cookie in cookies:
        used.setdefault(cookie.host, []).append(cookie.name)
    data = {
        "url": public_url(info.url),
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "site": urlsplit(info.url).hostname,
        "extractor": info.extractor,
        "id": info.media_id,
        "title": info.title,
        "uploader": info.uploader,
        "duration_s": info.duration_s,
        "resolution": resolution,
        "cookies_used": {host: sorted(names) for host, names in sorted(used.items())},
    }
    target = with_suffix(stem, ".info.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = with_suffix(target, ".part")
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    partial.replace(target)
    return target
