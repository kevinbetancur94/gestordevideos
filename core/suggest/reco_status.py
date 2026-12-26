"""Estado de las recomendaciones en los demás PCs (destapó, vio, descargó, eliminó).

Cada PC secundario escribe su propio archivo `reco-estado-<pc>.json` en la carpeta
sincronizada (un escritor por archivo, sin conflictos). El PC principal los lee
para saber qué hicieron los demás con cada recomendación.
"""

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

from core.api_schema import DeviceRecoStatus, RecoAction, RecoEvent
from core.suggest.related import normalize
from core.sync import share

PREFIX, SUFFIX = "reco-estado-", ".json"
MAX_EVENTS = 100
_LOCK = threading.Lock()
_ORDER: tuple[tuple[RecoAction, str], ...] = (
    ("revealed", "👁️ destapó"),
    ("opened", "▶ vio"),
    ("downloaded", "⬇ descargó"),
    ("dismissed", "✖ eliminó"),
)


def _target(sync_dir: Path, device: str) -> Path:
    return sync_dir / f"{PREFIX}{share.file_stem(device)}{SUFFIX}"


def record(sync_dir: Path, device: str, url: str, action: RecoAction) -> None:
    """Registra una acción de este PC sobre una recomendación (escritura atómica)."""
    name = share.device_name(device)
    path = _target(sync_dir, name)
    key = normalize(url)
    with _LOCK:
        events: list[RecoEvent] = []
        try:
            current = DeviceRecoStatus.model_validate_json(path.read_text("utf-8"))
            events = list(current.events)
        except (OSError, ValueError):
            pass
        kept = [
            e for e in events if not (normalize(e.url) == key and e.action == action)
        ]
        now = datetime.now(UTC)
        kept.append(RecoEvent(url=url, action=action, at=now))
        body = DeviceRecoStatus(device=name, events=kept[-MAX_EVENTS:], updated_at=now)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(path.name + ".tmp")
            temp.write_text(
                json.dumps(body.model_dump(mode="json"), ensure_ascii=False), "utf-8"
            )
            os.replace(temp, path)
        except OSError:
            return


def read_all(sync_dir: Path) -> list[DeviceRecoStatus]:
    """Todos los estados publicados por otros PCs en la carpeta sincronizada."""
    found: list[DeviceRecoStatus] = []
    for path in sorted(sync_dir.glob(f"{PREFIX}*{SUFFIX}")):
        try:
            found.append(DeviceRecoStatus.model_validate_json(path.read_text("utf-8")))
        except (OSError, ValueError):
            continue
    return found


def summary_for(
    url: str,
    statuses: list[DeviceRecoStatus],
    downloaded_by: set[str] | None = None,
) -> str:
    """Resumen corto por PC para mostrar en la tarjeta del principal."""
    key = normalize(url)
    per_device: dict[str, set[RecoAction]] = {}
    for status in statuses:
        for event in status.events:
            if normalize(event.url) == key:
                per_device.setdefault(status.device, set()).add(event.action)
    for device in downloaded_by or ():
        per_device.setdefault(device, set()).add("downloaded")
    if not per_device:
        return "Aún sin ver"
    parts = []
    for device in sorted(per_device):
        actions = per_device[device]
        labels = [label for code, label in _ORDER if code in actions]
        if labels:
            parts.append(f"{device}: {' · '.join(labels)}")
    return " | ".join(parts) if parts else "Aún sin ver"
