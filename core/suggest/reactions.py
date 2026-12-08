"""Reacciones de la persona a lo que se le sugiere: «me encendió» o «no me prendió».

Un archivo local (`reacciones.json`) con una entrada por enlace. Lo «frío» deja de
sugerirse; lo «caliente» pesa más en las búsquedas y en los ánimos.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from core.api_schema import Reaction
from core.suggest.related import normalize

FILE = "reacciones.json"
MAX = 300  # las más recientes


class ReactionStore:
    def __init__(self, folder: Path) -> None:
        self.path = folder / FILE

    def read(self) -> list[Reaction]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        found: list[Reaction] = []
        for entry in data.get("items", []) if isinstance(data, dict) else []:
            try:
                found.append(Reaction.model_validate(entry))
            except ValidationError:
                continue
        return found[-MAX:]

    def set(self, url: str, title: str, value: str | None) -> list[Reaction]:
        """Sustituye la reacción de ese enlace; `None` la quita."""
        key = normalize(url)
        items = [r for r in self.read() if normalize(r.url) != key]
        if value in ("hot", "cold"):
            items.append(
                Reaction(url=url, title=title, value=value, at=datetime.now(UTC))
            )
        items = items[-MAX:]
        body = {"v": 1, "items": [r.model_dump(mode="json") for r in items]}
        temp = self.path.with_name(FILE + ".tmp")
        temp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self.path)
        return items
