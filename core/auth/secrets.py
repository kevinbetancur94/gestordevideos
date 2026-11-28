"""Secretos de cada descarga (cookie manual y proxy con contraseña).

La base de datos solo guarda la versión sin secretos; el resto va a un archivo
por descarga dentro del directorio de configuración, con los mismos permisos
que la jarra de cookies.
"""

import json
import re
from pathlib import Path

from pydantic import SecretStr

from core.auth.cookies import _write_private
from core.contracts import DownloadSpec

_JOB_ID = re.compile(r"[0-9a-f]{32}")


def public_proxy(proxy: str | None) -> str | None:
    """El proxy sin `usuario:contraseña@`."""
    if proxy is None:
        return None
    scheme, separator, rest = proxy.rpartition("://")
    return scheme + separator + rest.rpartition("@")[2]


def strip_secrets(spec: DownloadSpec) -> DownloadSpec:
    """Copia apta para la base de datos."""
    context = spec.context.model_copy(
        update={"cookie": None, "proxy": public_proxy(spec.context.proxy)}
    )
    return spec.model_copy(update={"context": context})


class SecretStore:
    """Un archivo protegido por descarga que tenga algo que ocultar."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def _path(self, job_id: str) -> Path:
        if not _JOB_ID.fullmatch(job_id):
            raise ValueError("identificador de descarga no válido")
        return self.folder / f"{job_id}.json"

    def save(self, job_id: str, spec: DownloadSpec) -> None:
        """Guarda los secretos del pedido original, o borra los anteriores."""
        data: dict[str, str] = {}
        if spec.context.cookie:
            data["cookie"] = spec.context.cookie.get_secret_value()
        if spec.context.proxy != public_proxy(spec.context.proxy):
            data["proxy"] = str(spec.context.proxy)
        if data:
            _write_private(self._path(job_id), json.dumps(data))
        else:
            self.delete(job_id)

    def restore(self, job_id: str, spec: DownloadSpec) -> DownloadSpec:
        """Devuelve el pedido leído de la base con sus secretos repuestos."""
        try:
            data = json.loads(self._path(job_id).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return spec
        update: dict[str, object] = {}
        if "cookie" in data:
            update["cookie"] = SecretStr(data["cookie"])
        if "proxy" in data:
            update["proxy"] = data["proxy"]
        context = spec.context.model_copy(update=update)
        return spec.model_copy(update={"context": context})

    def delete(self, job_id: str) -> None:
        """Borra los secretos, al completar o eliminar la descarga."""
        self._path(job_id).unlink(missing_ok=True)
