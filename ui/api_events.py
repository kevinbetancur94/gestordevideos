"""Eventos en vivo de la API por WebSocket (`QWebSocket`, sin dependencias extra).

El token va como cabecera de la petición de apertura y el `Origin` se fija en
el constructor de `QWebSocket`; el servidor rechaza cualquier otro. Si la
conexión cae se reintenta con espera creciente, y cada reconexión avisa con
`connected` para que los modelos vuelvan a pedir la lista completa: los eventos
perdidos no se recuperan.
"""

from typing import Any

from pydantic import TypeAdapter, ValidationError
from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtNetwork import QAbstractSocket, QNetworkRequest
from PySide6.QtWebSockets import QWebSocket

from core.api_schema import AUTH_HEADER, CLIENT_ORIGIN, Event
from ui.api_http import ApiConfig

EVENT: TypeAdapter[Any] = TypeAdapter(Event)
RETRY_FIRST_MS = 500
RETRY_MAX_MS = 5000


class EventStream(QObject):
    """Conexión persistente que reparte los eventos ya validados."""

    received = Signal(object)  # un `core.api_schema.Event` ya validado
    connected = Signal()
    disconnected = Signal()

    def __init__(
        self,
        config: ApiConfig,
        parent: QObject | None = None,
        retry_first_ms: int = RETRY_FIRST_MS,
        retry_max_ms: int = RETRY_MAX_MS,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.invalid = 0  # mensajes que no cumplían el contrato
        self.attempts = 0
        self._first, self._max = retry_first_ms, retry_max_ms
        self._delay = retry_first_ms
        self._wanted = False
        self._was_open = False
        self._socket = QWebSocket(CLIENT_ORIGIN, parent=self)
        self._socket.textMessageReceived.connect(self._on_text)
        self._socket.connected.connect(self._on_connected)
        self._socket.stateChanged.connect(self._on_state)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._open)

    @property
    def is_connected(self) -> bool:
        """Hay una conexión abierta ahora mismo."""
        return self._socket.state() == QAbstractSocket.SocketState.ConnectedState

    def start(self) -> None:
        """Conecta y no deja de intentarlo hasta `stop`."""
        self._wanted = True
        self._open()

    def stop(self) -> None:
        """Cierra y no vuelve a conectar."""
        self._wanted = False
        self._timer.stop()
        self._socket.abort()

    def _open(self) -> None:
        state = self._socket.state()
        if not self._wanted or state != QAbstractSocket.SocketState.UnconnectedState:
            return
        request = QNetworkRequest(QUrl(self.config.events_url))
        request.setRawHeader(AUTH_HEADER.encode(), self.config.token.encode())
        self.attempts += 1
        self._socket.open(request)

    @Slot()
    def _on_connected(self) -> None:
        self._was_open = True
        self._delay = self._first
        self.connected.emit()

    @Slot(QAbstractSocket.SocketState)
    def _on_state(self, state: QAbstractSocket.SocketState) -> None:
        if state != QAbstractSocket.SocketState.UnconnectedState:
            return
        if self._was_open:
            self._was_open = False
            self.disconnected.emit()
        if self._wanted and not self._timer.isActive():
            self._timer.start(self._delay)
            self._delay = min(self._delay * 2, self._max)

    @Slot(str)
    def _on_text(self, message: str) -> None:
        try:
            self.received.emit(EVENT.validate_json(message))
        except ValidationError:
            self.invalid += 1
