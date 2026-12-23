"""Textos del inicio «Para ti» que dependen de la hora o de los datos (sin widgets)."""

import os
import re
from pathlib import Path

import strings
from core.api_schema import Download, Source, SourceCheck, WeeklySummary
from core.suggest.sources import valid

_NOISE = frozenset(
    (
        "de",
        "del",
        "la",
        "las",
        "el",
        "los",
        "un",
        "una",
        "con",
        "por",
        "para",
        "en",
        "que",
        "the",
        "and",
        "for",
        "with",
        "from",
        "this",
        "that",
        "your",
        "official",
        "video",
        "music",
        "audio",
        "lyric",
        "lyrics",
        "trailer",
        "hd",
        "full",
        "4k",
        "1080p",
        "720p",
        "480p",
        "uhd",
        "free",
        "new",
    )
)
_WORD = re.compile(r"[^\W_]{3,}", re.UNICODE)


def query_from_title(title: str) -> str:
    """Saca hasta 4 palabras útiles de un título para buscar «Más parecidos»."""
    words = []
    for raw in _WORD.findall(title):
        low = raw.casefold()
        if low in _NOISE or raw.isdigit() or low in words:
            continue
        words.append(low)
        if len(words) == 4:
            break
    return " ".join(words) or " ".join(title.split()[:4])[:100]


def greeting(hour: int, spicy: bool = False) -> str:
    if hour < 6:
        return strings.UI_SPICY_GREET_NIGHT if spicy else strings.UI_HOME_GREET_NIGHT
    if hour < 12:
        return (
            strings.UI_SPICY_GREET_MORNING if spicy else strings.UI_HOME_GREET_MORNING
        )
    if hour < 19:
        return (
            strings.UI_SPICY_GREET_AFTERNOON
            if spicy
            else strings.UI_HOME_GREET_AFTERNOON
        )
    return strings.UI_SPICY_GREET_EVENING if spicy else strings.UI_HOME_GREET_EVENING


def week_line(summary: WeeklySummary) -> str | None:
    """`None` si esta semana no hay nada que decir."""
    names = [strings.UI_TASTE_LABELS.get(t.tag, t.tag).lower() for t in summary.top]
    return strings.UI_HOME_WEEK.format(tags=" · ".join(names)) if names else None


def format_sources(items: list[Source]) -> str:
    """Una fuente por línea; las desactivadas llevan `#` delante."""
    return "\n".join(
        f"{'' if s.enabled else '# '}{s.name} | {s.template}"
        f"{' | ' + strings.UI_SRC_ADULT_FLAG if s.adult else ''}"
        for s in items
    )


def parse_sources(text: str) -> list[Source]:
    """Líneas `Nombre | dirección [| +18]` (o solo la dirección); lo inválido, no."""
    found: list[Source] = []
    for raw in text.splitlines():
        line = raw.strip()
        enabled = not line.startswith("#")
        line = line.lstrip("#").strip()
        parts = [part.strip() for part in line.split("|")]
        name, template = ("", parts[0]) if len(parts) == 1 else (parts[0], parts[1])
        adult = any(flag.replace(" ", "").lower() in ADULT_FLAGS for flag in parts[2:])
        if valid(template):
            found.append(
                Source(name=name, template=template, enabled=enabled, adult=adult)
            )
    return found


def format_report(items: list[SourceCheck]) -> str:
    """Una línea por fuente: las que sirven primero, con cuántos videos trajeron."""
    ordered = sorted(items, key=lambda c: (c.status != "ok", -c.count, c.name.lower()))
    lines = [
        strings.UI_SRC_REPORT_OK.format(name=c.name, count=c.count)
        if c.status == "ok"
        else strings.UI_SRC_REPORT_BAD.format(name=c.name, detail=c.detail or "")
        for c in ordered
    ]
    return "\n".join(lines)


ADULT_FLAGS = frozenset(("+18", "18+", "adulto", "adultos"))
VIDEO_EXT = frozenset(
    (".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi", ".ts", ".flv", ".wmv", ".mpg")
)
SCAN_MAX = 20_000  # archivos revisados como mucho: una carpeta enorme no cuelga la app


def videos_in(folder: str) -> list[Path]:
    """Los videos de la carpeta de descargas, incluidas sus subcarpetas.

    Salta las carpetas ocultas (`.parciales` guarda lo que aún se descarga) y los
    archivos de fragmentos; si la carpeta no existe devuelve una lista vacía.
    """
    found: list[Path] = []
    seen = 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            seen += 1
            if seen > SCAN_MAX:
                return found
            if Path(name).suffix.lower() in VIDEO_EXT and not name.startswith("."):
                found.append(Path(root) / name)
    return found


def relocate(items: list[Download], folder: str) -> list[Download]:
    """Encuentra en la carpeta actual los archivos que ya no están donde se guardaron.

    Pasa al cambiar la carpeta de descargas: las rutas del historial quedan viejas,
    pero si el archivo se movió con el mismo nombre se enlaza de nuevo. Los que no
    aparecen se dejan tal cual (se verán como «el archivo ya no está»).
    """
    lost = [d for d in items if d.path and not Path(d.path).is_file()]
    if not lost or not folder:
        return items
    names: dict[str, str] = {}
    seen = 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            seen += 1
            if seen > SCAN_MAX:
                break
            names.setdefault(name.casefold(), str(Path(root) / name))
    fixed = []
    for d in items:
        found = (
            names.get(Path(d.path).name.casefold()) if d in lost and d.path else None
        )
        fixed.append(d.model_copy(update={"path": found}) if found else d)
    return fixed
