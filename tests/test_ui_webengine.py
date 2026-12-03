"""Navegador embebido con QtWebEngine real (marcado `webengine`).

Se omite donde Chromium no puede arrancar (p. ej. como root, sin `--no-sandbox`, que
no se usa nunca). Se ejecuta en el PC de Kev con `pytest -m webengine`.
"""

import os
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from ui.browser.adblock import AD_DOMAINS

pytestmark = [
    pytest.mark.webengine,
    pytest.mark.skipif(
        hasattr(os, "geteuid") and os.geteuid() == 0,
        reason="Chromium no arranca como root sin --no-sandbox (no se usa)",
    ),
]

AD_HOST = sorted(AD_DOMAINS)[0]
PAGE = f"""<!doctype html><title>cargando</title>
<img src="http://{AD_HOST}/pixel.png">
<script>
fetch('/v/master.m3u8').catch(() => 0);
document.title = [
  MediaSource.isTypeSupported('application/vnd.apple.mpegurl'),
  document.createElement('video').canPlayType('application/vnd.apple.mpegurl'),
].join('|');
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        body = PAGE.encode() if self.path == "/" else b"#EXTM3U\n"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def site() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


def test_sniffs_media_blocks_ads_and_forces_types(
    qtbot: QtBot, site: str, tmp_path: Path
) -> None:
    from ui.browser.runtime import BrowserRuntime

    runtime = BrowserRuntime(tmp_path)
    qtbot.addWidget(runtime.view)
    seen: list[str] = []
    blocked: list[int] = []
    runtime.media.connect(lambda url, *_: seen.append(url))
    runtime.interceptor.blocked.connect(blocked.append)
    runtime.load(site)
    qtbot.waitUntil(lambda: any(u.endswith("master.m3u8") for u in seen), timeout=15000)
    qtbot.waitUntil(lambda: bool(blocked), timeout=15000)
    title: list[str] = []
    runtime.page.runJavaScript("document.title", title.append)
    qtbot.waitUntil(lambda: bool(title), timeout=5000)
    # Con el script en el mundo principal ambas respuestas deben ser verdaderas.
    assert title[0].split("|")[0] == "true"
    assert title[0].split("|")[1] == "probably"
