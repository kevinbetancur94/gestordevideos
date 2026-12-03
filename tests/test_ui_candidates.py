"""Piezas de la vista Capturar que no necesitan QtWebEngine."""

from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtCore import QDateTime
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

import strings
from core.api_schema import Candidate
from core.auth.cookies import CookieJar
from ui import fonts, shell
from ui.anim import AnimationClock
from ui.browser.adblock import is_ad_host
from ui.browser.cookies import CookieMirror
from ui.widgets.candidate_panel import CandidatePanel, best_of
from ui.widgets.candidate_row import CandidateRow, details, host_of

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def cand(id: str = "c1", **extra: object) -> Candidate:
    base: dict[str, object] = {
        "id": id,
        "url": f"https://cdn.example.com/{id}/master.m3u8",
        "page_url": "https://pagina.test/ver",
        "kind": "hls",
        "status": "valid",
        "max_height": 1080,
        "bandwidth_bps": 4_500_000,
        "variant_count": 3,
        "captured_at": NOW,
        "expires_at": None,
    }
    return Candidate.model_validate(base | extra)


def cookie(
    name: str,
    value: str,
    domain: str,
    path: str = "/",
    secure: bool = False,
    days: int | None = 30,
) -> QNetworkCookie:
    item = QNetworkCookie(name.encode(), value.encode())
    item.setDomain(domain)
    item.setPath(path)
    item.setSecure(secure)
    if days is not None:
        item.setExpirationDate(
            QDateTime.fromSecsSinceEpoch(int(NOW.timestamp()) + days * 86400)
        )
    return item


@pytest.mark.parametrize(
    ("host", "blocked"),
    [
        ("doubleclick.net", True),
        ("ads.exoclick.com", True),
        ("A.B.JUICYADS.COM", True),
        ("example.com", False),
        ("notdoubleclick.net", False),  # el sufijo debe ser un dominio entero
        ("", False),
    ],
)
def test_adblock_matches_whole_domains(host: str, blocked: bool) -> None:
    assert is_ad_host(host) is blocked


def test_cookie_header_follows_browser_rules() -> None:
    mirror = CookieMirror()
    mirror.add(cookie("sid", "abc", ".site.test"))
    mirror.add(cookie("solo", "1", "www.site.test"))
    mirror.add(cookie("seguro", "2", ".site.test", secure=True))
    mirror.add(cookie("ruta", "3", ".site.test", path="/admin"))
    mirror.add(cookie("vieja", "4", ".site.test", days=-1))
    mirror.add(cookie("sesion", "5", ".site.test", days=None))
    header = mirror.header_for("http://www.site.test/video/1", NOW)
    assert header == "sid=abc; solo=1; sesion=5"
    secure = mirror.header_for("https://cdn.site.test/x", NOW)
    assert secure == "sid=abc; seguro=2; sesion=5"  # subdominio solo con punto inicial
    assert mirror.header_for("https://otro.test/", NOW) is None
    assert "ruta=3" in (mirror.header_for("https://site.test/admin/x", NOW) or "")


def test_cookie_mirror_updates_and_removes() -> None:
    mirror = CookieMirror()
    mirror.add(cookie("a", "1", "x.test"))
    mirror.add(cookie("a", "2", "x.test"))  # mismo nombre: reemplaza
    assert len(mirror) == 1 and mirror.header_for("http://x.test/", NOW) == "a=2"
    mirror.remove(cookie("a", "2", "x.test"))
    assert len(mirror) == 0


def test_netscape_export_is_importable_by_the_shared_jar(tmp_path: object) -> None:
    from pathlib import Path

    mirror = CookieMirror()
    mirror.add(cookie("sid", "SECRETO", ".site.test", secure=True))
    mirror.add(cookie("sesion", "9", "www.site.test", days=None))
    text = mirror.netscape()
    assert text.startswith("# Netscape HTTP Cookie File")
    jar = CookieJar(Path(str(tmp_path)) / "cookies.txt")
    jar.import_text(text)
    domains = {d.domain: d.count for d in jar.domains()}
    assert domains == {"site.test": 1, "www.site.test": 1}


@pytest.fixture
def widgets(qapp: QApplication) -> None:
    fonts.load()
    shell.setup(qapp)


def test_details_line_has_height_rate_variants_and_countdown() -> None:
    soon = cand(expires_at=NOW + timedelta(seconds=492))
    line = details(soon, NOW)
    assert "1080p" in line and "4.5 Mb/s" in line and "3 variantes" in line
    assert strings.UI_CAND_EXPIRES.format(time="8:12") in line
    assert strings.UI_CAND_EXPIRES.format(time="").strip() not in details(cand(), NOW)
    assert "caduca" not in details(
        cand(status="expired", expires_at=NOW + timedelta(hours=1)), NOW
    )
    assert (
        details(cand(max_height=None, bandwidth_bps=None, variant_count=1), NOW) == ""
    )


