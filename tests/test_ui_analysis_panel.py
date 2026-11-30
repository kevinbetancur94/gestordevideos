"""Panel de análisis: qué muestra, qué pide y dónde se coloca."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

import strings
from core.contracts import DownloadSpec, ErrorCode, MediaInfo, Preset, Variant
from ui import fonts, shell, theme
from ui.anim import AnimationClock
from ui.metrics import Metrics
from ui.state import DownloadListModel
from ui.views.downloads import DownloadsView

URL = "https://a.test/video"


@pytest.fixture(autouse=True)
def _style(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield
    theme.set_theme(theme.DARK)


def variant(id: str, height: int, codec: str = "avc1.64", **more: object) -> Variant:
    return Variant.model_validate(
        {"id": id, "has_video": True, "has_audio": False, "height": height}
        | {"video_codec": codec}
        | more
    )


def media(**more: object) -> MediaInfo:
    base: dict[str, object] = {
        "url": URL,
        "engine": "yt-dlp",
        "title": "<b>Un título</b>",
        "uploader": "Alguien",
        "duration_s": 100.0,
        "subtitles": ["es", "en"],
        "variants": [
            variant("720", 720, bitrate_bps=2_000_000),
            variant("1080low", 1080, bitrate_bps=3_000_000),
            variant("1080", 1080, bitrate_bps=4_000_000),
            variant("drm", 2160, drm=True),
        ],
    }
    return MediaInfo.model_validate(base | more)


def make(qtbot: QtBot, width: int = 1300) -> DownloadsView:
    view = DownloadsView(DownloadListModel(), AnimationClock())
    qtbot.addWidget(view)
    view.resize(width, 700)
    view.show()
    return view


def asked(view: DownloadsView) -> list[DownloadSpec]:
    sent: list[DownloadSpec] = []
    view.panel.download.connect(sent.append)
    return sent


def test_untouched_panel_leaves_everything_to_the_settings(qtbot: QtBot) -> None:
    view = make(qtbot)
    sent = asked(view)
    panel = view.panel
    panel.show_loading(URL)
    assert not panel.accept.isEnabled()
    panel.show_info(URL, media(), "/descargas")
    assert panel.title.text() == "<b>Un título</b>"
    assert panel.title.textFormat() is Qt.TextFormat.PlainText
    assert list(panel.form.chips) == ["drm", "1080", "1080low", "720"]
    assert panel.form.chips["1080"].tag == strings.UI_BEST
    assert not panel.form.chips["drm"].isEnabled()
    panel.accept.click()
    assert sent[0].model_fields_set == {"url"}
    assert panel.isHidden()


def test_choices_reach_the_request(qtbot: QtBot) -> None:
    view = make(qtbot)
    sent = asked(view)
    panel = view.panel
    panel.show_info(URL, media(), "/descargas")
    panel.form.chips["720"].click()
    assert panel.form.presets.current is None
    panel.form.chips["720"].click()  # soltarla vuelve a «Mejor»
    assert panel.form.variant is None and panel.form.presets.current == "best"
    panel.form.chips["720"].click()
    panel.form.checks["es"].setChecked(True)
    panel.form.format.setCurrentText("mkv")
    panel.form.name.setText(" mi video ")
    panel.submit()
    spec = sent[-1]
    assert (spec.variant_id, spec.subtitle_ids, spec.container, spec.filename) == (
        "720",
        ["es"],
        "mkv",
        "mi video",
    )

    panel.show_info(URL, media(), "/descargas")
    panel.form.chips["720"].click()
    assert not panel.form.presets.buttons["audio"].isEnabled()  # no hay pista de audio
    sound = Variant(id="a", has_video=False, has_audio=True)
    panel.show_info(URL, media(variants=[variant("720", 720), sound]), "/descargas")
    panel.form.chips["720"].click()
    panel.form.presets.buttons["audio"].click()
    assert panel.form.variant is None and not panel.form.chips["720"].isChecked()
    panel.form.format.setCurrentText("mp3")
    panel.submit()
    spec = sent[-1]
    assert spec.preset is Preset.AUDIO and spec.audio_format == "mp3"
    assert spec.variant_id is None and "container" not in spec.model_fields_set


def test_long_unbroken_text_does_not_widen_the_panel(qtbot: QtBot) -> None:
    view = make(qtbot)
    view.panel.show_info(URL + "x" * 400, media(title="y" * 400), "/z" * 200)
    QApplication.processEvents()
    assert view.panel.width() == Metrics.PANEL_W
    assert view.panel.accept.geometry().right() < view.panel.width()
    assert view.panel.title.width() < view.panel.width()


def test_drm_cannot_be_downloaded(qtbot: QtBot) -> None:
    view = make(qtbot)
    sent = asked(view)
    view.panel.show_info(URL, media(drm=True), "")
    assert not view.panel.accept.isEnabled()
    assert view.panel.notice.text() == strings.UI_ERRORS[ErrorCode.DRM]
    view.panel.submit()
    assert not sent


def test_failed_analysis_can_still_be_queued(qtbot: QtBot) -> None:
    view = make(qtbot)
    sent = asked(view)
    view.panel.show_error(URL, ErrorCode.LOGIN_REQUIRED)
    assert view.panel.accept.text() == strings.UI_DOWNLOAD_ANYWAY
    view.panel.accept.click()
    assert sent[0].model_fields_set == {"url"}


def test_keys_cancel_and_download(qtbot: QtBot) -> None:
    view = make(qtbot)
    sent = asked(view)
    dropped: list[str] = []
    view.panel.canceled.connect(dropped.append)
    view.activateWindow()
    qtbot.waitActive(view)
    view.bar.field.setFocus()
    view.panel.show_info(URL, media(), "")
    QApplication.processEvents()
    QTest.keyClick(view.bar.field, Qt.Key.Key_Escape)
    assert dropped == [URL] and view.panel.isHidden()
    view.panel.show_info(URL, media(), "")
    QApplication.processEvents()
    QTest.keyClick(
        view.bar.field, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier
    )
    assert len(sent) == 1


@pytest.mark.parametrize(
    ("width", "panel_width", "pushes"),
    [(1300, 400, True), (1200, 360, True), (1100, 360, False)],
)
def test_pushes_or_covers_by_window_width(
    qtbot: QtBot, width: int, panel_width: int, pushes: bool
) -> None:
    view = make(qtbot, width)
    layout = view.layout()
    assert layout
    view.panel.show_loading(URL)
    assert view.panel.width() == panel_width
    margin = layout.contentsMargins().right()
    assert margin == Metrics.XL + (panel_width if pushes else 0)
    assert view.side.scrim.isHidden() is pushes
    qtbot.waitUntil(lambda: view.panel.x() == width - panel_width, timeout=2000)
    view.panel.close_panel()
    assert layout.contentsMargins().right() == Metrics.XL
    assert view.side.scrim.isHidden()
