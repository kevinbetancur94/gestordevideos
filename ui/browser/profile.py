"""Perfil del navegador embebido: separado del sistema y con lo mínimo activo.

El sandbox de Chromium queda activo (nunca se pasa `--no-sandbox`). Las cookies
persisten en el directorio de la aplicación, no en el perfil del sistema.
"""

from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings

STORAGE_NAME = "browser"
Attr = QWebEngineSettings.WebAttribute


def make_profile(base: Path, parent: QObject | None = None) -> QWebEngineProfile:
    """Perfil con nombre propio, almacenamiento privado y sin autoplay."""
    folder = base / STORAGE_NAME
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    profile = QWebEngineProfile(STORAGE_NAME, parent)
    profile.setPersistentStoragePath(str(folder / "storage"))
    profile.setCachePath(str(folder / "cache"))
    profile.setPersistentCookiesPolicy(
        QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
    )
    profile.setSpellCheckEnabled(False)
    settings = profile.settings()
    settings.setAttribute(Attr.PlaybackRequiresUserGesture, True)
    settings.setAttribute(Attr.JavascriptCanOpenWindows, False)
    settings.setAttribute(Attr.AllowWindowActivationFromJavaScript, False)
    settings.setAttribute(Attr.PluginsEnabled, False)
    return profile
