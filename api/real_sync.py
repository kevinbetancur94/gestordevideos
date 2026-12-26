"""«Probar carpeta»: comprueba la carpeta sincronizada y qué PCs hay en ella."""

import re
from datetime import UTC, datetime
from pathlib import Path

from core.api_schema import Settings, SyncCheck, SyncDevice
from core.queue.worker import Worker
from core.suggest.recommend import FILE as RECOMMENDATIONS
from core.sync import share

KINDS = {
    "historial": re.compile(r"^historial-(.+)\.jsonl$"),
    "gustos": re.compile(r"^gustos-(.+)\.json$"),
    "reacciones": re.compile(r"^reacciones-(.+)\.json$"),
    "recomendaciones": re.compile(r"^reco-estado-(.+)\.json$"),
}


def inspect(settings: Settings) -> SyncCheck:
    if not settings.sync_dir:
        return SyncCheck(status="no_folder")
    folder = Path(settings.sync_dir)
    if not folder.is_dir():
        return SyncCheck(status="missing")
    stem = share.file_stem(share.device_name(settings.device_name))
    probe = folder / f"prueba-{stem}.tmp"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError:
        return SyncCheck(status="read_only")
    found: dict[str, SyncDevice] = {}
    for path in sorted(folder.iterdir()):
        for kind, pattern in KINDS.items():
            match = pattern.match(path.name)
            if not match or not path.is_file():
                continue
            device = found.setdefault(match.group(1), SyncDevice(name=match.group(1)))
            device.files.append(kind)
            seen = datetime.fromtimestamp(path.stat().st_mtime, UTC)
            if device.last_seen is None or seen > device.last_seen:
                device.last_seen = seen
    return SyncCheck(
        status="ok",
        devices=list(found.values()),
        has_recommendations=(folder / RECOMMENDATIONS).is_file(),
    )


class SyncEndpoints:
    """Mezcla de `RealBackend`: usa `worker`."""

    worker: Worker

    def sync_check(self) -> SyncCheck:
        return inspect(self.worker.settings)
