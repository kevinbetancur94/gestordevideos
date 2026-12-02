"""Estado del primer arranque: qué falta por hacer y qué instrucciones dar.

Sin widgets. La aceptación del aviso legal es cosa de la interfaz, no de la API,
y se guarda en el mismo `QSettings` que el tamaño de la ventana; así el contrato
no cambia. Si algún día el aviso cambia de fondo, se sube `LEGAL_VERSION` y se
vuelve a pedir.
"""

import sys
from dataclasses import dataclass

from PySide6.QtCore import QSettings

import strings
from core.api_schema import Health

LEGAL_VERSION = 1
LEGAL_KEY = "primer_arranque/aviso_legal"


def needs_onboarding(store: QSettings) -> bool:
    """Falta aceptar el aviso (o el aviso vigente es más nuevo que el aceptado)."""
    try:
        accepted = int(str(store.value(LEGAL_KEY, 0)))
    except ValueError:
        accepted = 0
    return accepted < LEGAL_VERSION


def mark_done(store: QSettings) -> None:
    """Recuerda que el aviso vigente ya fue aceptado."""
    store.setValue(LEGAL_KEY, LEGAL_VERSION)
    store.sync()


def install_hint(platform: str = sys.platform) -> str:
    """Cómo instalar ffmpeg en esta plataforma."""
    if platform == "win32":
        return strings.UI_OB_INSTALL_WIN
    if platform == "darwin":
        return strings.UI_OB_INSTALL_MAC
    return strings.UI_OB_INSTALL_LINUX


@dataclass(frozen=True)
class Tools:
    """Versiones de ffmpeg y ffprobe, o `None` si no aparecen."""

    ffmpeg: str | None
    ffprobe: str | None

    @property
    def ok(self) -> bool:
        """Están las dos: sin ellas no se puede unir, convertir ni comprobar."""
        return self.ffmpeg is not None and self.ffprobe is not None

    @property
    def missing(self) -> list[str]:
        """Nombres de lo que falta."""
        found = {"ffmpeg": self.ffmpeg, "ffprobe": self.ffprobe}
        return [name for name, version in found.items() if version is None]


def tools_of(health: Health) -> Tools:
    """Las herramientas según la salud de la API."""
    return Tools(health.ffmpeg_version, health.ffprobe_version)
