"""Última búsqueda de relacionados, guardada para no repetirla en cada apertura."""

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from core.api_schema import Suggestion

_ITEMS = TypeAdapter(list[Suggestion])
VERSION = 2  # v2: excluye títulos de sitios +18 al buscar relacionados en YouTube


class RelatedCache:
    """Un solo archivo; si está dañado se trata como vacío."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()  # una búsqueda a la vez
        self.retry_after: datetime | None = None  # tras un fallo, solo en memoria

    def load(self) -> tuple[datetime | None, list[Suggestion]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("v") != VERSION:
                return None, []
            at = datetime.fromisoformat(data["at"])
            if at.tzinfo is None:
                at = at.replace(tzinfo=UTC)
            return at, _ITEMS.validate_python(data["items"])
        except (OSError, ValueError, KeyError, TypeError, ValidationError):
            return None, []

    def save(self, items: list[Suggestion], at: datetime) -> None:
        body = {
            "v": VERSION,
            "at": at.isoformat(),
            "items": _ITEMS.dump_python(items, mode="json"),
        }
        temp = self.path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            os.replace(temp, self.path)
        except OSError:
            pass  # sin caché solo se busca de nuevo
