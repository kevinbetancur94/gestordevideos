"""Endpoints de actualización de la propia aplicación."""

from collections.abc import Callable
from pathlib import Path

from api.backend import ApiProblem
from core.api_schema import AppUpdate
from core.buildinfo import VERSION
from core.contracts import ErrorCode
from core.updater import app as updater
from core.updater.ytdlp import UpdateError


class AppUpdateEndpoints:
    """Mezcla de `RealBackend`. Los tres pasos son sustituibles en pruebas."""

    app_manifest: Callable[[], updater.Manifest] = staticmethod(updater.read_manifest)
    app_download: Callable[[updater.Manifest], Path] = staticmethod(updater.download)
    app_launch: Callable[[Path], None] = staticmethod(updater.launch)

    def _read_status(self) -> tuple[updater.Manifest, AppUpdate]:
        try:
            manifest = self.app_manifest()
        except UpdateError as error:
            raise ApiProblem(409, str(error), ErrorCode.NETWORK) from None
        status = AppUpdate(
            current=VERSION,
            latest=manifest.version,
            available=updater.is_newer(manifest.version, VERSION),
            notes=manifest.notes,
        )
        return manifest, status

    def app_update(self) -> AppUpdate:
        """Consulta si hay una versión más nueva; no cambia nada."""
        return self._read_status()[1]

    def apply_app_update(self) -> AppUpdate:
        """Baja, comprueba y lanza el instalador; el cliente debe cerrar la app."""
        # Con descargas en curso o en cola se actualiza igual: al cerrarse la app lo
        # activo vuelve a la cola (`Database.recover`) y sigue al reabrirla.
        manifest, status = self._read_status()
        if not status.available:
            raise ApiProblem(409, "ya tienes la última versión", ErrorCode.NETWORK)
        try:
            installer = self.app_download(manifest)
            self.app_launch(installer)
        except UpdateError as error:
            raise ApiProblem(409, str(error), ErrorCode.NETWORK) from None
        return status
