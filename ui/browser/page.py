"""Página del navegador: sin ventanas nuevas y con el soporte de formatos forzado."""

from PySide6.QtCore import QObject, Signal
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript

# Hace que la página ofrezca HLS/DASH aunque el códec no exista en este Chromium.
FORCE_TYPES = """
(() => {
  const yes = (t) => /mpegurl|dash\\+xml|mp4|webm|avc1|mp4a|vp0?9|av01/i.test(t || '');
  const is = MediaSource.isTypeSupported.bind(MediaSource);
  MediaSource.isTypeSupported = (t) => yes(t) || is(t);
  const can = HTMLMediaElement.prototype.canPlayType;
  HTMLMediaElement.prototype.canPlayType = function (t) {
    return yes(t) ? 'probably' : can.call(this, t);
  };
})();
"""
SCRIPT_NAME = "gestor-force-types"


def force_types_script() -> QWebEngineScript:
    script = QWebEngineScript()
    script.setName(SCRIPT_NAME)
    script.setSourceCode(FORCE_TYPES)
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setRunsOnSubFrames(True)
    return script


class CapturePage(QWebEnginePage):
    """Descarta `window.open` y cuenta los intentos. No hay QWebChannel."""

    popup_blocked = Signal(int)

    def __init__(
        self, profile: QWebEngineProfile, parent: QObject | None = None
    ) -> None:
        super().__init__(profile, parent)
        self.popups = 0
        if not profile.scripts().find(SCRIPT_NAME):  # una sola vez por perfil
            profile.scripts().insert(force_types_script())

    def createWindow(  # type: ignore[override]  # None = sin ventana
        self, kind: QWebEnginePage.WebWindowType
    ) -> QWebEnginePage | None:
        self.popups += 1
        self.popup_blocked.emit(self.popups)
        return None
