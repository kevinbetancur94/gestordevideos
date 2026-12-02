"""Registro de candidatos: estado, duplicados, caducidad y «el mejor»."""

import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr

from core.api_schema import Candidate, CandidateIn
from core.contracts import RequestContext
from core.sniffer.classify import Kind
from core.sniffer.content import Manifest
from core.sniffer.probe import ProbeResult
from core.sniffer.registry import CandidateRegistry, NotMedia

START = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)


def master(
    variants: int = 3, bandwidth: int = 4_000_000, height: int = 1080
) -> Manifest:
    return Manifest("hls", True, variants, bandwidth, height, False, False)


class World:
    """Un registro síncrono con un sondeo guionizado y un reloj que avanza."""

    def __init__(self, limit: int = 200) -> None:
        self.now = START
        self.calls: list[str] = []
        self.events: list[Candidate] = []
        self.answers: dict[str, ProbeResult] = {}
        self.registry = CandidateRegistry(
            self.probe, self.events.append, limit, lambda job: job(), self.clock
        )

    def clock(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now

    def probe(
        self, url: str, hint: Kind | None, context: RequestContext
    ) -> ProbeResult:
        self.calls.append(url)
        for part, result in self.answers.items():
            if part in url:
                return result
        return ProbeResult("valid", hint or "hls", master(), 200)

    def add(self, url: str, **context: object) -> Candidate:
        item = CandidateIn(
            url=url,
            page_url="https://site.test/p",
            context=RequestContext(**context),
        )
        return self.registry.add(item)


@pytest.fixture
def world() -> World:
    return World()


def test_a_sure_candidate_is_published_as_probing_then_valid(world: World) -> None:
    first = world.add("https://cdn.test/a/master.m3u8")
    assert first.status == "probing"
    assert [c.status for c in world.events] == ["probing", "valid"]
    done = world.registry.get(first.id)
    assert done is not None and done.status == "valid" and done.kind == "hls"
    assert (done.variant_count, done.bandwidth_bps, done.max_height) == (
        3,
        4_000_000,
        1080,
    )


def test_segments_and_noise_are_not_candidates(world: World) -> None:
    for url in ("https://c.test/seg-0001.ts", "https://c.test/logo.png", "blob:x"):
        with pytest.raises(NotMedia):
            world.add(url)
    assert world.registry.list() == [] and world.events == [] and world.calls == []


def test_a_doubtful_url_is_probed_before_answering(world: World) -> None:
    world.answers["/api/playlist"] = ProbeResult("valid", "dash", master(2), 200)
    got = world.add("https://c.test/api/playlist?id=7")
    assert got.status == "valid" and got.kind == "dash" and got.variant_count == 2
    world.answers["/api/users"] = ProbeResult(
        "forbidden", None, None, 200, "no es un manifiesto"
    )
    with pytest.raises(NotMedia):
        world.add("https://c.test/api/users/stream?x=1")
    assert len(world.registry.list()) == 1


def test_the_same_manifest_with_a_new_token_is_one_candidate(world: World) -> None:
    one = world.add("https://c.test/a/master.m3u8?token=aaa", cookie=SecretStr("v=1"))
    two = world.add("https://c.test/a/master.m3u8?token=bbb", cookie=SecretStr("v=2"))
    assert one.id == two.id and len(world.registry.list()) == 1
    assert len(world.calls) == 1  # no se vuelve a sondear lo que ya es válido
    context = world.registry.context_of(one.id)
    assert context is not None and context.cookie is not None
    assert context.cookie.get_secret_value() == "v=2"  # queda lo más reciente


def test_a_failed_candidate_is_probed_again_with_the_fresh_token(world: World) -> None:
    world.answers["token=old"] = ProbeResult("expired", "hls", None, 410, "HTTP 410")
    one = world.add("https://c.test/a/master.m3u8?token=old")
    assert world.registry.get(one.id) is not None
    assert world.registry.get(one.id).status == "expired"  # type: ignore[union-attr]
    two = world.add("https://c.test/a/master.m3u8?token=new")
    assert one.id == two.id and len(world.calls) == 2
    final = world.registry.get(one.id)
    assert final is not None and final.status == "valid"


def test_expiry_comes_from_the_url_and_sweep_marks_it_without_network(
    world: World,
) -> None:
    soon = int((START + timedelta(minutes=5)).timestamp())
    got = world.add(f"https://c.test/a/master.m3u8?exp={soon}")
    assert got.expires_at == datetime.fromtimestamp(soon, UTC)
    calls, published = len(world.calls), len(world.events)
    world.registry.sweep()
    assert len(world.events) == published  # aún vigente
    world.now += timedelta(minutes=10)
    world.registry.sweep()
    assert world.registry.get(got.id).status == "expired"  # type: ignore[union-attr]
    assert world.events[-1].status == "expired" and len(world.calls) == calls


def test_best_prefers_more_variants_then_bandwidth_and_skips_unusable(
    world: World,
) -> None:
    world.answers["/few"] = ProbeResult("valid", "hls", master(1, 9_000_000), 200)
    world.answers["/many-low"] = ProbeResult("valid", "hls", master(4, 1_000_000), 200)
    world.answers["/many-high"] = ProbeResult("valid", "hls", master(4, 3_000_000), 200)
    world.answers["/drm"] = ProbeResult("drm", "hls", master(9, 9_000_000), 200)
    world.answers["/dead"] = ProbeResult("forbidden", "hls", None, 403)
    for name in ("few", "many-low", "many-high", "drm", "dead"):
        world.add(f"https://c.test/{name}/master.m3u8")
    best = world.registry.best()
    assert best is not None and "/many-high/" in best.url


def test_best_falls_back_to_direct_media_and_is_none_without_candidates(
    world: World,
) -> None:
    assert world.registry.best() is None
    world.answers["clip.mp4"] = ProbeResult("valid", "mp4", None, 206)
    world.add("https://c.test/clip.mp4")
    best = world.registry.best()
    assert best is not None and best.kind == "mp4"


def test_the_newest_candidate_is_listed_first(world: World) -> None:
    for name in ("a", "b", "c"):
        world.add(f"https://c.test/{name}/master.m3u8")
    assert [c.url.split("/")[3] for c in world.registry.list()] == ["c", "b", "a"]


def test_the_oldest_are_dropped_past_the_limit() -> None:
    small = World(limit=3)
    for name in "abcde":
        small.add(f"https://c.test/{name}/master.m3u8")
    kept = [c.url.split("/")[3] for c in small.registry.list()]
    assert kept == ["e", "d", "c"]
    again = small.add(
        "https://c.test/a/master.m3u8"
    )  # lo descartado vuelve a ser nuevo
    assert again.status == "probing"


def test_clear_forgets_everything_including_contexts(world: World) -> None:
    got = world.add("https://c.test/a/master.m3u8", cookie=SecretStr("x=1"))
    world.registry.clear()
    assert world.registry.list() == [] and world.registry.context_of(got.id) is None
    assert world.registry.get(got.id) is None


def test_a_candidate_cleared_during_probing_is_dropped_quietly() -> None:
    jobs: list[object] = []
    events: list[Candidate] = []
    probe = lambda url, hint, ctx: ProbeResult("valid", "hls", master(), 200)  # noqa: E731
    registry = CandidateRegistry(probe, events.append, submit=jobs.append)
    item = CandidateIn(
        url="https://c.test/a/master.m3u8",
        page_url="https://s.test/",
        context=RequestContext(),
    )
    registry.add(item)
    registry.clear()
    jobs[0]()  # type: ignore[operator]
    assert registry.list() == [] and [c.status for c in events] == ["probing"]


def test_many_threads_adding_at_once_do_not_duplicate_or_lose() -> None:
    events: list[Candidate] = []
    lock = threading.Lock()

    def publish(candidate: Candidate) -> None:
        with lock:
            events.append(candidate)

    probe = lambda url, hint, ctx: ProbeResult("valid", "hls", master(), 200)  # noqa: E731
    registry = CandidateRegistry(probe, publish)

    def work(n: int) -> None:
        for i in range(10):
            item = CandidateIn(
                url=f"https://c.test/{(n + i) % 12}/master.m3u8?token={n}{i}",
                page_url="https://s.test/",
                context=RequestContext(),
            )
            registry.add(item)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    deadline = time.monotonic() + 5
    while any(c.status != "valid" for c in registry.list()):
        assert time.monotonic() < deadline, "los sondeos no terminaron"
        time.sleep(0.01)
    registry.close()
    found = registry.list()
    assert len(found) == 12 == len({c.url.split("?")[0] for c in found})
    assert all(c.status == "valid" for c in found)
