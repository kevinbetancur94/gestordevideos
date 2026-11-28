"""Herramienta de los bancos de URLs, con un yt-dlp simulado."""

import shutil
import sys
from pathlib import Path

import pytest
from test_queue import clip  # noqa: F401  (es un fixture)

from core.api_schema import Settings
from core.storage import config
from tools.probar_banco import extractors_for, main, parse_bank

FAKE = """
import sys
args = sys.argv[1:]
if "--version" in args:
    print("2000.01.01")
elif "--list-extractors" in args:
    print("Beeg\\nChaturbate\\nVimeo\\nvimeo:album")
elif "login" in args[-1]:
    sys.exit("ERROR: Sign in to confirm")
elif "--skip-download" not in args or "--simulate" not in args:
    sys.exit("ERROR: faltan opciones")
elif ("perfil" in args[-1]) != ("--flat-playlist" in args):
    sys.exit("ERROR: lista mal tratada")
"""


def test_parse_bank() -> None:
    text = "# c\n\nhttps://a.test/x|y | video | yt-dlp | nota\n"
    [entry] = parse_bank(text)
    assert (entry.number, entry.category, entry.expected) == (3, "video", "yt-dlp")
    with pytest.raises(ValueError):
        parse_bank("sin separadores")


def test_extractor_names() -> None:
    names = ["Vimeo", "vimeo:album", "Beeg", "VimeoPro"]
    assert extractors_for("https://www.vimeo.com/1", names) == ["Vimeo", "vimeo:album"]


def test_summary_hides_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.setenv(name, str(tmp_path / "config"))
    (tmp_path / "fake.py").write_text(FAKE)
    bank = tmp_path / "banco.txt"
    bank.write_text(
        "https://a.test/titulo-privado | video | yt-dlp\n"
        "https://a.test/perfil | perfil | yt-dlp\n"
        "https://b.test/login | video | yt-dlp\n"
        "https://chaturbate.com/sala | en vivo | sniffer\n"
    )
    command = [sys.executable, str(tmp_path / "fake.py")]
    assert main([str(bank)], command) == 1
    out = capsys.readouterr().out
    assert out.count("OK") == 2 and "login_required" in out
    assert "Chaturbate" in out and "titulo-privado" not in out
    assert main([str(bank), "--solo", "1"], command) == 0
    assert main([str(tmp_path / "no-existe")], command) == 2


DOWNLOADER = """
import json, pathlib, shutil, sys
args = sys.argv[1:]
if "--version" in args:
    print("2000.01.01")
elif "--dump-single-json" in args:
    print(json.dumps({"id": "x", "title": "T", "extractor_key": "Fake",
                      "formats": [{"format_id": "1", "acodec": "none"}]}))
elif "--paths" in args:
    if "caido" in args[-1]:
        sys.exit("ERROR: Unsupported URL")
    folder = pathlib.Path(args[args.index("--paths") + 1])
    shutil.copy(pathlib.Path(__file__).with_name("clip.mp4"), folder / "media.mp4")
"""


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)
def test_download_mode(
    tmp_path: Path,
    clip: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in ("XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.setenv(name, str(tmp_path / "config"))
    offline = Settings(download_dir="x", allow_private_networks=True)
    monkeypatch.setattr(config, "default_settings", lambda: offline.model_copy())
    (tmp_path / "fake.py").write_text(DOWNLOADER)
    shutil.copy(clip, tmp_path / "clip.mp4")
    bank = tmp_path / "banco.txt"
    bank.write_text(
        "https://a.test/v | video | yt-dlp\nhttps://b.test/caido | video | yt-dlp\n"
    )
    out = tmp_path / "salida"
    command = [sys.executable, str(tmp_path / "fake.py")]
    assert main([str(bank), "--descargar", str(out)], command) == 1
    text = capsys.readouterr().out
    assert "completada" in text and "unsupported_url" in text
    assert list(out.rglob("*.mp4"))
    assert not (tmp_path / "config" / "descargador" / "descargas.db").exists()
