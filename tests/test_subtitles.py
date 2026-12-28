"""Pruebas unitarias para el generador de subtítulos en español."""

from pathlib import Path

import pytest

from core import subtitles


def test_parse_and_format_srt() -> None:
    raw = (
        "\ufeff1\n"
        "00:00:01,000 --> 00:00:03,500\n"
        "Hello world\n"
        "\n"
        "2\n"
        "00:00:04,000 --> 00:00:06,000\n"
        "Line one\n"
        "Line two\n"
    )
    cues = subtitles.parse_srt(raw)
    assert len(cues) == 2
    assert cues[0].timing == "00:00:01,000 --> 00:00:03,500"
    assert cues[0].text == "Hello world"
    assert cues[1].text == "Line one\nLine two"
    formatted = subtitles.format_srt(cues)
    assert "1\n00:00:01,000 --> 00:00:03,500\nHello world" in formatted


def test_detect_language() -> None:
    stderr = "whisper_full_with_state: auto-detected language: en (p = 0.99)"
    assert subtitles.detect_language(stderr) == "en"
    assert subtitles.detect_language("auto-detected language: ES") == "es"
    assert subtitles.detect_language("sin idioma") == ""


def test_translate_lines_batch_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_batch(text: str, target: str = "es") -> str:
        assert target == "es"
        return text.replace("Hello", "Hola").replace("Bye", "Adiós")

    monkeypatch.setattr(subtitles, "_translate_request", fake_batch)
    assert subtitles.translate_lines(["Hello", "Bye"]) == ["Hola", "Adiós"]

    # Si el lote pierde el separador, cae a línea por línea sin desalinear
    calls: list[str] = []

    def bad_batch(text: str, target: str = "es") -> str:
        calls.append(text)
        if "|||" in text:
            return "sin separador"
        return f"ES:{text}"

    monkeypatch.setattr(subtitles, "_translate_request", bad_batch)
    assert subtitles.translate_lines(["One", "Two"]) == ["ES:One", "ES:Two"]
    assert len(calls) == 3


def test_generate_spanish_srt_missing_file(tmp_path: Path) -> None:
    with pytest.raises(subtitles.SubtitleError):
        subtitles.generate_spanish_srt(tmp_path / "no-existe.mp4", tmp_path)
