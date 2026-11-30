"""Arranque del servidor: `python -m api`."""

import argparse
import json
import os
import sys
import threading
from pathlib import Path

import uvicorn

import strings
from api.real import RealBackend
from api.security import load_credentials
from api.server import create_app
from core.storage.paths import user_paths


def openapi_text() -> str:
    """Esquema que genera FastAPI; se compara con `docs/openapi.json`."""
    app = create_app(RealBackend(user_paths()), "esquema")
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def stop_on_stdin_close(server: uvicorn.Server) -> None:
    """Apagado limpio cuando quien lanzó el servidor cierra la tubería o muere."""
    # La tubería pasa a otro descriptor: si yt-dlp o ffmpeg la heredaran, en
    # Windows podrían bloquearse mientras aquí hay una lectura pendiente.
    pipe = os.dup(0)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)

    def wait() -> None:
        while os.read(pipe, 1024):
            pass
        server.should_exit = True

    threading.Thread(target=wait, daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    """Sirve solo en 127.0.0.1."""
    parser = argparse.ArgumentParser(prog="python -m api", description=strings.API_HELP)
    parser.add_argument("--puerto", type=int, help=strings.API_PORT)
    parser.add_argument("--openapi", type=Path, help=strings.API_OPENAPI)
    parser.add_argument("--vigilar-stdin", action="store_true", help=strings.API_WATCH)
    options = parser.parse_args(argv)
    if options.openapi:
        options.openapi.write_text(openapi_text(), encoding="utf-8", newline="\n")
        return 0
    paths = user_paths()
    token, saved_port = load_credentials(paths.api)
    port = options.puerto or saved_port
    print(strings.API_LISTENING.format(port=port, path=paths.api), flush=True)
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(RealBackend(paths), token),
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,  # las URLs pueden llevar tokens
            timeout_graceful_shutdown=3,
        )
    )
    if options.vigilar_stdin:
        stop_on_stdin_close(server)
    server.run()
    return 0 if server.started else 1


if __name__ == "__main__":
    sys.exit(main())
