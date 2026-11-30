"""Detección de URLs en texto pegado, arrastrado o leído de un .txt."""

import re
from pathlib import Path
from urllib.parse import urlsplit

URL = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
TRAILING = ".,;:!?)]}"
MAX_FILE_BYTES = 1_000_000


def extract_urls(text: str) -> list[str]:
    """URLs http(s) del texto, en orden y sin repetir."""
    found: dict[str, None] = {}
    for match in URL.finditer(text):
        found[match.group().rstrip(TRAILING)] = None
    return [url for url in found if is_valid_url(url)]


def is_valid_url(text: str) -> bool:
    """http o https, con host y sin espacios."""
    if not text or any(c.isspace() for c in text):
        return False
    try:
        parts = urlsplit(text)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:  # p. ej. «http://[» a medio escribir
        return False


def looks_valid(text: str) -> bool:
    """Vacío vale (no hay nada que marcar); si no, todo trozo debe ser una URL."""
    return all(is_valid_url(token) for token in text.split())


def read_urls_file(path: str) -> list[str]:
    """URLs de un .txt; un archivo enorme o ilegible no aporta ninguna."""
    try:
        file = Path(path)
        if file.stat().st_size > MAX_FILE_BYTES:
            return []
        return extract_urls(file.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return []
