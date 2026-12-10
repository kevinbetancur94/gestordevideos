"""La interfaz se prueba sin pantalla."""

import os
import sys
from collections.abc import Iterator

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_result: dict[str, int] = {}


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    _result["code"] = int(exitstatus)


def pytest_unconfigure(config: pytest.Config) -> None:
    """Qt falla de forma intermitente al destruirse al final del intérprete (SIGSEGV
    tras pasar todas las pruebas). Con Qt cargado se sale ya, con el código real."""
    if "PySide6.QtWidgets" in sys.modules and "code" in _result:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(_result["code"])


@pytest.fixture(autouse=True)
def _no_transitions(monkeypatch: pytest.MonkeyPatch) -> None:
    """Las transiciones animadas se apagan: las pruebas no esperan fundidos."""
    from ui import transitions

    monkeypatch.setattr(transitions, "enabled", False)
