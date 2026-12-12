"""Recomendaciones que esta persona eliminó, solo en este PC.

El archivo compartido `recomendaciones.json` lo escribe únicamente el PC principal,
así que quien recibe no puede borrar de él: anota aquí el enlace y deja de verlo. No
cuenta como «no me prendió»: no cambia los gustos ni las búsquedas.
"""

import json
import os
from pathlib import Path

from core.suggest.related import normalize

FILE = "descartadas.json"
MAX = 300


class DismissStore:
    def __init__(self, folder: Path) -> None:
        self.path = folder / FILE

    def urls(self) -> set[str]:
        """Enlaces ya normalizados; vacío si falta o está dañado."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        raw = data.get("urls") if isinstance(data, dict) else None
        return (
            {u for u in raw if isinstance(u, str)} if isinstance(raw, list) else set()
        )

    def add(self, url: str) -> None:
        try:
            ordered = json.loads(self.path.read_text(encoding="utf-8"))["urls"]
        except (OSError, ValueError, KeyError, TypeError):
            ordered = []
        key = normalize(url)
        kept = [u for u in ordered if isinstance(u, str) and u != key]
        body = {"v": 1, "urls": [*kept, key][-MAX:]}
        temp = self.path.with_name(FILE + ".tmp")
        temp.write_text(json.dumps(body), encoding="utf-8")
        os.replace(temp, self.path)
