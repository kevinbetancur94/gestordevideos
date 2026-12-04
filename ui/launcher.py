"""Arranca la API local si nadie la sirve, y la apaga al cerrar la ventana."""

import subprocess
import sys
from pathlib import Path

import httpx

from core.api_schema import API_PREFIX, AUTH_HEADER, CLIENT_ORIGIN

FROZEN = bool(getattr(sys, "frozen", False))
ROOT = (
    Path(sys.executable).resolve().parent
    if FROZEN
    else Path(__file__).resolve().parent.parent
)
SERVE_FLAG = "--servir-api"  # el ejecutable empaquetado se relanza como servidor


def api_command() -> list[str]:
    """Cómo lanzar la API: desde el código fuente o desde el ejecutable empaquetado."""
    if FROZEN:
        return [sys.executable, SERVE_FLAG, "--vigilar-stdin"]
    return [sys.executable, "-m", "api", "--vigilar-stdin"]


STOP_TIMEOUT_S = 20


def answers(base_url: str, token: str) -> bool:
    """Hay una API nuestra respondiendo con este token."""
    headers = {AUTH_HEADER: token, "Origin": CLIENT_ORIGIN}
    try:
        with httpx.Client(trust_env=False, timeout=1) as client:
            reply = client.get(base_url + API_PREFIX + "/health", headers=headers)
    except httpx.HTTPError:
        return False
    return reply.status_code == 200


class ApiProcess:
    """`python -m api` como proceso hijo; sus errores quedan en `log`."""

    def __init__(self, log: Path) -> None:
        self.log = log
        self.process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        with self.log.open("wb") as errors:
            self.process = subprocess.Popen(
                api_command(),
                cwd=ROOT,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=errors,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

    def stop(self) -> None:
        """Cerrar la tubería pide un apagado limpio: la cola guarda sus parciales."""
        process, self.process = self.process, None
        if process is None or process.stdin is None:
            return
        process.stdin.close()
        try:
            process.wait(STOP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
