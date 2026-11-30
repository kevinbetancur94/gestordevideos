"""Calidades de un análisis y su chip (anexo §9)."""

import dataclasses
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

import strings
from core.contracts import MediaInfo, Preset, Variant
from ui import analysis, fonts, formatting, shell, theme
from ui.analysis import Block, codec_name, preset_enabled
from ui.metrics import Metrics
from ui.widgets.quality_chip import QualityChip


def video(id: str, height: int, **extra: object) -> Variant:
    base: dict[str, object] = {
        "id": id,
        "has_video": True,
        "has_audio": False,
        "height": height,
        "video_codec": "avc1.640028",
        "size_bytes": 120_000_000,
    }
    return Variant.model_validate(base | extra)


def sound(id: str, **extra: object) -> Variant:
    base: dict[str, object] = {
        "id": id,
        "has_video": False,
        "has_audio": True,
        "audio_codec": "mp4a.40.2",
        "bitrate_bps": 128_000,
        "size_bytes": 4_000_000,
    }
    return Variant.model_validate(base | extra)


def info(*variants: Variant, **extra: object) -> MediaInfo:
    base: dict[str, object] = {
        "url": "https://a.test/v",
        "engine": "ytdlp",
        "title": "Paseo",
        "variants": list(variants),
    }
    return MediaInfo.model_validate(base | extra)


@pytest.mark.parametrize(
    ("code", "name"),
    [
        ("avc1.640028", "H.264"),
        ("vp09.00.40.08", "VP9"),
        ("av01.0.08M.08", "AV1"),
        ("hvc1.1.6.L93", "H.265"),
        ("mp4a.40.2", "AAC"),
        ("opus", "Opus"),
        ("rareza.1", "RAREZA"),
        ("none", ""),
        (None, ""),
    ],
)
def test_codec_names(code: str | None, name: str) -> None:
    assert codec_name(code) == name


def test_labels_for_video_and_audio() -> None:
    clear = video("v", 1080)
    [choice] = analysis.video_choices(info(clear))
    assert choice.text == "1080p · H.264"
    assert choice.size == strings.UI_VARIANT_SIZE.format(
        size=formatting.size(120_000_000)
    )
    assert choice.label == f"{choice.text} · {choice.size}"
    [fast] = analysis.video_choices(info(video("w", 720, fps=60.0, size_bytes=None)))
    assert fast.text == "720p · H.264 · 60 fps" and fast.size == ""
    [slow] = analysis.video_choices(info(video("x", 480, fps=24.0)))
    assert "fps" not in slow.text
    [track] = analysis.audio_choices(info(sound("a", language="es")))
    assert track.text == "es · AAC · 128 kbps"
    [plain] = analysis.audio_choices(info(sound("b")))
    assert plain.text.startswith(strings.UI_VARIANT_AUDIO)


def test_video_choices_are_sorted_and_the_best_is_marked() -> None:
    found = analysis.video_choices(
        info(video("lo", 480), video("hi", 2160), video("mid", 1080), sound("a"))
    )
    assert [c.variant.id for c in found] == ["hi", "mid", "lo"]
    assert [c.best for c in found] == [True, False, False]


def test_best_skips_what_cannot_be_chosen() -> None:
    locked = video("hi", 2160, accessible=False)
    secret = video("drm", 1440, drm=True)
    found = analysis.video_choices(info(locked, secret, video("ok", 1080)))
    by_id = {c.variant.id: c for c in found}
    assert by_id["hi"].blocked is Block.LOGIN and not by_id["hi"].selectable
    assert by_id["drm"].blocked is Block.DRM
    assert by_id["ok"].best and by_id["ok"].selectable
    assert not by_id["hi"].best


def test_whole_media_with_drm_blocks_every_variant() -> None:
    found = analysis.video_choices(info(video("a", 1080), video("b", 720), drm=True))
    assert all(c.blocked is Block.DRM and not c.best for c in found)


