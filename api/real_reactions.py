"""Reacciones a las sugerencias y, si la persona lo permite, su envío al principal."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from api.real_tastes import read_tastes
from core.api_schema import (
    DeviceReactions,
    DeviceReactionsList,
    Reaction,
    ReactionList,
    ReactionSet,
)
from core.queue.worker import Worker
from core.storage.paths import Paths
from core.suggest.reactions import ReactionStore
from core.suggest.related import normalize
from core.suggest.sources import looks_adult
from core.sync import share

PREFIX, SUFFIX = "reacciones-", ".json"


class ReactionEndpoints:
    """Mezcla de `RealBackend`: usa `paths` y `worker`."""

    paths: Paths
    worker: Worker

    def _reaction_store(self) -> ReactionStore:
        return ReactionStore(self.paths.base)

    def reactions(self) -> ReactionList:
        return ReactionList(items=self._reaction_store().read())

    def set_reaction(self, request: ReactionSet) -> ReactionList:
        items = self._reaction_store().set(request.url, request.title, request.value)
        self._publish_reactions(items)
        return ReactionList(items=items)

    def cold_urls(self) -> set[str]:
        return {normalize(r.url) for r in self.reactions().items if r.value == "cold"}

    def hot_titles(self, *, exclude_adult: bool = False) -> list[str]:
        """Las más recientes primero."""
        hot = [
            r
            for r in self.reactions().items
            if r.value == "hot"
            and r.title
            and not (exclude_adult and looks_adult(r.url))
        ]
        return [r.title for r in reversed(hot)]

    def others_reactions(self) -> DeviceReactionsList:
        """Solo el PC principal lee lo que los demás compartieron."""
        settings = self.worker.settings
        if not (settings.sync_main and settings.sync_dir):
            return DeviceReactionsList(items=[])
        found: list[DeviceReactions] = []
        for path in sorted(Path(settings.sync_dir).glob(f"{PREFIX}*{SUFFIX}")):
            try:
                found.append(
                    DeviceReactions.model_validate_json(path.read_text("utf-8"))
                )
            except (OSError, ValueError):
                continue
        return DeviceReactionsList(items=found)

    def _publish_reactions(self, items: list[Reaction]) -> None:
        """Un archivo por PC; solo con el permiso de compartir gustos."""
        settings = self.worker.settings
        if not settings.sync_dir or settings.sync_main:
            return
        stem = share.file_stem(share.device_name(settings.device_name))
        target = Path(settings.sync_dir) / f"{PREFIX}{stem}{SUFFIX}"
        mine = read_tastes(self.paths)
        try:
            if not (mine.share and mine.answered):
                target.unlink(missing_ok=True)
                return
            body = DeviceReactions(
                device=share.device_name(settings.device_name),
                items=items,
                updated_at=datetime.now(UTC),
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".tmp")
            temp.write_text(json.dumps(body.model_dump(mode="json")), "utf-8")
            os.replace(temp, target)
        except OSError:
            return
