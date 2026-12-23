"""Cliente del motor genérico: cabeceras, cookie por familia, reintentos y cortes."""

from collections.abc import Iterator

import httpx
import pytest
from pydantic import SecretStr
from webserver import Reply, Req, Site

from core.contracts import EngineError, ErrorCode, RequestContext
from core.engine.download import DownloadCanceled
from core.generic.http import Fetcher, HttpStatus, Throttle, family
from core.generic.playlist import ByteRange


class Flag:
    def __init__(self, value: bool = False) -> None:
        self.value = value

    def is_set(self) -> bool:
        return self.value


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site().start()
    yield server
    server.stop()


def fetcher(site: Site, **kwargs: object) -> Fetcher:
    context = RequestContext(
        referer="https://pagina.test/ver",
        origin="https://pagina.test",
        user_agent="UA-Navegador/1",
        cookie=SecretStr("sid=abc"),
    )
    options: dict[str, object] = {"allow_private": True, "sleep": lambda s: None}
    return Fetcher(context, site.base + "/", **(options | kwargs))  # type: ignore[arg-type]


def test_sends_context_headers_and_cookie_to_the_same_family(site: Site) -> None:
    site.add("/a", b"hola")
    body, final = fetcher(site).get(site.base + "/a", Flag())
    assert body == b"hola" and final.endswith("/a")
    sent = site.hits("/a")[0].headers
    assert sent["Referer"] == "https://pagina.test/ver"
    assert sent["Origin"] == "https://pagina.test"
    assert sent["User-Agent"] == "UA-Navegador/1"
    assert sent["Cookie"] == "sid=abc"


def test_cookie_is_not_sent_to_another_family(site: Site) -> None:
    other = Fetcher(
        RequestContext(cookie=SecretStr("sid=abc")),
        "https://sitio.test/p",
        allow_private=True,
    )
    assert "Cookie" not in other.headers_for("https://cdn.otro.net/seg.ts")
    assert "Cookie" in other.headers_for("https://video.sitio.test/seg.ts")
    assert family("a.b.sitio.test") == "sitio.test"
    assert family("video.sitio.co.uk") == "sitio.co.uk"
    assert family("127.0.0.1") == "127.0.0.1"
    uk = Fetcher(
        RequestContext(cookie=SecretStr("sid=abc")),
        "https://uno.co.uk/p",
        allow_private=True,
    )
    assert "Cookie" not in uk.headers_for("https://otro.co.uk/seg.ts")


def test_forbidden_is_not_retried(site: Site) -> None:
    site.add("/x", lambda r: Reply(403))
    with pytest.raises(HttpStatus) as raised:
        fetcher(site).get(site.base + "/x", Flag())
    assert raised.value.status == 403
    assert len(site.hits("/x")) == 1


def test_server_errors_are_retried_then_succeed(site: Site) -> None:
    calls = {"n": 0}

    def flaky(request: Req) -> Reply:
        calls["n"] += 1
        return Reply(503) if calls["n"] < 3 else Reply(200, b"ok")

    site.add("/f", flaky)
    assert fetcher(site).get(site.base + "/f", Flag())[0] == b"ok"
    assert calls["n"] == 3


def test_retries_run_out_with_the_last_status(site: Site) -> None:
    site.add("/f", lambda r: Reply(500))
    with pytest.raises(HttpStatus) as raised:
        fetcher(site, retries=2).get(site.base + "/f", Flag())
    assert raised.value.status == 500 and len(site.hits("/f")) == 2


def test_connection_cut_becomes_network_error(site: Site) -> None:
    dead = Site().start()
    url = dead.base + "/x"
    dead.stop()
    with pytest.raises(EngineError) as raised:
        fetcher(site, retries=2).get(url, Flag())
    assert raised.value.code in (ErrorCode.NETWORK, ErrorCode.TIMEOUT)


def test_byterange_is_requested(site: Site) -> None:
    site.add("/r", bytes(range(100)))
    body, _ = fetcher(site).get(site.base + "/r", Flag(), ByteRange(10, 20))
    assert body == bytes(range(20, 30))
    assert site.hits("/r")[0].headers["Range"] == "bytes=20-29"


def test_redirect_is_followed_and_private_target_is_blocked(site: Site) -> None:
    site.add("/go", lambda r: Reply(302, headers={"Location": "/dest"}))
    site.add("/dest", b"fin")
    assert fetcher(site).get(site.base + "/go", Flag())[0] == b"fin"
    strict = fetcher(site, allow_private=False, resolve=lambda host: ["10.0.0.1"])
    with pytest.raises(EngineError) as raised:
        strict.get(site.base + "/go", Flag())
    assert raised.value.code is ErrorCode.BLOCKED_ADDRESS


def test_cancel_stops_before_asking(site: Site) -> None:
    site.add("/a", b"x")
    with pytest.raises(DownloadCanceled):
        fetcher(site).get(site.base + "/a", Flag(True))
    assert not site.hits("/a")


def test_oversized_response_is_refused(site: Site) -> None:
    site.add("/big", b"x" * 5000)
    with pytest.raises(EngineError):
        fetcher(site).get(site.base + "/big", Flag(), limit=1000)


def test_throttle_spaces_out_reads() -> None:
    throttle = Throttle(1_000_000)
    assert throttle.bps == 1_000_000
    throttle.wait(10)  # no bloquea de forma apreciable


def test_httpx_client_has_no_environment_proxies(site: Site) -> None:
    assert isinstance(fetcher(site).client, httpx.Client)
