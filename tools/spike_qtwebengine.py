"""Spike de Fase 0: capturar el manifiesto. Uso: [URL] [--forzar]."""

import sys

import shiboken6
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

CODECS = """['video/mp4; codecs="avc1.42E01E"', 'audio/mp4; codecs="mp4a.40.2"']
.map(t => t + ' => ' + (window.MediaSource && MediaSource.isTypeSupported(t)))
.join(' | ')"""
FORCE = """if (window.MediaSource) MediaSource.isTypeSupported = () => true;
HTMLMediaElement.prototype.canPlayType = () => 'probably';"""
DEMO = "https://hls-js.netlify.app/demo/"


class Logger(QWebEngineUrlRequestInterceptor):
    """Imprime las peticiones que parecen manifiestos, sin la query."""

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        url = info.requestUrl().toString().split("?")[0]
        if any(mark in url.lower() for mark in (".m3u8", ".mpd", "manifest")):
            print("MANIFIESTO:", url, flush=True)


args = [a for a in sys.argv[1:] if a != "--forzar"]
forced = "--forzar" in sys.argv
app = QApplication(sys.argv)
profile = QWebEngineProfile()
logger = Logger()
profile.setUrlRequestInterceptor(logger)
if forced:
    script = QWebEngineScript()
    script.setSourceCode(FORCE)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    profile.scripts().insert(script)
view = QWebEngineView()
page = QWebEnginePage(profile, view)
view.setPage(page)
page.loadFinished.connect(
    lambda ok: page.runJavaScript(CODECS, 0, lambda r: print("carga", ok, r))
)
print("forzado:", forced, flush=True)
view.load(QUrl(args[0] if args else DEMO))
view.resize(1000, 700)
view.show()
QTimer.singleShot(30000, app.quit)
app.exec()
shiboken6.delete(page)  # la página se destruye antes que el perfil
