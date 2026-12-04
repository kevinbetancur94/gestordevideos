"""Re-resolución: el token de los segmentos caduca a mitad de descarga."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from hls_fixtures import Assets, build
from webserver import Reply, Req, Site

from core.contracts import DownloadSpec, EngineError, ErrorCode, RequestContext
from core.generic.hls import HlsDownloader
from core.generic.http import Fetcher
from core.postprocess.verify import probe


class Flag:
    def is_set(self) -> bool:
        return False


@pytest.fixture(scope="module")
def assets(tmp_path_factory: pytest.TempPathFactory) -> Assets:
    return build(tmp_path_factory.mktemp("refresh"))


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site().start()
    yield server
    server.stop()


def tokened(site: Site, assets: Assets, valid: set[str]) -> None:
    """`/p.m3u8?t=X` con segmentos `?t=X`; un segmento solo sirve con token válido."""

    def manifest(request: Req) -> str:
        token = request.query.removeprefix("t=")
        lines = [
            f"{line}?t={token}" if line.endswith(".ts") else line
            for line in assets.lines("i.m3u8")
        ]
        return "\n".join(lines) + "\n"

    site.add("/p.m3u8", manifest)
    for n in range(3):

        def segment(request: Req, n: int = n) -> Reply:
            ok = request.query.removeprefix("t=") in valid
            return Reply(200, assets.read(f"s{n}.ts")) if ok else Reply(403)

        site.add(f"/s{n}.ts", segment)


def job(
    site: Site,
    folder: Path,
    resolver: Callable[[], str | None] | None,
    attempts: int = 3,
    concurrency: int = 4,
) -> HlsDownloader:
    fetcher = Fetcher(RequestContext(), site.base, allow_private=True, retries=2,
                      sleep=lambda s: None)  # fmt: skip
    return HlsDownloader(
        fetcher, DownloadSpec(url=site.base + "/p.m3u8?t=old"), folder, Flag(),
        lambda p: None, resolver=resolver, max_refresh=attempts,
        concurrency=concurrency,
    )  # fmt: skip


def test_expired_token_is_re_resolved_and_the_download_finishes(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    valid = {"old"}
    tokened(site, assets, valid)
    calls: list[int] = []

    def resolver() -> str:
        calls.append(1)
        valid.clear()
        valid.add("new")  # el token viejo deja de servir
        return site.base + "/p.m3u8?t=new"

    # el primero baja con el token viejo; luego caduca y los demás piden uno nuevo
    original = site.routes["/s1.ts"]

    def expire(request: Req) -> Reply | bytes | str:
        if request.query == "t=old":
            valid.clear()
        return original(request) if callable(original) else original

    site.add("/s1.ts", expire)
    # en serie: con piezas en paralelo, una pudo pedirse ya con el token caducado
    [output] = job(site, tmp_path, resolver, concurrency=1).run(
        site.base + "/p.m3u8?t=old"
    )
    assert probe(output).duration_s == pytest.approx(6.0, rel=0.1)
    assert len(calls) == 1
    assert len(site.hits("/s0.ts")) == 1  # lo ya bajado no se repite


def test_without_a_resolver_the_failure_is_final(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    tokened(site, assets, set())
    with pytest.raises(EngineError) as raised:
        job(site, tmp_path, None).run(site.base + "/p.m3u8?t=old")
    assert raised.value.code is ErrorCode.FORBIDDEN_REFERER
    assert len(site.hits("/s0.ts")) == 1  # sin bucle


def test_a_resolver_that_never_helps_is_capped(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    tokened(site, assets, set())
    calls: list[int] = []

    def resolver() -> str:
        calls.append(1)
        return site.base + "/p.m3u8?t=otro"

    with pytest.raises(EngineError):
        job(site, tmp_path, resolver, attempts=2).run(site.base + "/p.m3u8?t=old")
    assert 1 <= len(calls) <= 2 * 4  # tope por pieza y por concurrencia


# --- página y motor

from core.api_schema import Settings  # noqa: E402
from core.generic.engine import GenericEngine  # noqa: E402
from core.generic.resolve import best_match, find_manifests  # noqa: E402


def test_find_manifests_in_escaped_json_and_relative_links() -> None:
    page = (
        '{"src":"https:\\/\\/cdn.test\\/v\\/master.m3u8?t=1\\u0026s=2"} '
        "<source src='/rel/list.mpd?x=1'> <a href=\"https://cdn.test/v/master.m3u8?t=1&amp;s=2\">"
    )
    found = find_manifests(page, "https://sitio.test/ver")
    assert found[0] == "https://cdn.test/v/master.m3u8?t=1&s=2"
    assert "https://sitio.test/rel/list.mpd?x=1" in found
    assert len(found) == len(set(found))


def test_best_match_prefers_same_path_then_host_then_the_only_one() -> None:
    old = "https://cdn.test/v/master.m3u8?t=old"
    both = ["https://otro.test/x.m3u8", "https://cdn.test/v/master.m3u8?t=new"]
    assert best_match(both, old) == both[1]
    near = ["https://x.test/a.mpd", "https://cdn.test/w/other.m3u8?t=2"]
    assert best_match(near, old) == near[1]
    assert best_match(["https://x.test/solo.m3u8"], old) == "https://x.test/solo.m3u8"
    assert best_match(["https://a.test/1.m3u8", "https://b.test/2.m3u8"], old) is None


def test_engine_re_resolves_an_expired_manifest_from_the_page(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    tokened(site, assets, {"new"})
    inner = site.routes["/p.m3u8"]
    assert callable(inner)

    def served(request: Req) -> Reply | bytes | str:
        return Reply(403) if "t=old" in request.query else inner(request)

    site.add("/p.m3u8", served)
    site.add("/page", f'<script>var s="{site.base}/p.m3u8?t=new";</script>')
    settings = Settings(download_dir=str(tmp_path), allow_private_networks=True)
    engine = GenericEngine(settings)
    engine.pause = lambda seconds: None
    spec = DownloadSpec(
        url=site.base + "/p.m3u8?t=old",
        context=RequestContext(referer=site.base + "/page"),
    )
    [output] = engine.download(spec, tmp_path / "w", lambda p: None, Flag())
    assert probe(output).duration_s == pytest.approx(6.0, rel=0.1)
    assert len(site.hits("/page")) == 1
