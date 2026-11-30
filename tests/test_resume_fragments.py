"""Reanudar tras una pausa no continúa fragmentos a medias (HTTP 416)."""

from pathlib import Path

from core.engine.download import drop_half_fragments


def test_only_half_downloaded_fragments_are_removed(tmp_path: Path) -> None:
    keep = [
        "media.mp4.part",  # lo ya unido
        "media.mp4.ytdl",  # por dónde iba
        "media.mp4.part-Frag7",  # fragmento entero
        "media.webm.part",  # descarga directa a medias: se continúa
        "media.jpg",
    ]
    drop = ["media.mp4.part-Frag5.part", "media.f137.mp4.part-Frag12.part"]
    for name in keep + drop:
        (tmp_path / name).write_bytes(b"x")
    drop_half_fragments(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(keep)
