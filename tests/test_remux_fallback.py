"""Fallos hallados con el banco A en Windows."""

import sys
import threading
from pathlib import Path

import pytest

from core.contracts import DownloadSpec, EngineError, ErrorCode
from core.engine.download import YtDlpEngine
from core.engine.parse import classify_error

# Imita a yt-dlp: forzar el contenedor falla; sin forzarlo queda el original.
FAKE = """
import sys
from pathlib import Path

args = sys.argv[1:]
folder = Path(args[args.index("--paths") + 1])
(folder / "media.webm").write_bytes(b"x" * 10)
if "--remux-video" in args:
    (folder / "media.mp4").write_bytes(b"roto" * 100)
    print("[VideoRemuxer] Remuxing video from webm to mp4")
    print("ERROR: Postprocessing: " + MESSAGE)
    sys.exit(1)
"""


def engine(tmp_path: Path, message: str) -> YtDlpEngine:
    script = tmp_path / "fake.py"
    script.write_text(f"MESSAGE = {message!r}\n{FAKE}", encoding="utf-8")
    return YtDlpEngine([sys.executable, str(script)], ffmpeg="ffmpeg")


def run(tmp_path: Path, message: str) -> list[Path]:
    spec = DownloadSpec(url="https://a.test/clip.webm")
    return engine(tmp_path, message).download(
        spec, tmp_path / "work", lambda progress: None, threading.Event()
    )


def test_keeps_original_container_when_remux_fails(tmp_path: Path) -> None:
    files = run(tmp_path, "Conversion failed!")
    assert [f.name for f in files] == ["media.webm"]


def test_full_disk_during_remux_is_not_hidden(tmp_path: Path) -> None:
    with pytest.raises(EngineError) as caught:
        run(tmp_path, "No space left on device")
    assert caught.value.code is ErrorCode.DISK_FULL


def test_missing_page_is_not_a_network_failure() -> None:
    missing = (
        "ERROR: [generic] x: Unable to download webpage: HTTP Error 404: Not Found"
    )
    assert classify_error(missing) is ErrorCode.UNSUPPORTED_URL
    fragment = "ERROR: unable to download video data: HTTP Error 404: Not Found"
    assert classify_error(fragment) is ErrorCode.NETWORK
