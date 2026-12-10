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
    # (El vigilante de tests/conftest.py ya nombra la prueba en curso en CI; con -v
    # los trabajos de Linux se quedaban colgados.)
    ["pytest", "-q"],
]
# Qt se cae a veces al destruir un widget (SIGSEGV, código negativo); en CI se repite
# una vez antes de dar el paso por fallido. Un fallo normal de una prueba no se repite.
ATTEMPTS = 2 if os.environ.get("CI") else 1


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
        for attempt in range(ATTEMPTS):
            try:
                code = subprocess.run(
                    command(step), cwd=ROOT, timeout=LIMIT_S
                ).returncode
            except subprocess.TimeoutExpired:
                print(
                    f"CORTADO: {step[0]} pasó de {LIMIT_S} s (¿prueba colgada?)",
                    flush=True,
                )
                code = 1
            if code >= 0 or attempt + 1 == ATTEMPTS:
                break
            print(f"{step[0]} murió con la señal {-code}; se repite", flush=True)
        if code:
            failed.append(" ".join(step[:2]))
    print(f"FALLÓ: {', '.join(failed)}" if failed else "TODO EN VERDE")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
