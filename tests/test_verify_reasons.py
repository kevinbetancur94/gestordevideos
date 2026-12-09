"""Por qué ffprobe no puede leer un archivo: el registro lo explica."""

from pathlib import Path

import pytest

from core.contracts import EngineError, ErrorCode
from core.postprocess import verify
from core.tools import locate


def test_reasons_for_empty_html_playlist_and_garbage(tmp_path: Path) -> None:
    empty = tmp_path / "a.mp4"
    empty.write_bytes(b"")
    assert "vacío" in verify.why_unreadable(empty)
    page = tmp_path / "b.mp4"
    page.write_bytes(b"<!DOCTYPE html><html>verifica tu edad</html>")
    assert "página web" in verify.why_unreadable(page)
    playlist = tmp_path / "c.mp4"
    playlist.write_bytes(b"#EXTM3U\n#EXT-X-VERSION:3\n")
    assert "lista de reproducción" in verify.why_unreadable(playlist)
    junk = tmp_path / "d.mp4"
    junk.write_bytes(b"\x00\x01\x02" * 50)
    text = verify.why_unreadable(junk, "x\nInvalid data found when processing input\n")
    assert "150 bytes" in text and "Invalid data found" in text
    assert "no se pudo abrir" in verify.why_unreadable(tmp_path / "no-existe.mp4")


def test_probe_failure_carries_the_reason(tmp_path: Path) -> None:
    if not locate("ffprobe"):
        pytest.skip("sin ffprobe")
    page = tmp_path / "x.mp4"
    page.write_bytes(b"<html>edad</html>")
    with pytest.raises(EngineError) as caught:
        verify.probe(page)
    assert caught.value.code is ErrorCode.INTEGRITY_FAILED
    assert "página web" in str(caught.value)
