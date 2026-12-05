"""Etiquetas de la Biblioteca: `etiquetas.json` (id de descarga → etiquetas)."""

import json
import os
import re
import threading
from pathlib import Path

MAX_TAGS = 8
MAX_LEN = 24
_SPACES = re.compile(r"\s+")


def clean(tags: list[str]) -> list[str]:
    """En minúscula, sin espacios de más, sin repetir, con límites de tamaño."""
    seen: dict[str, None] = {}
    for raw in tags:
        tag = _SPACES.sub(" ", raw.strip().lstrip("#")).casefold()[:MAX_LEN].strip()
        if tag:
            seen[tag] = None
    return list(seen)[:MAX_TAGS]


class TagStore:
    """Un archivo pequeño; si está dañado se trata como vacío."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _read(self) -> dict[str, list[str]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {
            str(k): clean([t for t in v if isinstance(t, str)])
            for k, v in data.items()
            if isinstance(v, list)
        }

    def all(self) -> dict[str, list[str]]:
        with self._lock:
            return self._read()

    def set(self, job_id: str, tags: list[str]) -> list[str]:
        """Guarda (o quita, si queda vacío) las etiquetas y devuelve las limpias."""
        cleaned = clean(tags)
        with self._lock:
            data = self._read()
            if cleaned:
                data[job_id] = cleaned
            else:
                data.pop(job_id, None)
            self._write(data)
        return cleaned

    def forget(self, job_id: str) -> None:
        self.set(job_id, [])

    def _write(self, data: dict[str, list[str]]) -> None:
        temp = self.path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self.path)
        except OSError:
            pass  # sin etiquetas guardadas, solo se pierde esa edición
