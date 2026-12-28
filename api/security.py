"""Autenticación por token y validación de `Origin` y `Host`."""

import hmac
import json
import secrets
from pathlib import Path

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from core.api_schema import AUTH_HEADER, CLIENT_ORIGIN
from core.auth.cookies import _write_private

LOCAL_HOSTS = ("127.0.0.1", "localhost")
EXTENSION_PREFIXES = ("chrome-extension://", "moz-extension://")
DEFAULT_PORT = 8787


def _is_extension_origin(origin: str) -> bool:
    return origin.startswith(EXTENSION_PREFIXES)


def load_credentials(path: Path) -> tuple[str, int]:
    """Token y puerto; la primera vez se generan en un archivo privado."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return str(data["token"]), int(data["port"])
    except FileNotFoundError:
        token = secrets.token_urlsafe(32)
        _write_private(path, json.dumps({"token": token, "port": DEFAULT_PORT}))
        return token, DEFAULT_PORT


class Guard:
    """Middleware ASGI: protege por igual HTTP y WebSocket."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        if not token:
            raise ValueError("el token no puede estar vacío")
        self.app, self.token = app, token.encode()

    def _refusal(self, scope: Scope) -> tuple[int, str] | None:
        headers = dict(scope["headers"])
        host = headers.get(b"host", b"").decode("latin-1").rsplit(":", 1)[0]
        if host not in LOCAL_HOSTS:
            return 403, "Host no permitido"
        origin = headers.get(b"origin", b"").decode("latin-1")
        if origin != CLIENT_ORIGIN and not _is_extension_origin(origin):
            return 403, "Origin no permitido"
        sent = headers.get(AUTH_HEADER.lower().encode(), b"")
        if not hmac.compare_digest(sent, self.token):
            return 401, "token no válido"
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        origin = headers.get(b"origin", b"").decode("latin-1")
        ext_origin = _is_extension_origin(origin)
        if scope["type"] == "http" and scope.get("method") == "OPTIONS" and ext_origin:
            host = headers.get(b"host", b"").decode("latin-1").rsplit(":", 1)[0]
            if host in LOCAL_HOSTS:
                cors = [
                    (b"access-control-allow-origin", origin.encode("latin-1")),
                    (
                        b"access-control-allow-headers",
                        f"Content-Type, {AUTH_HEADER}".encode("latin-1"),
                    ),
                    (b"access-control-allow-methods", b"GET, POST, OPTIONS"),
                    (b"access-control-max-age", b"600"),
                ]
                await send(
                    {"type": "http.response.start", "status": 204, "headers": cors}
                )
                await send({"type": "http.response.body", "body": b""})
                return
        refusal = self._refusal(scope)
        if refusal is None:
            if ext_origin and scope["type"] == "http":

                async def send_cors(message: Message) -> None:
                    if message.get("type") == "http.response.start":
                        raw = list(message.get("headers") or [])
                        raw.append(
                            (b"access-control-allow-origin", origin.encode("latin-1"))
                        )
                        message = {**message, "headers": raw}
                    await send(message)

                await self.app(scope, receive, send_cors)
            else:
                await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            status, detail = refusal
            body = json.dumps({"code": "unknown", "detail": detail}).encode()
            resp_headers = [(b"content-type", b"application/json")]
            if ext_origin:
                resp_headers.append(
                    (b"access-control-allow-origin", origin.encode("latin-1"))
                )
            await send(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": resp_headers,
                }
            )
            await send({"type": "http.response.body", "body": body})
