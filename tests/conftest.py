"""La interfaz se prueba sin pantalla."""

import faulthandler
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


@pytest.fixture(autouse=True)
def _watchdog(request: pytest.FixtureRequest) -> Iterator[None]:
    """En CI, una prueba colgada mata el proceso con las trazas de todos los hilos:
    el registro dice cuál era en vez de quedarse esperando media hora."""
    if os.environ.get("CI"):
        print(f"\n[prueba] {request.node.nodeid}", file=sys.stderr, flush=True)
        faulthandler.dump_traceback_later(240, exit=True)
    yield
    if os.environ.get("CI"):
        faulthandler.cancel_dump_traceback_later()
