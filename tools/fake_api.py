"""API falsa para construir la interfaz: mismo contrato, token y `Origin`.

python tools/fake_api.py --scenario all
python tools/fake_api.py --scenario carga --stress
"""

import argparse
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.security import load_credentials  # noqa: E402
from api.server import create_app  # noqa: E402
from core.storage.paths import user_paths  # noqa: E402
from tools.fake_backend import FakeBackend  # noqa: E402
from tools.fake_scenarios import SCRIPTS  # noqa: E402


def scenarios(name: str) -> list[str]:
    """`all` siembra uno de cada; `carga`, veinte descargas lentas."""
    if name == "all":
        return list(SCRIPTS)
    return [] if name == "vacio" else [name]


def main(argv: list[str] | None = None) -> None:
    """Sirve solo en 127.0.0.1, en el mismo puerto que la API real."""
    parser = argparse.ArgumentParser(description="API falsa para la interfaz.")
    choices = ["all", "carga", "vacio", *SCRIPTS]
    parser.add_argument("--scenario", default="all", choices=choices)
    parser.add_argument("--stress", action="store_true", help="10 eventos/s")
    parser.add_argument("--puerto", type=int)
    options = parser.parse_args(argv)
    paths = user_paths()
    token, port = load_credentials(paths.api)
    port = options.puerto or port
    backend = FakeBackend(scenarios(options.scenario), 10 if options.stress else 4)
    print(f"API falsa en http://127.0.0.1:{port} · token en {paths.api}", flush=True)
    uvicorn.run(
        create_app(backend, token),
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
        timeout_graceful_shutdown=3,
    )


if __name__ == "__main__":
    main()
