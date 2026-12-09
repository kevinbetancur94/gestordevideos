"""Ejecuta todas las comprobaciones: `python scripts/check.py`."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINTED = [
    "core",
    "cli",
    "api",
    "ui",
    "app.py",
    "strings.py",
    "tools",
    "tests",
    "scripts",
]
# El spike de la Fase 0 queda fuera de mypy: es un script desechable.
TYPED = [
    "core",
    "cli",
    "api",
    "ui",
    "app.py",
    "strings.py",
    "tools/probar_banco.py",
    "tools/fake_api.py",
    "tests",
    "scripts",
]
# En CI un paso colgado se corta y deja el registro; en local no hay límite.
LIMIT_S = 1200 if os.environ.get("CI") else None
STEPS = [
    ["ruff", "check", *LINTED],
    ["ruff", "format", "--check", *LINTED],
    ["mypy", *TYPED],
    # En CI se nombra cada prueba: si Qt se cae, el registro dice cuál era.
    ["pytest", "-v" if os.environ.get("CI") else "-q"],
]


def command(step: list[str]) -> list[str]:
    """Usa el módulo del Python actual; si no está, el ejecutable del PATH."""
    if importlib.util.find_spec(step[0]):
        return [sys.executable, "-m", *step]
    return step


def main() -> int:
    """Corre cada paso y devuelve 1 si alguno falla."""
    failed = []
    for step in STEPS:
        print(f"== {' '.join(step)}", flush=True)
        try:
            code = subprocess.run(command(step), cwd=ROOT, timeout=LIMIT_S).returncode
        except subprocess.TimeoutExpired:
            print(
                f"CORTADO: {step[0]} pasó de {LIMIT_S} s (¿prueba colgada?)", flush=True
            )
            code = 1
        if code:
            failed.append(" ".join(step[:2]))
    print(f"FALLÓ: {', '.join(failed)}" if failed else "TODO EN VERDE")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
