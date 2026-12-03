"""Sondeo de candidatos con un transporte simulado (sin red)."""

from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr

from core.contracts import RequestContext
from core.sniffer.probe import ProbeResult, probe_url

PUBLIC = "93.184.216.34"
MASTER = (
    "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=640x360\nlow.m3u8\n"
    "#EXT-X-STREAM-INF:BANDWIDTH=4000000,RESOLUTION=1920x1080\nhigh.m3u8\n"
)
DRM = (
    '#EXTM3U\n#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://k",'
    'KEYFORMAT="com.apple.streamingkeydelivery"\n#EXTINF:6,\na.ts\n'
)
CONTEXT = RequestContext(
    referer="https://site.test/page",
    origin="https://site.test",
    user_agent="Navegador/1.0",
    cookie=SecretStr("sesion=SECRETO"),
)


def public(host: str) -> list[str]:
    return [PUBLIC]


def run(
    handler: httpx.MockTransport | None,
    url: str = "https://cdn.test/a/master.m3u8",
    hint: str | None = "hls",
    context: RequestContext = CONTEXT,
    **extra: object,
) -> ProbeResult:
    client = httpx.Client(transport=handler)
    return probe_url(url, hint, context, resolve=public, client=client, **extra)  # type: ignore[arg-type]


def answer(status: int, body: str = "", **headers: str) -> httpx.MockTransport:
    return httpx.MockTransport(
        lambda request: httpx.Response(status, text=body, headers=headers)
    )


def test_a_master_is_valid_and_reports_variants() -> None:
    result = run(answer(200, MASTER))
    assert result.status == "valid" and result.kind == "hls"
    assert result.manifest is not None
    assert result.manifest.variants == 2 and result.manifest.max_height == 1080
    assert result.manifest.max_bandwidth == 4_000_000


def test_the_probe_uses_the_captured_headers_and_cookie() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text=MASTER)

    run(httpx.MockTransport(handler))
    headers = seen[0].headers
    assert headers["referer"] == "https://site.test/page"
    assert headers["origin"] == "https://site.test"
    assert headers["user-agent"] == "Navegador/1.0"
    assert headers["cookie"] == "sesion=SECRETO"


def test_a_drm_manifest_is_reported_as_drm_with_the_reason() -> None:
    result = run(answer(200, DRM))
    assert result.status == "drm" and "streamingkeydelivery" in result.detail


@pytest.mark.parametrize(
    ("code", "status"),
    [
        (401, "forbidden"),
        (403, "forbidden"),
        (404, "expired"),
        (410, "expired"),
        (500, "error"),
        (503, "error"),
        (418, "forbidden"),
    ],
)
def test_http_errors_map_to_a_marked_status_never_valid(code: int, status: str) -> None:
    result = run(answer(code))
    assert result.status == status and result.http_status == code


def test_html_where_a_manifest_was_expected_is_not_valid() -> None:
    result = run(answer(200, "<html>error</html>"))
    assert result.status == "forbidden" and result.kind is None


def test_a_broken_manifest_is_not_valid_and_does_not_raise() -> None:
    result = run(answer(200, "<MPD><Period></MPD>"), "https://cdn.test/a.mpd", "dash")
    assert result.status == "forbidden" and "ilegible" in result.detail


def test_network_failures_are_results_and_never_leak_the_cookie() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("conexión rechazada")

    result = run(httpx.MockTransport(boom))
    assert result.status == "error" and "sin respuesta" in result.detail
    assert "SECRETO" not in result.detail


def test_an_expired_url_is_not_even_requested() -> None:
    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no debía pedirse")

    old = "https://cdn.test/a.m3u8?exp=1790000000"
    later = datetime(2030, 1, 1, tzinfo=UTC)
    result = run(httpx.MockTransport(never), old, "hls", now=later)
    assert result.status == "expired"


def test_private_addresses_are_blocked_unless_allowed() -> None:
    client = httpx.Client(transport=answer(200, MASTER))
    local = lambda host: ["127.0.0.1"]  # noqa: E731
    blocked = probe_url(
        "https://x.test/a.m3u8", "hls", CONTEXT, resolve=local, client=client
    )
    assert blocked.status == "forbidden" and "bloqueada" in blocked.detail
    allowed = probe_url(
        "https://x.test/a.m3u8",
        "hls",
        CONTEXT,
        allow_private=True,
        resolve=local,
        client=client,
    )
    assert allowed.status == "valid"


def test_each_redirect_hop_is_checked_and_the_cookie_stays_home() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "cdn.test":
            return httpx.Response(302, headers={"location": "https://otro.test/m.m3u8"})
        return httpx.Response(200, text=MASTER)

    result = run(httpx.MockTransport(handler))
    assert result.status == "valid"
    assert "cookie" in seen[0].headers and "cookie" not in seen[1].headers
    assert seen[1].headers["referer"] == "https://site.test/page"

    def to_private(host: str) -> list[str]:
        return ["10.0.0.7"] if host == "interno.test" else [PUBLIC]

    def sneaky(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://interno.test/m.m3u8"})

    client = httpx.Client(transport=httpx.MockTransport(sneaky))
    url = "https://cdn.test/a.m3u8"
    hop = probe_url(url, "hls", CONTEXT, resolve=to_private, client=client)
    assert hop.status == "forbidden" and "bloqueada" in hop.detail


def test_an_endless_redirect_loop_gives_up() -> None:
    loop = httpx.MockTransport(
        lambda request: httpx.Response(302, headers={"location": str(request.url)})
    )
    result = run(loop)
    assert result.status == "error" and "sin respuesta" in result.detail


def test_direct_media_is_probed_with_a_range_and_checked_by_type() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            206, content=b"\x00" * 16, headers={"content-type": "video/mp4"}
        )

    ok = run(httpx.MockTransport(handler), "https://cdn.test/v.mp4", "mp4")
    assert ok.status == "valid" and seen[0].headers["range"] == "bytes=0-1023"
    page = run(
        answer(200, "<html>", **{"content-type": "text/html"}),
        "https://c.test/v.mp4",
        "mp4",
    )
    assert page.status == "forbidden" and page.kind is None


def test_an_unhinted_url_is_identified_by_content() -> None:
    result = run(answer(200, MASTER), "https://cdn.test/api/playlist?id=1", None)
    assert result.status == "valid" and result.kind == "hls"
    other = run(answer(200, "{}"), "https://cdn.test/api/playlist?id=1", None)
    assert other.kind is None
