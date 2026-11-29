"""Ajustes, cookies y candidatos del backend real."""

from pathlib import Path

from api.backend import ApiProblem
from core.api_schema import (
    Candidate,
    CandidateIn,
    CookieDomain,
    Download,
    Settings,
)
from core.auth.cookies import CookieError, CookieJar
from core.contracts import DownloadEngine
from core.engine.download import YtDlpEngine
from core.metadata.naming import NamingError, check_template
from core.queue.worker import Worker
from core.storage import config
from core.storage.paths import Paths

_SNIFFER_PENDING = "el sniffer llega en la subfase 2c"


class ConfigEndpoints:
    """Parte del backend que no toca la cola."""

    paths: Paths
    worker: Worker
    engine: DownloadEngine
    jar: CookieJar

    # --- ajustes y cookies

    def get_settings(self) -> Settings:
        """Ajustes en uso."""
        return self.worker.settings

    def put_settings(self, settings: Settings) -> Settings:
        """Valida, guarda y aplica a lo que empiece desde ahora."""
        try:
            check_template(settings.filename_template)
        except NamingError as error:
            raise ApiProblem(422, f"filename_template: {error}") from None
        if not Path(settings.download_dir).is_absolute():
            raise ApiProblem(422, "download_dir debe ser una ruta absoluta")
        config.save(settings, self.paths.settings)
        self._apply(settings)
        return settings

    def reset_settings(self) -> Settings:
        """Vuelve a los de fábrica."""
        settings = config.reset(self.paths.settings)
        self._apply(settings)
        return settings

    def _apply(self, settings: Settings) -> None:
        self.worker.settings = settings
        if isinstance(self.engine, YtDlpEngine):
            self.engine.fragments = settings.fragment_concurrency
            self.engine.retries = settings.segment_retries

    def cookies(self) -> list[CookieDomain]:
        """Dominios, sin valores."""
        return self.jar.domains()

    def import_cookies(self, content: str) -> list[CookieDomain]:
        """Añade un cookies.txt."""
        try:
            self.jar.import_text(content)
        except CookieError as error:
            raise ApiProblem(422, str(error)) from None
        return self.jar.domains()

    def delete_cookies(self, domain: str) -> None:
        """Incluye subdominios."""
        self.jar.remove_domain(domain)

    # --- sniffer: sin `core/sniffer` no hay candidatos

    def candidates(self) -> list[Candidate]:
        """Vacío hasta la 2c."""
        return []

    def add_candidate(self, candidate: CandidateIn) -> Candidate:
        """Disponible en la 2c."""
        raise ApiProblem(501, _SNIFFER_PENDING)

    def clear_candidates(self) -> None:
        """No hay nada que borrar todavía."""

    def download_candidate(self, candidate_id: str) -> Download:
        """Disponible en la 2c."""
        raise ApiProblem(501, _SNIFFER_PENDING)
