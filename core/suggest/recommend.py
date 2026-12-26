"""Recomendaciones del PC principal a los demás, por la carpeta sincronizada.

Un solo escritor (el principal) y un solo archivo, `recomendaciones.json`, así
Syncthing, OneDrive o Drive no generan conflictos. Se conservan las `MAX` últimas;
al añadir una más, la más antigua se retira. Los demás PCs solo leen.
"""

import json
import os
import threading
from pathlib import Path

from pydantic import ValidationError

from core.api_schema import Recommendation
from core.suggest.related import normalize

FILE = "recomendaciones.json"
MAX = 200
_LOCK = threading.Lock()


class RecommendStore:
    def __init__(self, folder: Path) -> None:
        self.path = folder / FILE

    def read(self) -> list[Recommendation]:
        """Vacío si falta o está dañado; ignora entradas ilegibles."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        raw = data.get("items") if isinstance(data, dict) else None
        found: list[Recommendation] = []
        for entry in raw if isinstance(raw, list) else []:
            try:
                found.append(Recommendation.model_validate(entry))
            except ValidationError:
                continue
        return found[-MAX:]

    def add(self, item: Recommendation) -> list[Recommendation]:
        """Al final; la misma URL se reemplaza y, pasado el máximo, cae la más vieja."""
        with _LOCK:
            key = normalize(item.url)
            kept = [r for r in self.read() if normalize(r.url) != key]
            items = [*kept, item][-MAX:]
            self._write(items)
            return items

    def remove(self, id: str) -> list[Recommendation]:
        """Retira una recomendación por su id (solo la escribe el PC principal)."""
        with _LOCK:
            items = [r for r in self.read() if r.id != id]
            self._write(items)
            return items

    def _write(self, items: list[Recommendation]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = {"v": 1, "items": [r.model_dump(mode="json") for r in items]}
        temp = self.path.with_name(FILE + ".tmp")
        temp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self.path)
