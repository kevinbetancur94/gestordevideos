"""Pruebas de la descarga con un yt-dlp simulado."""

import os
import sys
import threading
import time
from pathlib import Path

import pytest

from core.contracts import (
    DownloadEngine,
    DownloadSpec,
    EngineError,
    ErrorCode,
    Preset,
    Progress,
    RequestContext,
)
from core.engine.download import DownloadCanceled, YtDlpEngine
from core.engine.options import download_args, format_args, parse_progress

# Simula progreso, archivos, un fallo y un proceso hijo que no termina.
FAKE = """
import pathlib, subprocess, sys, time
args = sys.argv[1:]
folder = pathlib.Path(args[args.index("--paths") + 1])
print("PROGRESO|50|100|NA|1000.0|2|1|4|0.5", flush=True)
if "fallo" in args[-1]:
    print("ERROR: HTTP Error 410 https://c.test/x?t=SECRETO")
    sys.exit(1)
if "lento" in args[-1]:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    (folder / "media.mp4.part").write_text(str(child.pid))
    time.sleep(60)
(folder / "media.es.vtt").write_text("x")
(folder / "media.mp4").write_text("x" * 100)
(folder / "media.f1.part").write_text("x")
"""


def engine(tmp_path: Path) -> YtDlpEngine:
    (tmp_path / "fake.py").write_text(FAKE)
    return YtDlpEngine([sys.executable, str(tmp_path / "fake.py")], ffmpeg="ffmpeg")


def spec(url: str = "https://e.test/v") -> DownloadSpec:
    return DownloadSpec(url=url)


def test_download_reports_progress_and_files(tmp_path: Path) -> None:
    seen: list[Progress] = []
    motor: DownloadEngine = engine(tmp_path)
    files = motor.download(spec(), tmp_path / "job", seen.append, threading.Event())
    assert [f.name for f in files] == ["media.mp4", "media.es.vtt"]
    assert seen[0].downloaded_bytes == 50 and seen[0].total_bytes == 100
    assert seen[0].segments_total == 4


def test_failure_is_classified_and_redacted(tmp_path: Path) -> None:
    with pytest.raises(EngineError) as error:
        engine(tmp_path).download(
            spec("https://e.test/fallo"),
            tmp_path / "job",
            lambda p: None,
            threading.Event(),
        )
    assert error.value.code is ErrorCode.TOKEN_EXPIRED
    assert "SECRETO" not in error.value.detail


def _alive(pid: int) -> bool:
    try:
        # En Linux un proceso muerto sin recoger queda como zombi (estado Z).
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


def test_cancel_keeps_part_and_kills_children(tmp_path: Path) -> None:
    cancel = threading.Event()
    part = tmp_path / "job" / "media.mp4.part"

    def stop_when_started() -> None:
        while not (part.exists() and part.read_text()):
            time.sleep(0.05)
        cancel.set()

    threading.Thread(target=stop_when_started, daemon=True).start()
    started = time.monotonic()
    with pytest.raises(DownloadCanceled):
        engine(tmp_path).download(
            spec("https://e.test/lento"), tmp_path / "job", lambda p: None, cancel
        )
    assert time.monotonic() - started < 30
    assert part.exists()
    if sys.platform != "win32" and os.path.isdir("/proc"):
        time.sleep(0.5)
        assert not _alive(int(part.read_text()))


def test_presets() -> None:
    audio = format_args(DownloadSpec(url="u", preset=Preset.AUDIO, audio_format="mp3"))
    assert audio[-2:] == ["--audio-format", "mp3"]
    capped = format_args(DownloadSpec(url="u", preset=Preset.P720))
    assert capped[:2] == ["-S", "lang,res:720,fps,hdr:12,vcodec:h264,acodec:aac"]
    best = format_args(DownloadSpec(url="u"))
    assert best[1].startswith("lang,res,") and "vcodec:h264" in best[1]
    mkv = format_args(DownloadSpec(url="u", preset=Preset.P720, container="mkv"))
    assert mkv[:2] == ["-S", "res:720"]
    assert "-S" not in format_args(DownloadSpec(url="u", container="mkv"))
    chosen = format_args(DownloadSpec(url="u", variant_id="137", container="webm"))
    assert "137+ba/137" in chosen and "--remux-video" not in chosen


def test_options() -> None:
    request = DownloadSpec(
        url="u",
        trim_start_s=5,
        subtitle_ids=["es"],
        context=RequestContext(rate_limit_bps=1000),
    )
    args = download_args(request, fragments=6)
    assert "*5.0-inf" in args and "--abort-on-unavailable-fragments" in args
    assert args[args.index("--concurrent-fragments") + 1] == "6"
    assert args[args.index("--limit-rate") + 1] == "1000"


