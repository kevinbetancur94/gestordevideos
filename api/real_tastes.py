"""Gustos de la persona y, si lo permite, su envío al PC principal."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from core import tastes
from core.api_schema import DeviceTastes, DeviceTastesList, Tastes
from core.queue.worker import Worker
from core.storage.paths import Paths
from core.sync import share

PREFIX, SUFFIX = "gustos-", ".json"
FILE = "gustos.json"


def read_tastes(paths: Paths) -> Tastes:
    try:
        return Tastes.model_validate_json((paths.base / FILE).read_text("utf-8"))
    except (OSError, ValueError):
        return Tastes()


class TastesEndpoints:
    """Mezcla de `RealBackend`: usa `paths` y `worker`."""

    paths: Paths
    worker: Worker

    def tastes(self) -> Tastes:
        found = self._read_tastes()
        self._publish_tastes(found)
        return found

    def set_tastes(self, value: Tastes) -> Tastes:
        clean = Tastes(
            answered=True,
            adult=value.adult,
            tags=tastes.clean(value.tags, value.adult),
            share=value.share,
        )
        path = self.paths.base / FILE
        path.write_text(clean.model_dump_json(), encoding="utf-8")
        self._publish_tastes(clean)
        return clean

    def others_tastes(self) -> DeviceTastesList:
        """Solo el PC principal lee lo que los demás compartieron."""
        settings = self.worker.settings
        if not (settings.sync_main and settings.sync_dir):
            return DeviceTastesList(items=[])
        own = share.file_stem(share.device_name(settings.device_name))
        found: list[DeviceTastes] = []
        for path in sorted(Path(settings.sync_dir).glob(f"{PREFIX}*{SUFFIX}")):
            if path.name == f"{PREFIX}{own}{SUFFIX}":
                continue
            try:
                item = DeviceTastes.model_validate_json(path.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            item.tags = tastes.clean(item.tags, adult=True)
            found.append(item)
        return DeviceTastesList(items=found)

    def _read_tastes(self) -> Tastes:
        return read_tastes(self.paths)

    def _publish_tastes(self, value: Tastes) -> None:
        """Un archivo por PC (un solo escritor). Sin permiso, se retira."""
        settings = self.worker.settings
        if not settings.sync_dir or settings.sync_main:
            return
        stem = share.file_stem(share.device_name(settings.device_name))
        target = Path(settings.sync_dir) / f"{PREFIX}{stem}{SUFFIX}"
        try:
            if not (value.share and value.answered):
                target.unlink(missing_ok=True)
                return
            body = DeviceTastes(
                device=share.device_name(settings.device_name),
                tags=value.tags,
                updated_at=datetime.now(UTC),
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".tmp")
            temp.write_text(json.dumps(body.model_dump(mode="json")), "utf-8")
            os.replace(temp, target)
        except OSError:
            return  # la carpeta puede no estar disponible; se reintenta después
