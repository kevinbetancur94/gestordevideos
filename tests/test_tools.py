"""Búsqueda de herramientas: lo empaquetado antes que el PATH."""

import os
import stat
import sys
from pathlib import Path

import pytest

from core import tools

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="ejecutables de sh")


def make(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("#!/bin/sh\necho ok\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def test_env_folder_wins_over_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = make(tmp_path / "propia", "herramienta-x")
    other = make(tmp_path / "path", "herramienta-x")
    monkeypatch.setenv("PATH", f"{other.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv(tools.ENV_DIR, str(own.parent))
    assert tools.locate("herramienta-x") == str(own)


def test_falls_back_to_the_path_and_then_to_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(tools.ENV_DIR, raising=False)
    only_path = make(tmp_path / "path", "herramienta-y")
    monkeypatch.setenv("PATH", str(only_path.parent))
    assert tools.locate("herramienta-y") == str(only_path)
    assert tools.locate("herramienta-que-no-existe") is None


def test_frozen_app_looks_in_its_own_bin_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(tools.ENV_DIR, raising=False)
    exe = tmp_path / "app" / "descargador"
    exe.parent.mkdir()
    exe.write_text("")
    bundled = make(exe.parent / "bin", "herramienta-z")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert tools.locate("herramienta-z") == str(bundled)


def test_seed_copies_the_bundled_ytdlp_only_when_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exe = tmp_path / "app" / "descargador"
    exe.parent.mkdir()
    exe.write_text("")
    make(exe.parent / "bin", "yt-dlp")
    data = tmp_path / "datos"
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert tools.seed_ytdlp() is True
    assert (data / "descargador" / "bin" / "yt-dlp").is_file()
    assert tools.seed_ytdlp() is False  # ya está: no pisa una versión actualizada
