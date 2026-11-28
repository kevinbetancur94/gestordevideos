"""Nombres seguros para Linux y Windows a partir de una plantilla."""

import re
import string
import sys
from pathlib import Path

from core.contracts import DuplicatePolicy

FIELDS = ("autor_o_estudio", "titulo", "id", "sitio")
UNKNOWN = "desconocido"
WINDOWS_MAX_PATH = 240
_MAX_NAME_BYTES = 255
# Hueco para lo que se añade después: ".zh-Hans-CN.vtt", ".info.json", " (99)".
_RESERVE = 24

_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]+')
_QUERY = re.compile(r"[?&][\w.~-]+=[^\s&]*")  # restos de URLs con token
_RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])$")


class NamingError(Exception):
    """Plantilla no válida o ruta imposible de acortar."""


def clean(value: str | None) -> str:
    """Un componente de ruta seguro, sin separadores ni nombres reservados."""
    text = _QUERY.sub("", value or "")
    text = _FORBIDDEN.sub(" ", text)
    text = " ".join(text.split()).strip(" .")
    if _RESERVED.match(text.split(".")[0].rstrip()):
        text = f"_{text}"
    return text or UNKNOWN


def truncate(text: str, max_bytes: int) -> str:
    """Recorta por bytes UTF-8 sin partir caracteres."""
    cut = text.encode("utf-8")[: max(max_bytes, 0)].decode("utf-8", "ignore")
    return cut.rstrip(" .")


def check_template(template: str) -> list[str]:
    """Componentes de la plantilla; rechaza rutas absolutas y `..`."""
    if re.match(r"^([\\/]|[A-Za-z]:)", template):
        raise NamingError("la plantilla no puede ser una ruta absoluta")
    parts = re.split(r"[\\/]", template)
    if any(part.strip() in ("", ".", "..") for part in parts):
        raise NamingError("la plantilla tiene componentes vacíos o '..'")
    try:
        parsed = list(string.Formatter().parse(template))
    except ValueError:
        raise NamingError("llaves sin cerrar en la plantilla") from None
    for _, field, spec, conversion in parsed:
        if field is not None and (field not in FIELDS or spec or conversion):
            raise NamingError(f"campo no admitido: {field}")
    return parts


def _units(text: str) -> int:
    """Longitud como la cuenta Windows (UTF-16)."""
    return len(text.encode("utf-16-le")) // 2


def build_stem(
    base: Path,
    template: str,
    values: dict[str, str | None],
    windows: bool = sys.platform == "win32",
) -> Path:
    """Ruta sin extensión dentro de `base`, ya recortada."""
    parts = check_template(template)
    cleaned = {name: clean(values.get(name)) for name in FIELDS}
    cleaned["id"] = truncate(cleaned["id"], 60)
    limits = {"titulo": 200, "autor_o_estudio": 100, "sitio": 60}

    while True:
        short = dict(cleaned)
        for name, limit in limits.items():
            short[name] = truncate(cleaned[name], limit) or "_"
        names = [clean(part.format(**short)) for part in parts]
        path = base.joinpath(*names)
        room = _MAX_NAME_BYTES - _RESERVE
        too_long_name = any(len(name.encode("utf-8")) > room for name in names)
        too_long_path = windows and _units(str(path)) + _RESERVE > WINDOWS_MAX_PATH
        if not (too_long_name or too_long_path):
            return path
        # Se acorta primero el título y luego el autor; el ID se conserva.
        for name, floor in (("titulo", 12), ("autor_o_estudio", 8), ("sitio", 8)):
            if limits[name] > floor:
                limits[name] = max(floor, limits[name] - 8)
                break
        else:
            raise NamingError("la carpeta de destino es demasiado larga")


def with_suffix(stem: Path, suffix: str) -> Path:
    """Añade la extensión sin comerse los puntos del título."""
    return stem.with_name(stem.name + suffix)


def resolve_duplicate(stem: Path, suffix: str, policy: DuplicatePolicy) -> Path | None:
    """Ruta base a usar si ya existe el archivo; `None` significa saltar."""
    if not with_suffix(stem, suffix).exists():
        return stem
    if policy is DuplicatePolicy.OVERWRITE:
        return stem
    if policy is DuplicatePolicy.SKIP:
        return None
    for number in range(2, 100):
        candidate = stem.with_name(f"{stem.name} ({number})")
        if not with_suffix(candidate, suffix).exists():
            return candidate
    raise NamingError("demasiados archivos con el mismo nombre")