@pytest.mark.parametrize(
    "bad",
    [
        {"variant_id": "--exec"},
        {"variant_id": "1/b"},
        {"subtitle_ids": ["es,all"]},
        {"playlist_items": "1:3"},
        {"trim_start_s": 9.0, "trim_end_s": 3.0},
    ],
)
def test_rejects_bad_input(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        download_args(DownloadSpec.model_validate({"url": "u", **bad}))


def test_progress_ignores_noise_and_unknowns() -> None:
    assert parse_progress("[download] 5%") is None
    progress = parse_progress("PROGRESO|10|NA|NA|NA|NA|NA|NA|NA")
    assert progress and progress.total_bytes is None and progress.speed_bps is None


def test_requires_ffmpeg(tmp_path: Path) -> None:
    motor = engine(tmp_path)
    motor.ffmpeg = None
    with pytest.raises(EngineError) as error:
        motor.download(spec(), tmp_path, lambda p: None, threading.Event())
    assert error.value.code is ErrorCode.FFMPEG_MISSING


def test_hls_redirect_url_picks_best_stream_for_preset(tmp_path: Path) -> None:
    from core.engine.download import hls_redirect_url

    fake = tmp_path / "media.mp4"
    fake.write_text(
        "#EXTM3U\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=640x360\n"
        "https://cdn.test/360.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=1280x720\n"
        "https://cdn.test/720.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=2400000,RESOLUTION=1920x1080\n"
        "https://cdn.test/1080.m3u8\n",
        encoding="utf-8",
    )
    assert hls_redirect_url([fake], Preset.BEST) == "https://cdn.test/1080.m3u8"
    assert hls_redirect_url([fake], Preset.P720) == "https://cdn.test/720.m3u8"
    fake.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    assert hls_redirect_url([fake], Preset.BEST) is None


def test_impersonate_detection_and_aria2c_arg_stripping() -> None:
    from core.engine.download import without_downloader
    from core.engine.ytdlp import needs_impersonate

    assert needs_impersonate(EngineError(ErrorCode.NETWORK, "HTTP Error 403"))
    assert needs_impersonate(EngineError(ErrorCode.UNKNOWN, "Cloudflare challenge"))
    assert not needs_impersonate(EngineError(ErrorCode.NETWORK, "HTTP Error 404"))
    assert not needs_impersonate(EngineError(ErrorCode.UNSUPPORTED_URL, "403"))
    stripped = without_downloader(
        [
            "yt-dlp",
            "--downloader",
            "aria2c",
            "--downloader",
            "dash,m3u8:native",
            "--downloader-args",
            "aria2c:-x 8",
            "https://a.test/v",
        ]
    )
    assert stripped == ["yt-dlp", "https://a.test/v"]


def test_social_media_detection_and_browser_cookie_fallback() -> None:
    from core.engine.options import is_social
    from core.engine.parse import classify_error
    from core.engine.ytdlp import browser_cookies_failed, without_browser_cookies

    assert is_social("https://vm.tiktok.com/ZM6abc/")
    assert is_social("https://www.instagram.com/reel/ABC123/")
    assert is_social("https://fb.watch/xyz/")
    assert is_social("https://x.com/user/status/123")
    assert not is_social("https://www.eporner.com/video-1/")

    args = ["yt-dlp", "--cookies-from-browser", "chrome", "https://a.test/v"]
    err = EngineError(ErrorCode.UNKNOWN, "Could not copy Chrome cookie database")
    assert browser_cookies_failed(args, err)
    assert without_browser_cookies(args) == ["yt-dlp", "https://a.test/v"]
    assert (
        classify_error("ERROR: Instagram sent an empty media response")
        is ErrorCode.LOGIN_REQUIRED
    )


def test_threads_html_parser_extracts_mp4_title_and_thumb() -> None:
    from core.engine import threads

    assert threads.is_threads("https://www.threads.com/share/DszYHeLBD")
    assert threads.is_threads("https://www.threads.net/@u/post/123")
    assert not threads.is_threads("https://www.instagram.com/reel/123")
    html = (
        '<meta property="og:title" content="Usuario en Threads" />'
        '<meta property="og:image" content="https://cdn.test/t.jpg" />'
        '"video_versions":[{"type":101,"url":"https:\\/\\/cdn.test\\/v.mp4?a=1"}]'
    )
    found = threads.parse_html(html)
    assert found is not None
    assert found.mp4_url == "https://cdn.test/v.mp4?a=1"
    assert found.title == "Usuario en Threads"
    assert found.thumbnail == "https://cdn.test/t.jpg"
