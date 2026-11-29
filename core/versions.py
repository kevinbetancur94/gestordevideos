"""Versión de las herramientas externas."""

import subprocess


def tool_version(path: str | None, flag: str) -> str | None:
    """Primera línea que imprime la herramienta, o `None` si no responde."""
    if not path:
        return None
    try:
        done = subprocess.run(
            [path, flag], capture_output=True, encoding="utf-8", timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = done.stdout.strip().splitlines()
    return lines[0][:80] if done.returncode == 0 and lines else None
