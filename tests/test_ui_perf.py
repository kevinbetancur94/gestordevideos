"""Rendimiento de la lista (anexo §15 y §17): 20 trabajos a 4 y a 10 eventos/s.

Se mide en tiempo real: la latencia máxima del bucle de eventos debe quedar por
debajo de 100 ms y cada tarjeta debe refrescarse como mucho 4 veces por
segundo, lleguen los eventos que lleguen.
"""

import time
from collections import Counter
from collections.abc import Iterator

import pytest
from card_samples import PROGRESS, download
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from core.api_schema import ProgressEvent
from ui import fonts, shell, theme
from ui.anim import AnimationClock
from ui.state import DownloadListModel
from ui.views.downloads import DownloadsView
from ui.widgets.download_card import DownloadCard

JOBS = 20
SECONDS = 3.0
LATENCY_LIMIT_S = 0.100
MAX_REFRESH_PER_S = 4
PROBE_MS = 10


@pytest.fixture(autouse=True)
def _style(qapp: QApplication) -> Iterator[None]:
    fonts.load()
    shell.setup(qapp)
    yield
    theme.set_theme(theme.DARK)


def run(
    qtbot: QtBot, hertz: int, monkeypatch: pytest.MonkeyPatch
) -> tuple[float, Counter[str]]:
    """Devuelve la mayor espera del bucle y los refrescos de cada tarjeta."""
    refreshes: Counter[str] = Counter()
    original = DownloadCard.update_from

    def counted(card: DownloadCard, item, samples=()):  # type: ignore[no-untyped-def]
        refreshes[item.id] += 1
        original(card, item, samples)

    monkeypatch.setattr(DownloadCard, "update_from", counted)
    model = DownloadListModel()
    view = DownloadsView(model, AnimationClock())
    qtbot.addWidget(view)
    view.resize(1000, 700)
    view.show()
    ids = [f"j{n:02}" for n in range(JOBS)]
    model.load([download(id) for id in ids])
    refreshes.clear()  # lo que importa es lo que cause el progreso

    sent = {"n": 0}

    def feed() -> None:
        sent["n"] += 1
        bytes_ = 1_000_000 * sent["n"]
        speed = 12_000_000.0 + (sent["n"] % 7) * 500_000
        progress = PROGRESS.model_copy(
            update={"downloaded_bytes": bytes_, "speed_bps": speed}
        )
        for id in ids:
            model.apply(ProgressEvent(id=id, progress=progress))

    worst = {"gap": 0.0, "last": time.perf_counter()}

    def probe() -> None:
        now = time.perf_counter()
        worst["gap"] = max(worst["gap"], now - worst["last"] - PROBE_MS / 1000)
        worst["last"] = now

    feeder, watcher = QTimer(), QTimer()
    feeder.timeout.connect(feed)
    watcher.timeout.connect(probe)
    feeder.start(round(1000 / hertz))
    watcher.start(PROBE_MS)
    worst["last"] = time.perf_counter()
    qtbot.wait(int(SECONDS * 1000))
    feeder.stop()
    watcher.stop()
    assert sent["n"] >= hertz * SECONDS * 0.7, "el generador de eventos no avanzó"
    return worst["gap"], refreshes


def test_20_jobs_at_4_hz_keep_the_event_loop_responsive(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    gap, refreshes = run(qtbot, 4, monkeypatch)
    assert gap < LATENCY_LIMIT_S, f"bucle bloqueado {gap * 1000:.0f} ms"
    assert len(refreshes) == JOBS


def test_stress_20_jobs_at_10_hz_refresh_each_card_at_most_4_per_second(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    gap, refreshes = run(qtbot, 10, monkeypatch)
    assert gap < LATENCY_LIMIT_S, f"bucle bloqueado {gap * 1000:.0f} ms"
    assert len(refreshes) == JOBS
    most = max(refreshes.values())
    # Un margen de uno: la ventana de 3 s puede abarcar un refresco más.
    assert most <= MAX_REFRESH_PER_S * SECONDS + 1, f"{most} refrescos en {SECONDS} s"
    assert most >= 2, "las tarjetas no se refrescaron"
