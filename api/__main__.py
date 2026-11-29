"""Arranque del servidor: `python -m api`."""

import argparse
import json
import sys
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


def main(argv: list[str] | None = None) -> int:
    """Sirve solo en 127.0.0.1."""
    parser = argparse.ArgumentParser(prog="python -m api", description=strings.API_HELP)
    parser.add_argument("--puerto", type=int, help=strings.API_PORT)
    parser.add_argument("--openapi", type=Path, help=strings.API_OPENAPI)
    options = parser.parse_args(argv)
    if options.openapi:
        options.openapi.write_text(openapi_text(), encoding="utf-8", newline="\n")
        return 0
    paths = user_paths()
    token, saved_port = load_credentials(paths.api)
    port = options.puerto or saved_port
    print(strings.API_LISTENING.format(port=port, path=paths.api), flush=True)
    uvicorn.run(
        create_app(RealBackend(paths), token),
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,  # las URLs pueden llevar tokens
        timeout_graceful_shutdown=3,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
