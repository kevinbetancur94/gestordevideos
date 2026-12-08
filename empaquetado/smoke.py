"""Prueba del instalable ya construido: herramientas, interfaz y API, sin la red.

Uso: `python empaquetado/smoke.py dist/descargador`. Sale con 1 si algo falla.
Corre con un HOME temporal, así que no toca la configuración de nadie.
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

WINDOWS = sys.platform == "win32"
EXE = "descargador.exe" if WINDOWS else "descargador"
SUFFIX = ".exe" if WINDOWS else ""
PREFIX, AUTH, ORIGIN = "/api/v1", "X-Auth-Token", "app://descargador"


def isolated_env(home: Path) -> dict[str, str]:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.pop(key, None)
    if WINDOWS:
        env.update(APPDATA=str(home / "roaming"), LOCALAPPDATA=str(home / "local"),
                   USERPROFILE=str(home))  # fmt: skip
    else:
        env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
                   XDG_DATA_HOME=str(home / "data"))  # fmt: skip
    return env


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def tool_problems(app: Path) -> list[str]:
    problems = []
    for name, flag in (("ffmpeg", "-version"), ("ffprobe", "-version"),
                       ("yt-dlp", "--version")):  # fmt: skip
        path = app / "bin" / f"{name}{SUFFIX}"
        try:
            done = subprocess.run([str(path), flag], capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as error:
            problems.append(f"{name}: no se pudo ejecutar ({error})")
            continue
        if done.returncode:
            problems.append(f"{name}: terminó con {done.returncode}")
    return problems


def ui_problems(app: Path, env: dict[str, str]) -> list[str]:
    try:
        done = subprocess.run(
            [str(app / EXE), "--smoke-ui"], env=env, capture_output=True, timeout=180
        )
    except subprocess.TimeoutExpired:
        return ["interfaz: tiempo agotado"]
    if done.returncode:
        return [f"interfaz: {done.stderr.decode(errors='replace')[-300:]}"]
    return []


def find_token(home: Path) -> str | None:
    for path in home.rglob("api.json"):
        return str(json.loads(path.read_text())["token"])
    return None


def _stderr_tail(server: "subprocess.Popen[bytes]") -> str:
    """Lo último que escribió el servidor, para saber por qué no arrancó."""
    if server.poll() is None:
        server.kill()
    if server.stderr is None:
        return ""
    text = server.stderr.read().decode(errors="replace")
    return f"\n{text[-1500:]}" if text.strip() else ""


def _missing(health: dict[str, object]) -> list[str]:
    keys = ("ytdlp_version", "ffmpeg_version", "ffprobe_version")
    return [k for k in keys if not health.get(k)]


def api_problems(app: Path, env: dict[str, str], home: Path) -> list[str]:
    port = free_port()
    server = subprocess.Popen(
        [str(app / EXE), "--servir-api", "--puerto", str(port), "--vigilar-stdin"],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    health: dict[str, object] = {}
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            token = find_token(home)
            if token:
                request = urllib.request.Request(
                    f"http://127.0.0.1:{port}{PREFIX}/health",
                    headers={AUTH: token, "Origin": ORIGIN},
                )
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                try:
                    with opener.open(request, timeout=3) as reply:
                        health = json.load(reply)
                    if not _missing(health):  # las versiones se detectan después
                        break
                except OSError:
                    pass
            time.sleep(0.5)
        else:
            if not health:
                return ["API: no respondió a tiempo" + _stderr_tail(server)]
    finally:
        if server.stdin:
            server.stdin.close()
        try:
            server.wait(20)
        except subprocess.TimeoutExpired:
            server.kill()
    missing = _missing(health)
    if not missing:
        return []
    shown = (
        sorted(p.name for p in (app / "bin").glob("*"))
        if (app / "bin").is_dir()
        else "sin bin"
    )
    return [f"API: la salud no ve {', '.join(missing)}; salud={health}; bin={shown}"]


def check(app: Path) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="descargador-smoke-") as folder:
        home = Path(folder)
        env = isolated_env(home)
        return tool_problems(app) + ui_problems(app, env) + api_problems(app, env, home)


def main() -> int:
    app = Path(sys.argv[1]).resolve()
    problems = check(app)
    for problem in problems:
        print(f"FALLO {problem}", file=sys.stderr)
    print("instalable en verde" if not problems else f"{len(problems)} problema(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
