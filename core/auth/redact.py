"""Oculta cookies, tokens y credenciales antes de escribir logs.

Prefiere ocultar de más. No detecta tokens incrustados en la ruta de una URL.
"""

import re

MASK = "***"

# Cabeceras sensibles: se oculta el resto de la línea.
_HEADERS = re.compile(
    r"(?i)\b((?:set-)?cookie|(?:proxy-)?authorization|x-auth-token)"
    r"([\"']?\s*[:=][ \t]*)[^\r\n]+"
)
# usuario:contraseña@ en cualquier URL, incluidos proxies.
_USERINFO = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s\"'?#]+@")
# Valor de cualquier parámetro de query: los tokens usan nombres arbitrarios.
_QUERY = re.compile(r"([?&;][^=&;?#\s\"'/]+=)[^&;#\s\"'<>]+")
# Asignaciones sueltas fuera de una URL.
_LOOSE = re.compile(
    r"(?i)\b((?:access_|refresh_)?token|password|passwd|secret|signature)"
    r"(\s*=\s*)[^&;\s\"']+"
)


def redact(text: str) -> str:
    """Devuelve el texto con los datos sensibles sustituidos por `***`."""
    text = _HEADERS.sub(rf"\1\2{MASK}", text)
    text = _USERINFO.sub(rf"\1{MASK}@", text)
    text = _QUERY.sub(rf"\1{MASK}", text)
    return _LOOSE.sub(rf"\1\2{MASK}", text)
