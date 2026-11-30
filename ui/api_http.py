"""Transporte de la API local: peticiones en hilos de trabajo.

Cada petición corre en un hilo del `QThreadPool` y su resultado vuelve al hilo
de la interfaz por una señal, así que `on_ok` y `on_error` siempre se llaman
allí. Sin texto visible: los fallos llegan como `ApiFailure` y la vista decide
qué mostrar con `strings.py`. Las operaciones del contrato están en
`ui/api_client.py`.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import TypeAdapter, ValidationError
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from core.api_schema import API_PREFIX, AUTH_HEADER, CLIENT_ORIGIN, ApiError
from core.contracts import DownloadSpec, ErrorCode, RequestContext

TIMEOUT_S = 20.0
# Analizar abre el sitio de verdad y puede tardar.
SLOW_TIMEOUT_S = 120.0
WORKERS = 4

OnOk = Callable[[Any], None]
OnError = Callable[["ApiFailure"], None]


@dataclass(frozen=True)
class ApiConfig:
    """Dónde está la API y con qué token; cambiar de real a falsa es la URL."""

    base_url: str
    token: str

    @property
    def events_url(self) -> str:
        """URL del WebSocket de eventos."""
        return "ws" + self.base_url.removeprefix("http") + API_PREFIX + "/events"


@dataclass(frozen=True)
class ApiFailure:
    """Fallo de una petición. `status` 0 significa que no hubo respuesta."""

    status: int
    code: ErrorCode
    detail: str = ""

    @property
    def offline(self) -> bool:
        """La API no respondió (apagada, puerto equivocado o tiempo agotado)."""
        return self.status == 0


class _Failed(Exception):
    def __init__(self, failure: ApiFailure) -> None:
        super().__init__(failure.detail)
        self.failure = failure


@dataclass(frozen=True)
class _Request:
    method: str
    path: str
    params: dict[str, Any] | None
    body: Any
    adapter: TypeAdapter[Any] | None
    timeout: float
    on_ok: OnOk | None
    on_error: OnError | None


TEXT: TypeAdapter[str] = TypeAdapter(str)


def context_body(context: RequestContext) -> dict[str, Any]:
    """El contexto con la cookie al descubierto: `model_dump` la enmascara."""
    data = context.model_dump(mode="json")
    if context.cookie is not None:
        data["cookie"] = context.cookie.get_secret_value()
    return data


def spec_body(spec: DownloadSpec) -> dict[str, Any]:
    """Una descarga lista para enviar, con su cookie si la tiene."""
    # Solo lo que se fijó: lo demás (p. ej. duplicados) lo deciden los ajustes.
    data = spec.model_dump(mode="json", exclude_unset=True)
    data["context"] = context_body(spec.context)
    return data


def _failure(response: httpx.Response) -> ApiFailure:
    try:
        error = ApiError.model_validate(response.json())
        return ApiFailure(response.status_code, error.code, error.detail)
    except (ValueError, ValidationError):
        return ApiFailure(response.status_code, ErrorCode.UNKNOWN, response.text[:200])


class _Call(QRunnable):
    def __init__(self, client: "Transport", request: _Request) -> None:
        super().__init__()
        self.client, self.request = client, request

    def run(self) -> None:
        request = self.request
        try:
            value = self._perform()
        except _Failed as error:
            self.client._done.emit(request, None, error.failure)
        else:
            self.client._done.emit(request, value, None)

    def _perform(self) -> Any:
        request = self.request
        try:
            response = self.client._http.request(
                request.method,
                request.path,
                params=request.params,
                json=request.body,
                timeout=request.timeout,
            )
        except httpx.HTTPError as error:
            raise _Failed(ApiFailure(0, ErrorCode.UNKNOWN, str(error))) from error
        if response.status_code >= 400:
            raise _Failed(_failure(response))
        if request.adapter is None or response.status_code == 204:
            return None
        try:
            if request.adapter is TEXT:
                return response.text
            return request.adapter.validate_python(response.json())
        except (ValueError, ValidationError) as error:
            failure = ApiFailure(response.status_code, ErrorCode.UNKNOWN, str(error))
            raise _Failed(failure) from error


class Transport(QObject):
    """Envía peticiones y entrega el resultado en el hilo de la interfaz."""

    _done = Signal(object, object, object)

    def __init__(self, config: ApiConfig, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._http = httpx.Client(
            base_url=config.base_url + API_PREFIX,
            headers={AUTH_HEADER: config.token, "Origin": CLIENT_ORIGIN},
            # Sin los proxies del sistema: la API es local y el token no debe salir.
            trust_env=False,
        )
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(WORKERS)
        self._closed = False
        self._done.connect(self._deliver)

    def close(self) -> None:
        """Espera a las peticiones en curso y suelta las conexiones."""
        self._closed = True
        self._pool.waitForDone(3000)
        self._http.close()

    @Slot(object, object, object)
    def _deliver(
        self, request: _Request, value: object, failure: ApiFailure | None
    ) -> None:
        if self._closed:
            return
        if failure is not None:
            if request.on_error is not None:
                request.on_error(failure)
        elif request.on_ok is not None:
            request.on_ok(value)

    def _send(
        self,
        method: str,
        path: str,
        adapter: TypeAdapter[Any] | None,
        on_ok: OnOk | None,
        on_error: OnError | None,
        *,
        params: dict[str, Any] | None = None,
        body: Any = None,
        timeout: float = TIMEOUT_S,
    ) -> None:
        if self._closed:
            return
        request = _Request(
            method, path, params, body, adapter, timeout, on_ok, on_error
        )
        self._pool.start(_Call(self, request))
