"""Servidor HTTP local para probar el motor genérico (HLS, DASH, cortes, 403)."""

import contextlib
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit


@dataclass
class Req:
    path: str
    query: str
    headers: dict[str, str]


@dataclass
class Reply:
    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)


Route = bytes | str | Callable[[Req], Reply | bytes | str]


class Site:
    """Rutas por ruta exacta; si el cuerpo es fijo, atiende `Range`."""

    def __init__(self) -> None:
        self.routes: dict[str, Route] = {}
        self.log: list[Req] = []
        self.extra: dict[str, dict[str, str]] = {}  # cabeceras fijas por ruta
        self.lock = threading.Lock()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                site.serve(self)

            def log_message(self, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}"

    def start(self) -> "Site":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def add(self, path: str, route: Route) -> None:
        self.routes[path] = route

    def hits(self, path: str) -> list[Req]:
        with self.lock:
            return [r for r in self.log if r.path == path]

    def serve(self, handler: BaseHTTPRequestHandler) -> None:
        parts = urlsplit(handler.path)
        request = Req(parts.path, parts.query, dict(handler.headers.items()))
        with self.lock:
            self.log.append(request)
        route = self.routes.get(parts.path)
        if route is None:
            reply = Reply(404)
        elif callable(route):
            made = route(request)
            reply = made if isinstance(made, Reply) else _reply(made)
        else:
            reply = _reply(route)
        reply.headers = {**self.extra.get(parts.path, {}), **reply.headers}
        body, status = reply.body, reply.status
        span = request.headers.get("Range")
        if span and status == 200 and not callable(route):
            first, _, last = span.removeprefix("bytes=").partition("-")
            start = int(first)
            end = int(last) if last else len(body) - 1
            reply.headers["Content-Range"] = f"bytes {start}-{end}/{len(body)}"
            body, status = body[start : end + 1], 206
        handler.send_response(status)
        for name, value in reply.headers.items():
            handler.send_header(name, value)
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            handler.wfile.write(body)


def _reply(value: bytes | str) -> Reply:
    return Reply(200, value.encode() if isinstance(value, str) else value)
