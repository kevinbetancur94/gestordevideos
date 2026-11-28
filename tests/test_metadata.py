"""Pruebas de nombres de archivo y metadatos."""

import json
from pathlib import Path

import pytest

from core.auth.cookies import Cookie
from core.contracts import DuplicatePolicy, MediaInfo
from core.metadata.files import place_files, public_url, write_info
from core.metadata.naming import (
    NamingError,
    build_stem,
    check_template,
    clean,
    resolve_duplicate,
    truncate,
    with_suffix,
)

TEMPLATE = "{autor_o_estudio}/{titulo} [{id}]"


def values(title: str, author: str | None = "Autor") -> dict[str, str | None]:
    return {"titulo": title, "autor_o_estudio": author, "id": "abc123"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("a/b\\c:d*e", "a b c d e"),
        ("..", "desconocido"),
        ("CON", "_CON"),
        ("lpt1.txt", "_lpt1.txt"),
        ("Fin... ", "Fin"),
        ("clip.m3u8?token=SECRETO&e=1", "clip.m3u8"),
        (None, "desconocido"),
        ("Canción ñ", "Canción ñ"),
    ],
)
def test_clean(raw: str | None, expected: str) -> None:
    assert clean(raw) == expected


def test_stem_stays_inside_base(tmp_path: Path) -> None:
    stem = build_stem(tmp_path, TEMPLATE, values("../../etc/passwd", ".."))
    assert stem.is_relative_to(tmp_path) and ".." not in stem.parts
    assert stem.parent.name == "desconocido" and stem.name.endswith("[abc123]")


@pytest.mark.parametrize(
    "template",
    ["/abs/{id}", "C:\\x\\{id}", "a/../{id}", "{otro}", "{id.x}", "{id!r}", "{id", ""],
)
def test_bad_templates(template: str) -> None:
    with pytest.raises(NamingError):
        check_template(template)


def test_truncates_by_bytes_keeping_id(tmp_path: Path) -> None:
    assert truncate("ññññ", 5) == "ññ"
    stem = build_stem(tmp_path, TEMPLATE, values("ñ" * 500, "é" * 500), windows=False)
    assert len((stem.name + ".info.json").encode()) <= 255
    assert len(stem.parent.name.encode()) <= 255 and stem.name.endswith(" [abc123]")


def test_windows_path_limit(tmp_path: Path) -> None:
    base = Path("C:/Users/alguien/Videos/descargas")
    stem = build_stem(base, TEMPLATE, values("t" * 400, "a" * 200), windows=True)
    assert len(str(with_suffix(stem, ".zh-Hans-CN.vtt"))) <= 240
    assert stem.name.endswith("[abc123]")
    with pytest.raises(NamingError):
        build_stem(Path("C:/" + "x" * 220), TEMPLATE, values("t"), windows=True)


def test_duplicate_policies(tmp_path: Path) -> None:
    stem = tmp_path / "Cap. 1 [x]"
    assert resolve_duplicate(stem, ".mp4", DuplicatePolicy.SKIP) == stem
    with_suffix(stem, ".mp4").write_text("x")
    assert resolve_duplicate(stem, ".mp4", DuplicatePolicy.SKIP) is None
    assert resolve_duplicate(stem, ".mp4", DuplicatePolicy.OVERWRITE) == stem
    renamed = resolve_duplicate(stem, ".mp4", DuplicatePolicy.RENAME)
    assert renamed and renamed.name == "Cap. 1 [x] (2)"


def test_place_files(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    sources = [work / "media.mp4", work / "media.es.vtt"]
    for source in sources:
        source.write_text("x")
    placed = place_files(sources, tmp_path / "Autor" / "V. 2 [id]")
    assert [p.name for p in placed] == ["V. 2 [id].mp4", "V. 2 [id].es.vtt"]
    assert all(p.exists() for p in placed) and list(work.iterdir()) == []
    assert not list(tmp_path.rglob("*.part"))


def test_info_json_has_no_secrets(tmp_path: Path) -> None:
    info = MediaInfo(
        url="https://yo:SECRETO@e.test/watch?v=abc&token=SECRETO",
        engine="yt-dlp",
        title="Título",
    )
    cookie = Cookie(".e.test", "sid", "SECRETO", subdomains=True)
    path = write_info(tmp_path / "v [abc]", info, [cookie], "720p")
    text = path.read_text("utf-8")
    assert "SECRETO" not in text
    data = json.loads(text)
    assert data["cookies_used"] == {"e.test": ["sid"]}
    assert data["url"] == "https://e.test/watch?v=abc&token=***"


def test_media_urls_hide_every_parameter() -> None:
    hidden = public_url("https://cdn.test/a/master.m3u8?x=SECRETO&y=SECRETO")
    assert "SECRETO" not in hidden
