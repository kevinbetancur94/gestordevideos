"""Reparte eventos de cualquier hilo a los clientes WebSocket."""

import asyncio
import threading
import time

from core.api_schema import ProgressEvent
from core.contracts import Model

QUEUE_SIZE = 1000


class Subscriber:
    """Cola de un cliente, ligada a su bucle."""

    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.queue: asyncio.Queue[str] = asyncio.Queue(QUEUE_SIZE)

    def offer(self, message: str) -> None:
        """Un cliente lento pierde lo más antiguo, no bloquea a nadie."""
        if self.queue.full():
            self.queue.get_nowait()
        self.queue.put_nowait(message)


class EventHub:
    """El progreso se limita a uno cada `min_interval` segundos por descarga."""

    def __init__(self, min_interval: float = 0.25) -> None:
        self.min_interval = min_interval
        self._lock = threading.Lock()
        self._subscribers: set[Subscriber] = set()
        self._last: dict[str, float] = {}

    def subscribe(self) -> Subscriber:
        """Se llama desde el bucle del cliente."""
        subscriber = Subscriber()
        with self._lock:
            self._subscribers.add(subscriber)
        return subscriber

    def unsubscribe(self, subscriber: Subscriber) -> None:
        """Deja de enviarle eventos."""
        with self._lock:
            self._subscribers.discard(subscriber)

    def publish(self, event: Model) -> None:
        """Seguro desde cualquier hilo."""
        with self._lock:
            if isinstance(event, ProgressEvent) and self.min_interval:
                now = time.monotonic()
                # Margen para que un emisor a 4 Hz exactos no pierda la mitad.
                if now - self._last.get(event.id, 0) < self.min_interval * 0.9:
                    return
                self._last[event.id] = now
            subscribers = list(self._subscribers)
        message = event.model_dump_json()
        for subscriber in subscribers:
            if not subscriber.loop.is_closed():
                subscriber.loop.call_soon_threadsafe(subscriber.offer, message)
