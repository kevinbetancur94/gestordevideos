"""Pruebas del análisis con yt-dlp, con un binario simulado."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from core.auth.cookies import CookieJar
from core.contracts import EngineError, ErrorCode, RequestContext
from core.engine.parse import classify_error, parse_info
from core.engine.ytdlp import YtDlpAnalyzer

# Datos inventados con la forma de una salida real de yt-dlp 2026.11.23.
SAMPLE: dict[str, Any] = {
    "id": "123",
    "title": "Corto de prueba ñ",
    "extractor_key": "Demo",
    "duration": 634.5,
    "subtitles": {"es": [], "en": []},
    "_has_drm": None,
    "formats": [
        {"format_id": "0", "ext": "webm", "protocol": "https", "height": 240,
         "vcodec": "vp9", "acodec": "opus", "tbr": 383, "filesize_approx": 3000},
        {"format_id": "1", "ext": "mov", "protocol": "https", "height": 360,
         "vcodec": "mp4v", "acodec": "none", "video_ext": "mov"},
        {"format_id": "3", "ext": "mpd", "protocol": "https", "height": 1080,
         "tbr": -1, "filesize_approx": -79319},
        {"format_id": "source", "ext": "webm", "protocol": "https",
         "height": 2250, "filesize": 5000, "tbr": None},
    ],
}  # fmt: skip

# Binario simulado: guarda argumentos y cookies, y responde según la URL.
FAKE = """
import json, pathlib, sys
here, args = pathlib.Path(__file__).parent, sys.argv[1:]
(here / "args.json").write_text(json.dumps(args))
if "--cookies" in args:
    path = pathlib.Path(args[args.index("--cookies") + 1])
    (here / "seen.txt").write_text(path.read_text())
if "fallo" in args[-1]:
    sys.exit("ERROR: HTTP Error 403 en https://cdn.test/a?token=SECRETO")
print("no es json" if "roto" in args[-1] else (here / "out.json").read_text())
"""


@pytest.fixture
def fake(tmp_path: Path) -> list[str]:
    (tmp_path / "fake.py").write_text(FAKE)
    (tmp_path / "out.json").write_text(json.dumps(SAMPLE))
    return [sys.executable, str(tmp_path / "fake.py")]


def test_parse_real_shapes() -> None:
    info = parse_info(SAMPLE, "https://example.com/v")
    assert [v.id for v in info.variants] == ["0", "1", "source"]
    low, silent, source = info.variants
    assert low.bitrate_bps == 383_000 and low.size_bytes == 3000
    assert silent.has_video and not silent.has_audio
    assert source.has_video and source.has_audio and source.bitrate_bps is None
    assert info.subtitles == ["en", "es"] and not info.drm and not info.is_live


def test_parse_playlist_and_drm() -> None:
    entries = [{"url": "https://e.test/1", "title": "uno"}, None]
    playlist = parse_info({"id": "p", "entries": entries}, "https://e.test/p")
    assert [e.url for e in playlist.entries] == ["https://e.test/1"]
    locked = {"format_id": "a", "ext": "mp4", "has_drm": True}
    assert parse_info({"id": "x", "formats": [locked]}, "https://e.test/x").drm


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("ERROR: Unsupported URL: https://e.test", ErrorCode.UNSUPPORTED_URL),
        ("ERROR: This video is DRM protected", ErrorCode.DRM),
        ("ERROR: Sign in to confirm", ErrorCode.LOGIN_REQUIRED),
        ("WARNING: timed out\nERROR: HTTP Error 410", ErrorCode.TOKEN_EXPIRED),
        ("algo raro", ErrorCode.UNKNOWN),
    ],
)
def test_classify_error(message: str, code: ErrorCode) -> None:
    assert classify_error(message) is code


def test_analyze_passes_safe_arguments(fake: list[str], tmp_path: Path) -> None:
    jar = CookieJar(tmp_path / "jar.txt")
    context = RequestContext(
        cookie=SecretStr("sid=SECRETO"), referer="https://example.com/"
    )
    info = YtDlpAnalyzer(fake, jar).analyze("https://example.com/v", context)
    assert info.title == "Corto de prueba ñ"
    args = json.loads((tmp_path / "args.json").read_text())
    assert args[0] == "--ignore-config" and args[-1] == "https://example.com/v"
    assert "Referer:https://example.com/" in args
    assert not any("SECRETO" in arg for arg in args)
    assert "sid\tSECRETO" in (tmp_path / "seen.txt").read_text()
    assert not Path(args[args.index("--cookies") + 1]).exists()
    assert jar.domains() == []  # la cookie manual no entra en la jarra


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("https://e.test/fallo", ErrorCode.FORBIDDEN_REFERER),
        ("https://e.test/roto", ErrorCode.UNKNOWN),
        ("file:///etc/passwd", ErrorCode.UNSUPPORTED_URL),
        ("--exec=algo", ErrorCode.UNSUPPORTED_URL),
    ],
)
def test_analyze_errors(fake: list[str], url: str, code: ErrorCode) -> None:
    with pytest.raises(EngineError) as error:
        YtDlpAnalyzer(fake).analyze(url)
    assert error.value.code is code
    assert "SECRETO" not in error.value.detail


def test_missing_binary(tmp_path: Path) -> None:
    with pytest.raises(EngineError) as error:
        YtDlpAnalyzer([str(tmp_path / "no-existe")]).analyze("https://e.test/")
    assert error.value.code is ErrorCode.YTDLP_MISSING


def test_truncated_download_retries_are_network_and_m3u8_url_is_manifest() -> None:
    from core.engine.parse import classify_error, is_manifest_file

    stderr = (
        "ERROR:\n"
        "[download] Got error: 173444 bytes read, 2096938506 more expected. "
        "Giving up after 10 retries\n"
    )
    assert classify_error(stderr) is ErrorCode.NETWORK
    assert is_manifest_file(
        {"ext": "mp4", "protocol": "https", "url": "https://cdn.test/v.m3u8?tok=1"}
    )
    assert not is_manifest_file(
        {"ext": "mp4", "protocol": "m3u8_native", "url": "https://cdn.test/v.m3u8"}
    )
