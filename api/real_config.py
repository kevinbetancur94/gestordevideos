"""Ajustes, cookies y candidatos del backend real."""

from collections.abc import Callable
from pathlib import Path

from api.backend import ApiProblem
from api.events import EventHub
from core.api_schema import (
    Candidate,
    CandidateEvent,
    CandidateIn,
    CookieDomain,
    CreateResult,
    Download,
    Settings,
)
from core.auth.cookies import CookieError, CookieJar
from core.contracts import (
    DownloadEngine,
    DownloadSpec,
    DuplicatePolicy,
    ErrorCode,
    RequestContext,
)
from core.engine.chain import ChainEngine
from core.engine.download import YtDlpEngine
from core.metadata.naming import NamingError, check_template
from core.queue.urls import Resolver, check_public
from core.queue.worker import Worker
from core.sniffer.classify import Kind
from core.sniffer.probe import ProbeResult, probe_url
from core.sniffer.registry import CandidateRegistry, NotMedia
from core.storage import config
from core.storage.paths import Paths

_NOT_MEDIA = "esa URL no es un manifiesto ni un video"


class ConfigEndpoints:
    """Parte del backend que no toca la cola."""

    paths: Paths
    worker: Worker
    engine: DownloadEngine
    jar: CookieJar
    events: EventHub
    registry: CandidateRegistry
    resolver: Resolver
    create: Callable[[list[DownloadSpec]], CreateResult]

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
        if isinstance(self.engine, ChainEngine):
            self.engine.configure(settings)
        elif isinstance(self.engine, YtDlpEngine):
            self.engine.fragments = settings.fragment_concurrency
            self.engine.retries = settings.segment_retries
            self.engine.cookies_browser = settings.cookies_browser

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

    # --- sniffer

    def make_registry(self) -> CandidateRegistry:
        """Registro de candidatos que avisa por los eventos de la API."""

        def probe(url: str, hint: Kind | None, context: RequestContext) -> ProbeResult:
            return probe_url(
                url,
                hint,
                context,
                allow_private=self.worker.settings.allow_private_networks,
                resolve=self.resolver,
            )

        return CandidateRegistry(
            probe, lambda found: self.events.publish(CandidateEvent(candidate=found))
        )

    def candidates(self) -> list[Candidate]:
        """Los vistos, con los caducados al día."""
        self.registry.sweep()
        return self.registry.list()

    def add_candidate(self, candidate: CandidateIn) -> Candidate:
        """Registra lo que vio el navegador; lo que no es media se rechaza."""
        try:
            check_public(
                candidate.url,
                self.worker.settings.allow_private_networks,
                self.resolver,
            )
            return self.registry.add(candidate)
        except NotMedia:
            raise ApiProblem(422, _NOT_MEDIA) from None
        except ValueError as error:
            raise ApiProblem(422, str(error)) from None

    def clear_candidates(self) -> None:
        """Descarta todos."""
        self.registry.clear()

    def download_candidate(self, candidate_id: str) -> Download:
        """Encola el candidato con los headers y cookies con que se capturó."""
        found = self.registry.get(candidate_id)
        if found is None:
            raise ApiProblem(404, "ese candidato ya no existe")
        if found.status != "valid":
            raise ApiProblem(
                409, f"el candidato está {found.status}", ErrorCode.UNKNOWN
            )
        context = self.registry.context_of(candidate_id) or RequestContext()
        spec = DownloadSpec(
            url=found.url, context=context, duplicate_policy=DuplicatePolicy.RENAME
        )
        return self.create([spec]).created[0]
