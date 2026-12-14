"""Memoria de qué fuentes responden, solo en este PC.

Cada lectura de una fuente (en búsquedas, ánimos y «Probar fuentes») anota si trajo
videos. Con eso las búsquedas eligen más a menudo las que funcionan y dejan descansar un
rato las que fallaron varias veces seguidas, sin borrarlas ni apagarlas.
"""

import json
import os
import random
import threading
import time
from collections.abc import Callable
from pathlib import Path

from core.api_schema import Source

FILE = "fuentes-estado.json"
STREAK = 3  # fallos seguidos que mandan a descansar
REST_S = 6 * 3600.0
TINY = 0.02  # peso de una fuente en descanso: casi nunca, pero se reintenta
WINDOW = 40  # al pasar de aquí se divide a la mitad: pesa más lo reciente


class SourceHealth:
    def __init__(
        self,
        folder: Path,
        clock: Callable[[], float] = time.time,
        rng: random.Random | None = None,
    ) -> None:
        self.path = folder / FILE
        self.clock = clock
        self.rng = rng or random.Random()
        self._lock = threading.Lock()

    def _read(self) -> dict[str, dict[str, float]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        raw = data.get("sources") if isinstance(data, dict) else None
        if not isinstance(raw, dict):
            return {}
        return {
            k: {n: float(v) for n, v in e.items() if isinstance(v, int | float)}
            for k, e in raw.items()
            if isinstance(k, str) and isinstance(e, dict)
        }

    def record(self, results: dict[str, bool]) -> None:
        """`results`: nombre de la fuente → si trajo videos."""
        if not results:
            return
        with self._lock:
            state = self._read()
            for name, ok in results.items():
                entry = state.setdefault(name, {"ok": 0, "fail": 0, "streak": 0})
                if ok:
                    entry["ok"] += 1
                    entry["streak"] = 0
                else:
                    entry["fail"] += 1
                    entry["streak"] += 1
                    entry["last_fail"] = self.clock()
                if entry["ok"] + entry["fail"] > WINDOW:
                    entry["ok"] //= 2
                    entry["fail"] //= 2
            temp = self.path.with_name(FILE + ".tmp")
            try:
                temp.write_text(
                    json.dumps({"v": 1, "sources": state}), encoding="utf-8"
                )
                os.replace(temp, self.path)
            except OSError:
                pass  # la memoria es una ayuda: sin ella se elige al azar

    def weight(
        self, name: str, state: dict[str, dict[str, float]] | None = None
    ) -> float:
        entry = (state if state is not None else self._read()).get(name)
        if entry is None:
            return 1.0  # sin historial: se le da una oportunidad completa
        score = (entry.get("ok", 0) + 1) / (
            entry.get("ok", 0) + entry.get("fail", 0) + 2
        )
        resting = entry.get("streak", 0) >= STREAK and (
            self.clock() - entry.get("last_fail", 0.0) < REST_S
        )
        return TINY if resting else max(score, 0.05)

    def pick(self, sources: list[Source], count: int) -> list[Source]:
        """Muestreo con pesos y sin repetir: las que funcionan salen más seguido."""
        state = self._read()
        keyed = sorted(
            sources,
            key=lambda s: self.rng.random() ** (1.0 / self.weight(s.name, state)),
            reverse=True,
        )
        return keyed[:count]
