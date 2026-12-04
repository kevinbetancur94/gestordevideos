"""Cloudflare por cookies: se reenvían tal cual y un reto se explica sin reintentar."""

from collections.abc import Iterator

import pytest
from pydantic import SecretStr
from webserver import Reply, Site

from core.api_schema import Settings
from core.auth.cookies import Cookie, CookieJar
from core.contracts import EngineError, ErrorCode, RequestContext
from core.generic.engine import GenericEngine, Never
from core.generic.http import Fetcher, HttpStatus

PLAYLIST = "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nx.ts\n#EXT-X-ENDLIST\n"
BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64) Chrome/130 prueba"


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site().start()
    yield server
    server.stop()


def engine(jar: CookieJar | None = None) -> GenericEngine:
    settings = Settings(download_dir="/tmp/x", allow_private_networks=True)
    return GenericEngine(settings, jar)


def gate(request) -> Reply:  # type: ignore[no-untyped-def]
    """Solo pasa con la cookie de autorización y el mismo User-Agent del navegador."""
    ok = "cf_clearance=abc" in request.headers.get("Cookie", "")
    ok = ok and request.headers.get("User-Agent") == BROWSER_UA
    if ok:
        return Reply(200, PLAYLIST.encode())
    return Reply(503, b"Just a moment...", {"cf-mitigated": "challenge"})


def test_clearance_cookie_and_same_user_agent_pass(site: Site) -> None:
    site.add("/m.m3u8", gate)
    context = RequestContext(
        cookie=SecretStr("cf_clearance=abc; sid=1"), user_agent=BROWSER_UA
    )
    info = engine().analyze(site.base + "/m.m3u8", context)
    assert info.variants and not info.is_live


def test_clearance_from_the_cookie_jar_is_used(site: Site, tmp_path) -> None:  # type: ignore[no-untyped-def]
    jar = CookieJar(tmp_path / "cookies.txt")
    jar.add([Cookie("127.0.0.1", "cf_clearance", "abc")])
    site.add("/m.m3u8", gate)
    engine(jar).analyze(site.base + "/m.m3u8", RequestContext(user_agent=BROWSER_UA))


def test_challenge_is_explained(site: Site) -> None:
    site.add("/m.m3u8", gate)
    with pytest.raises(EngineError) as raised:
        engine().analyze(site.base + "/m.m3u8", RequestContext())
    assert raised.value.code is ErrorCode.FORBIDDEN_REFERER
    assert "Cloudflare" in raised.value.detail


def fetcher(site: Site) -> Fetcher:
    return Fetcher(
        RequestContext(), site.base, retries=3, allow_private=True, sleep=lambda s: None
    )


def test_challenge_is_not_retried_but_a_plain_503_is(site: Site) -> None:
    site.add("/c.m3u8", gate)
    site.add("/p.m3u8", lambda r: Reply(503))
    with pytest.raises(HttpStatus) as raised:
        fetcher(site).get(site.base + "/c.m3u8", Never())
    assert raised.value.challenge
    assert len(site.hits("/c.m3u8")) == 1
    with pytest.raises(HttpStatus):
        fetcher(site).get(site.base + "/p.m3u8", Never())
    assert len(site.hits("/p.m3u8")) == 3
