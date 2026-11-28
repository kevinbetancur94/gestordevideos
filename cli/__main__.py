"""Entrada de la línea de comandos: `python -m cli`."""

import sys

from cli.app import app


def main() -> None:
    """Evita fallos con títulos que la consola no puede representar."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace", line_buffering=True)
    app(prog_name="python -m cli")


if __name__ == "__main__":
    main()
