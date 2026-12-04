"""Re-resolución de un manifiesto cuya URL caducó (403/410 durante la descarga).

Todas las conexiones comparten una "generación" de URL: cuando una pieza falla por
caducidad se pide una lista nueva una sola vez, se sustituyen las URL por índice y
el resto de hilos reintentan con las nuevas. Cada pieza tiene un tope de intentos
para no entrar en bucle.
"""

import threading
from collections.abc import Callable
from pathlib import Path

from core.contracts import EngineError, ErrorCode
from core.generic.http import HttpStatus
from core.generic.pieces import Piece

EXPIRED = (401, 403, 410)
Reload = Callable[[], dict[str, list[Piece]]]
Note = Callable[[str], None]


class Refresher:
    """Mantiene las URL vigentes de cada pista y las renueva cuando caducan."""

    def __init__(
        self,
        reload: Reload | None,
        max_attempts: int = 3,
        note: Note = lambda message: None,
    ) -> None:
        self._reload, self.max_attempts, self.note = reload, max_attempts, note
        self.generation = 0
        self._pieces: dict[str, dict[int, Piece]] = {}
        self._lock = threading.Lock()

    def register(self, track: str, pieces: list[Piece]) -> None:
        self._pieces[track] = {p.index: p for p in pieces}

    def current(self, track: str, piece: Piece) -> Piece:
        return self._pieces[track].get(piece.index, piece)

    def guard(
        self, track: str, fetch: Callable[[Piece], Path]
    ) -> Callable[[Piece], Path]:
        """`fetch` con reintento tras re-resolver, hasta `max_attempts` por pieza."""

        def run(piece: Piece) -> Path:
            tries = 0
            while True:
                seen = self.generation
                try:
                    return fetch(self.current(track, piece))
                except HttpStatus as error:
                    if error.challenge or error.status not in EXPIRED:
                        raise
                    tries += 1
                    if self._reload is None or tries > self.max_attempts:
                        raise _final(error) from None
                    self._refresh(seen)

        return run

    def _refresh(self, seen: int) -> None:
        with self._lock:
            if self.generation != seen:  # otro hilo ya la renovó
                return
            assert self._reload is not None
            fresh = self._reload()
            for track, pieces in fresh.items():
                old = self._pieces.get(track, {})
                if len(pieces) != len(old):
                    raise EngineError(
                        ErrorCode.TOKEN_EXPIRED,
                        "la lista nueva no coincide con la anterior",
                    )
                self._pieces[track] = {p.index: p for p in pieces}
            self.generation += 1
            self.note("URL caducada: manifiesto re-resuelto, se continúa")


def _final(error: HttpStatus) -> EngineError:
    code = (
        ErrorCode.TOKEN_EXPIRED if error.status == 410 else ErrorCode.FORBIDDEN_REFERER
    )
    return EngineError(code, f"HTTP {error.status} tras re-resolver")