def test_audio_row_marks_a_best_only_without_video() -> None:
    mixed = info(video("v", 720), sound("a1", bitrate_bps=64_000), sound("a2"))
    assert [c.best for c in analysis.audio_choices(mixed)] == [False, False]
    only = info(sound("a1", bitrate_bps=64_000), sound("a2"))
    found = analysis.audio_choices(only)
    assert [c.variant.id for c in found] == ["a2", "a1"] and found[0].best


def test_presets_need_their_track() -> None:
    assert preset_enabled(info(), Preset.AUDIO)  # sin lista de variantes: todo vale
    no_audio = info(video("v", 720))
    assert not preset_enabled(no_audio, Preset.AUDIO)
    assert preset_enabled(no_audio, Preset.VIDEO) and preset_enabled(
        no_audio, Preset.BEST
    )
    only_audio = info(sound("a"))
    assert not preset_enabled(only_audio, Preset.VIDEO)
    assert set(analysis.PRESET_LABELS) == set(analysis.PRESETS)


@pytest.fixture(autouse=True)
def _style(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield
    theme.set_theme(theme.DARK)


def chip(
    qtbot: QtBot, variant: Variant, others: tuple[Variant, ...] = (), **meta: object
) -> QualityChip:
    """El chip de `variant` dentro de un análisis que también tiene `others`."""
    media = info(variant, *others, **meta)
    picks = analysis.video_choices(media) + analysis.audio_choices(media)
    widget = QualityChip(next(c for c in picks if c.variant.id == variant.id))
    qtbot.addWidget(widget)
    widget.show()
    return widget


def pixel(widget: QWidget, x: int, y: int) -> QColor:
    image = widget.grab().toImage()
    ratio = image.devicePixelRatio()
    return QColor(image.pixelColor(QPoint(int(x * ratio), int(y * ratio))))


def test_chip_geometry_tag_and_accessible_name(qtbot: QtBot) -> None:
    best = chip(qtbot, video("v", 1080))
    assert best.height() == Metrics.CHIP_H
    assert best.width() == best.sizeHint().width()
    assert best.tag == strings.UI_BEST
    assert best.accessibleName() == best.choice.label
    locked = chip(qtbot, video("v", 1080, drm=True))
    assert locked.tag == strings.UI_BLOCK_DRM and not locked.isEnabled()
    login = chip(qtbot, video("v", 1080, accessible=False))
    assert login.tag == strings.UI_BLOCK_LOGIN
    plain = chip(qtbot, sound("a"), (video("v", 720),))
    assert plain.tag == ""
    assert plain.width() == plain.sizeHint().width()


def test_enabled_chip_toggles_and_blocked_one_does_not(qtbot: QtBot) -> None:
    open_one = chip(qtbot, video("v", 1080))
    QTest.mouseClick(open_one, Qt.MouseButton.LeftButton, pos=QPointF(8, 8).toPoint())
    assert open_one.isChecked()
    shut = chip(qtbot, video("v", 1080, drm=True))
    QTest.mouseClick(shut, Qt.MouseButton.LeftButton, pos=QPointF(8, 8).toPoint())
    assert not shut.isChecked()


def test_best_has_an_accent_border_and_selection_fills(qtbot: QtBot) -> None:
    best = chip(qtbot, video("v", 1080))
    other = chip(qtbot, video("w", 720), (video("z", 2160),))
    middle = Metrics.CHIP_H // 2
    assert pixel(best, 1, middle).red() > pixel(other, 1, middle).red() + 40
    inside = (6, 6)
    before = pixel(other, *inside).name().lower()
    other.setChecked(True)
    assert (
        pixel(other, *inside).name().lower() == theme.DARK.bg_elevated.lower() != before
    )


def test_chip_follows_the_theme_without_rebuilding(qtbot: QtBot) -> None:
    widget = chip(qtbot, video("v", 1080))
    widget.setChecked(True)
    assert pixel(widget, 6, 6).name().lower() == theme.DARK.bg_elevated.lower()
    theme.set_theme(dataclasses.replace(theme.DARK, bg_elevated="#223344"))
    QApplication.processEvents()
    assert pixel(widget, 6, 6).name().lower() == "#223344"
