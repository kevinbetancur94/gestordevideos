"""Ajustes, cookies y candidatos simulados."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from api.backend import ApiProblem
from api.events import EventHub
from core.api_schema import (
    Candidate,
    CandidateEvent,
    CandidateIn,
    CookieDomain,
    Settings,
)
from core.auth.cookies import CookieError, parse_netscape

Kind = Literal["hls", "dash", "mp4", "webm"]
Status = Literal["probing", "valid", "forbidden", "drm", "expired"]

# (tipo, estado, host, altura, caduca en segundos)
_SEEDS: tuple[tuple[Kind, Status, str, int | None, int | None], ...] = (
    ("hls", "valid", "cdn.fake.test", 1080, 492),
    ("dash", "drm", "drm.fake.test", None, None),
    ("hls", "forbidden", "privado.fake.test", None, None),
    ("mp4", "expired", "viejo.fake.test", 720, -1),
    ("hls", "probing", "nuevo.fake.test", None, None),
)


class FakeConfig:
    """Parte del backend falso que no depende del reloj."""

    events: EventHub

    def init_config(self) -> None:
        """Estado inicial."""
        self.settings = Settings(download_dir="/descargas")
        self.jar: dict[str, int] = {"fake.test": 3}
        self.found: dict[str, Candidate] = {}
        for kind, status, host, height, expires in _SEEDS:
            self._candidate(kind, status, host, height, expires)

    def _candidate(
        self,
        kind: Kind,
        status: Status,
        host: str,
        height: int | None,
        expires: int | None,
        url: str | None = None,
    ) -> Candidate:
        now = datetime.now(UTC)
        candidate = Candidate(
            id=uuid.uuid4().hex,
            url=url or f"https://{host}/master.{kind}",
            page_url="https://fake.test/pagina",
            kind=kind,
            status=status,
            max_height=height,
            bandwidth_bps=height * 4000 if height else None,
            variant_count=3 if height else 0,
            captured_at=now,
            expires_at=None if expires is None else now + timedelta(seconds=expires),
        )
        self.found[candidate.id] = candidate
        return candidate

    def get_settings(self) -> Settings:
        return self.settings

    def put_settings(self, settings: Settings) -> Settings:
        self.settings = settings
        return settings

    def reset_settings(self) -> Settings:
        self.settings = Settings(download_dir="/descargas")
        return self.settings

    def cookies(self) -> list[CookieDomain]:
        return [
            CookieDomain(domain=domain, count=count, expires_at=None)
            for domain, count in sorted(self.jar.items())
        ]

    def import_cookies(self, content: str) -> list[CookieDomain]:
        try:
            parsed = parse_netscape(content)
        except CookieError as error:
            raise ApiProblem(422, str(error)) from None
        for cookie in parsed:
            domain = cookie.domain.lstrip(".")
            self.jar[domain] = self.jar.get(domain, 0) + 1
        return self.cookies()

    def delete_cookies(self, domain: str) -> None:
        self.jar.pop(domain, None)

    def candidates(self) -> list[Candidate]:
        return list(self.found.values())

    def add_candidate(self, candidate: CandidateIn) -> Candidate:
        added = self._candidate(
            "hls", "valid", "capturado", 720, 600, url=candidate.url
        )
        added = added.model_copy(update={"page_url": candidate.page_url})
        self.found[added.id] = added
        self.events.publish(CandidateEvent(candidate=added))
        return added

    def clear_candidates(self) -> None:
        self.found.clear()
