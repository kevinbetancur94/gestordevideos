"""Pruebas con ffmpeg y ffprobe reales sobre clips generados."""

import json
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from core.contracts import EngineError, ErrorCode
from core.postprocess.ffmpeg import RemuxCanceled, remux
from core.postprocess.verify import probe, verify

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)


def make(path: Path, *args: str) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(path)], check=True)
    return path


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("media ñ")
    video = ("-f", "lavfi", "-i", "testsrc=size=128x96:rate=25:duration=6")
    audio = ("-f", "lavfi", "-i", "sine=duration=6")
    clips = {
        "video": make(folder / "v.mp4", *video, "-c:v", "mpeg4"),
        "audio": make(folder / "a.m4a", *audio, "-c:a", "aac"),
        "full": make(
            folder / "full.mp4", *video, *audio, "-c:v", "mpeg4", "-c:a", "aac",
            "-movflags", "+faststart",
        ),
        "cover": make(folder / "c.jpg", *video, "-frames:v", "1"),
    }  # fmt: skip
    data = clips["full"].read_bytes()
    clips["cut"] = folder / "cut.mp4"
    clips["cut"].write_bytes(data[: len(data) // 2])
    return clips


def test_complete_file_passes(media: dict[str, Path]) -> None:
    result = verify(media["full"], 6.0, need_video=True, need_audio=True)
    assert result.height == 96 and abs(result.duration_s - 6) < 0.2


def test_site_duration_a_little_short_is_not_damage(media: dict[str, Path]) -> None:
    # El sitio anunció 5 s y el archivo dura 6 s: sobra, pero no está roto.
    assert verify(media["full"], 5.0).duration_s > 5.5
    with pytest.raises(EngineError):
        verify(media["full"], 1.0)  # muy distinto sí es sospechoso


def test_truncated_file_fails(media: dict[str, Path]) -> None:
    with pytest.raises(EngineError) as error:
        verify(media["cut"], 6.0)
    assert error.value.code is ErrorCode.INTEGRITY_FAILED


def test_missing_track_empty_and_garbage(
    media: dict[str, Path], tmp_path: Path
) -> None:
    with pytest.raises(EngineError):
        verify(media["video"], need_audio=True)
    for name, content in (("vacio.mp4", b""), ("basura.mp4", b"<html>403</html>")):
        (tmp_path / name).write_bytes(content)
        with pytest.raises(EngineError):
            verify(tmp_path / name)


def test_trim_expectations(media: dict[str, Path]) -> None:
    verify(media["full"], 100.0, trim=(94.0, None))
    verify(media["full"], None, trim=(1.0, 7.0))
    with pytest.raises(EngineError):
        verify(media["full"], 100.0, trim=(10.0, 90.0))


def test_mux_with_metadata_and_cover(media: dict[str, Path], tmp_path: Path) -> None:
    output = remux(
        [media["video"], media["audio"]],
        tmp_path / "Título ñ [1].mp4",
        {"title": 'Con "comillas"; $(no)', "artist": "Autor"},
        media["cover"],
    )
    result = verify(output, 6.0, need_video=True, need_audio=True)
    assert result.height == 96  # la carátula no cuenta como pista de video
    shown = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json",
         str(output)],
        capture_output=True, encoding="utf-8", check=True,
    )  # fmt: skip
    data = json.loads(shown.stdout)
    assert data["format"]["tags"]["title"] == 'Con "comillas"; $(no)'
    assert any(s["disposition"]["attached_pic"] for s in data["streams"])
    assert list(tmp_path.iterdir()) == [output]


def test_mkv_cover_and_audio_only(media: dict[str, Path], tmp_path: Path) -> None:
    mkv = remux([media["full"]], tmp_path / "x.mkv", cover=media["cover"])
    assert probe(mkv).has_video
    m4a = remux([media["audio"]], tmp_path / "x.m4a", cover=media["cover"])
    assert not probe(m4a).has_video and probe(m4a).has_audio


def test_failure_and_cancel_leave_nothing(
    media: dict[str, Path], tmp_path: Path
) -> None:
    broken = tmp_path / "roto.mp4"
    broken.write_bytes(b"no es video")
    out = tmp_path / "salida"
    with pytest.raises(EngineError):
        remux([broken], out / "x.mp4")
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(RemuxCanceled):
        remux([media["full"]], out / "x.mp4", cancel=cancel)
    assert list(out.iterdir()) == [] and media["full"].exists()


def test_truncated_without_known_duration(
    media: dict[str, Path], tmp_path: Path
) -> None:
    with pytest.raises(EngineError) as error:
        verify(media["cut"])  # la cabecera declara 6 s y los datos no llegan
    assert error.value.code is ErrorCode.INTEGRITY_FAILED
    mkv = remux([media["full"]], tmp_path / "entero.mkv")
    data = mkv.read_bytes()
    (tmp_path / "cortado.mkv").write_bytes(data[: len(data) // 2])
    with pytest.raises(EngineError):
        verify(tmp_path / "cortado.mkv")


def test_complete_files_pass_without_known_duration(
    media: dict[str, Path], tmp_path: Path
) -> None:
    for name in ("full", "video", "audio"):
        verify(media[name])
    verify(remux([media["full"]], tmp_path / "entero.mkv"))
    # Pistas de distinta duración y una que empieza tarde: no están cortados.
    tone = ("-f", "lavfi", "-i", "sine=duration=2")
    video = ("-f", "lavfi", "-i", "testsrc=size=64x48:duration=6")
    for suffix, codec in (("mp4", "mpeg4"), ("mkv", "mpeg4"), ("webm", "libvpx")):
        short = tmp_path / f"corto.{suffix}"
        sound = "libopus" if suffix == "webm" else "aac"
        verify(make(short, *video, *tone, "-c:v", codec, "-c:a", sound))
        late = tmp_path / f"tarde.{suffix}"
        offset = ("-itsoffset", "3")
        verify(make(late, *video, *offset, *tone, "-c:v", codec, "-c:a", sound))
    subtitles = tmp_path / "s.srt"
    subtitles.write_text("1\n00:00:09,000 --> 00:00:12,000\nfin\n")
    verify(
        make(tmp_path / "subs.mkv", "-i", str(media["full"]), "-i", str(subtitles),
             "-map", "0", "-map", "1", "-c", "copy")
    )  # fmt: skip