def test_host_of_never_raises() -> None:
    assert host_of("https://cdn.example.com/a/b.m3u8") == "cdn.example.com"
    assert host_of("http://[") == "http://["


@pytest.mark.parametrize(
    ("status", "can_download", "shows_button", "shows_reason"),
    [
        ("probing", False, True, False),
        ("valid", True, True, False),
        ("forbidden", False, True, True),
        ("expired", False, True, True),
        ("drm", False, False, True),
    ],
)
def test_row_by_status(
    widgets: None,
    qtbot: QtBot,
    status: str,
    can_download: bool,
    shows_button: bool,
    shows_reason: bool,
) -> None:
    row = CandidateRow(cand(status=status))
    qtbot.addWidget(row)
    row.show()
    assert row.get.isEnabled() is can_download
    assert row.get.isVisible() is shows_button
    assert row.reason.isVisible() is shows_reason
    assert row.pill.label == strings.UI_CAND_STATES[status]
    assert row.copy_button.isVisible()  # copiar siempre se puede
    assert row.property("dim") is (status in ("drm", "expired"))


def test_row_emits_ids(widgets: None, qtbot: QtBot) -> None:
    row = CandidateRow(cand("zz"))
    qtbot.addWidget(row)
    row.show()
    with qtbot.waitSignal(row.download) as got:
        row.get.click()
    assert got.args == ["zz"]
    with qtbot.waitSignal(row.copy) as copied:
        row.copy_button.click()
    assert copied.args == ["zz"]


def test_best_prefers_masters_then_bandwidth() -> None:
    plain = cand("a", variant_count=1, bandwidth_bps=9_000_000)
    small = cand("b", variant_count=2, bandwidth_bps=1_000_000)
    big = cand("c", variant_count=2, bandwidth_bps=3_000_000)
    assert best_of([plain, small, big]) is big
    assert best_of([plain]) is plain
    assert best_of([cand(status="drm"), cand("x", status="forbidden")]) is None
    assert best_of([]) is None


def test_panel_flow(widgets: None, qtbot: QtBot) -> None:
    panel = CandidatePanel(AnimationClock())
    qtbot.addWidget(panel)
    panel.resize(360, 600)
    panel.show()
    assert (
        panel.empty.isVisible()
        and not panel.best.isEnabled()
        and not panel.wipe.isEnabled()
    )
    announced: list[int] = []
    panel.new_valid.connect(lambda: announced.append(1))
    panel.show_candidate(cand("a", status="probing"))
    assert panel.scroller.isVisible() and panel.empty.isHidden() and announced == []
    panel.show_candidate(cand("a", status="valid"))
    panel.show_candidate(cand("a", status="valid"))  # igual: no vuelve a avisar
    assert announced == [1] and panel.valid_count() == 1 and len(panel.rows) == 1
    assert panel.best.isEnabled()
    panel.show_candidate(cand("b", variant_count=5, bandwidth_bps=9_000_000))
    with qtbot.waitSignal(panel.download) as got:
        panel.best.click()
    assert got.args == ["b"]
    panel.show_candidate(cand("a", status="expired"))
    assert panel.valid_count() == 1
    with qtbot.waitSignal(panel.clear):
        panel.wipe.click()


def test_panel_set_all_and_clear(widgets: None, qtbot: QtBot) -> None:
    panel = CandidatePanel(AnimationClock())
    qtbot.addWidget(panel)
    announced: list[int] = []
    panel.new_valid.connect(lambda: announced.append(1))
    panel.set_all([cand("a"), cand("b", status="drm")])
    assert len(panel.rows) == 2 and announced == []  # al conectar no se avisa
    panel.set_all([cand("c")])
    assert list(panel.rows) == ["c"]
    panel.clear_all()
    assert not panel.rows and not panel.best.isEnabled()


def test_error_status_row_explains_and_blocks_download(qapp: QApplication) -> None:
    row = CandidateRow(cand(status="error"))
    assert row.pill.label == strings.UI_CAND_STATES["error"]
    assert row.reason.text() == strings.UI_CAND_ERROR
    assert not row.get.isEnabled()


def test_header_pulses_once_on_new_valid_and_clock_rests(qapp: QApplication) -> None:
    clock = AnimationClock()
    panel = CandidatePanel(clock)
    panel.show()
    assert not clock.is_running()
    panel.show_candidate(cand("p1", status="valid"))
    assert panel.title.is_pulsing() and clock.is_running()
    panel.title.tick(2000)
    assert not panel.title.is_pulsing() and not clock.is_running()
    panel.show_candidate(cand("p1", status="valid"))  # el mismo: no vuelve a pulsar
    assert not panel.title.is_pulsing()
    panel.close()
