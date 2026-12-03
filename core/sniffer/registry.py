"""Candidatos vistos por el navegador: estado, duplicados, caducidad y «el mejor».

El registro no hace red: recibe una función de sondeo y otra para avisar de
cada cambio, y reparte el trabajo en hilos. Un candidato seguro (`.m3u8`,
`.mpd`...) se devuelve al instante como «sondeando»; uno dudoso se sondea antes
de contestar, porque puede no ser media y entonces no existe.
"""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from core.api_schema import Candidate, CandidateIn
from core.contracts import RequestContext
from core.sniffer.classify import Kind, Verdict, classify, dedupe_key
from core.sniffer.expiry import expiry_of
from core.sniffer.probe import Probe, ProbeResult

LIMIT = 200
WORKERS = 4
RETRY = ("forbidden", "expired", "error")  # se vuelve a sondear si llega con otro token

Publish = Callable[[Candidate], None]
Submit = Callable[[Callable[[], None]], object]


class NotMedia(Exception):
    """La URL no es un candidato (segmento, ruido o contenido que no es media)."""


class CandidateRegistry:
    """Lista viva de candidatos, segura entre hilos."""

    def __init__(
        self,
        probe: Probe,
        publish: Publish,
        limit: int = LIMIT,
        submit: Submit | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._probe, self._publish, self._limit, self._clock = (
            probe,
            publish,
            limit,
            clock,
        )
        self._pool = ThreadPoolExecutor(WORKERS, thread_name_prefix="sniffer")
        self._submit: Submit = submit or self._pool.submit
        self._lock = threading.Lock()
        self._items: dict[str, Candidate] = {}
        self._contexts: dict[str, RequestContext] = {}
        self._keys: dict[str, str] = {}  # clave de duplicado a id

    def close(self) -> None:
        """Espera a los sondeos en curso."""
        self._pool.shutdown(wait=True, cancel_futures=True)

    # Consultas
    def list(self) -> list[Candidate]:
        """Los vigentes, el más reciente primero."""
        with self._lock:
            return sorted(
                self._items.values(), key=lambda c: c.captured_at, reverse=True
            )

    def get(self, id: str) -> Candidate | None:
        """Un candidato por id."""
        with self._lock:
            return self._items.get(id)

    def context_of(self, id: str) -> RequestContext | None:
        """Las cabeceras y cookies con que se capturó, para descargarlo."""
        with self._lock:
            return self._contexts.get(id)

    def best(self) -> Candidate | None:
        """El maestro con más variantes y, a igualdad, el de mayor BANDWIDTH."""
        valid = [c for c in self.list() if c.status == "valid"]
        masters = [
            c for c in valid if c.kind in ("hls", "dash") and c.variant_count > 0
        ]
        if masters:
            return max(masters, key=lambda c: (c.variant_count, c.bandwidth_bps or 0))
        return valid[0] if valid else None

    # Cambios
    def add(self, item: CandidateIn) -> Candidate:
        """Registra lo visto; lanza `NotMedia` si no es un candidato."""
        verdict = classify(item.url)
        if verdict.verdict in (Verdict.IGNORE, Verdict.SEGMENT):
            raise NotMedia(item.url)
        key = dedupe_key(item.url)
        now = self._clock()
        with self._lock:
            existing = self._items.get(self._keys.get(key, ""))
            if existing is not None and existing.status not in RETRY:
                self._contexts[existing.id] = item.context
                return existing
            candidate = self._new(item, verdict.kind, now, existing)
            self._store(candidate, key, item.context)
        if verdict.verdict is Verdict.PROBE:
            return self._probe_now(candidate, item)
        self._publish(candidate)
        self._submit(
            lambda: self._finish(candidate.id, item.url, verdict.kind, item.context)
        )
        return candidate

    def clear(self) -> None:
        """Descarta todos."""
        with self._lock:
            self._items.clear()
            self._contexts.clear()
            self._keys.clear()

    def sweep(self) -> None:
        """Marca como caducados los válidos cuya caducidad ya pasó (sin red)."""
        now, changed = self._clock(), []
        with self._lock:
            for id, c in list(self._items.items()):
                if c.status == "valid" and c.expires_at and c.expires_at <= now:
                    self._items[id] = c.model_copy(update={"status": "expired"})
                    changed.append(self._items[id])
        for candidate in changed:
            self._publish(candidate)

    # Internos
    def _new(
        self, item: CandidateIn, kind: Kind | None, now: datetime, old: Candidate | None
    ) -> Candidate:
        return Candidate(
            id=old.id if old else uuid.uuid4().hex[:12],
            url=item.url,
            page_url=item.page_url,
            kind=kind
            or "hls",  # provisional: un candidato dudoso se confirma al sondear
            status="probing",
            max_height=None,
            bandwidth_bps=None,
            variant_count=0,
            captured_at=now,
            expires_at=expiry_of(item.url),
        )

    def _store(self, candidate: Candidate, key: str, context: RequestContext) -> None:
        self._items[candidate.id] = candidate
        self._contexts[candidate.id] = context
        self._keys[key] = candidate.id
        while len(self._items) > self._limit:
            oldest = min(self._items.values(), key=lambda c: c.captured_at)
            self._drop(oldest.id)

    def _drop(self, id: str) -> None:
        self._items.pop(id, None)
        self._contexts.pop(id, None)
        for key in [k for k, v in self._keys.items() if v == id]:
            del self._keys[key]

    def _probe_now(self, candidate: Candidate, item: CandidateIn) -> Candidate:
        result = self._probe(item.url, None, item.context)
        if result.kind is None:
            with self._lock:
                self._drop(candidate.id)
            raise NotMedia(item.url)
        return self._apply(candidate.id, result)

    def _finish(
        self, id: str, url: str, kind: Kind | None, context: RequestContext
    ) -> None:
        try:
            self._apply(id, self._probe(url, kind, context))
        except NotMedia:
            return  # se descartó mientras se sondeaba

    def _apply(self, id: str, result: ProbeResult) -> Candidate:
        manifest = result.manifest
        with self._lock:
            current = self._items.get(id)
            if current is None:
                raise NotMedia(id)
            update = {
                "status": result.status,
                "kind": result.kind or current.kind,
                "max_height": manifest.max_height if manifest else None,
                "bandwidth_bps": manifest.max_bandwidth if manifest else None,
                "variant_count": manifest.variants if manifest else 0,
            }
            updated = current.model_copy(update=update)
            self._items[id] = updated
        self._publish(updated)
        return updated
