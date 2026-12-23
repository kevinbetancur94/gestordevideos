"""Sugerencias: búsqueda de relacionados, atajos del historial y endpoint."""

import json
import shutil
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import HEADERS, TOKEN, V1
from test_queue import FakeEngine, clip  # noqa: F401  (clip es un fixture)

from api.real import RealBackend
from api.server import create_app
from core.api_schema import Download, SuggestionKind, SuggestionList
from core.contracts import JobState
from core.storage import config
from core.storage.paths import Paths
from core.suggest import related, tips
from core.suggest.related import Found, RelatedSearch, Seed

YT = "https://www.youtube.com/watch?v="


def download(
    id: str,
    url: str,
    state: JobState,
    title: str | None = "Un video",
    path: str | None = None,
    device: str | None = None,
    age_min: int = 0,
) -> Download:
    return Download(
        id=id,
        url=url,
        title=title,
        site="youtube",
        state=state,
        paused=False,
        dismissed=False,
        is_live=False,
        quality=None,
        path=path,
        size_bytes=None,
        duration_s=None,
        thumbnail_url=None,
        error=None,
        progress=None,
        created_at=datetime.now(UTC) - timedelta(minutes=age_min),
        finished_at=None,
        device=device,
    )


def test_clean_query_and_normalize() -> None:
    assert related.clean_query("Canción  (Official Video) [4K]\n") == "Canción"
    assert related.clean_query("(Solo paréntesis)") == "(Solo paréntesis)"
    assert len(related.clean_query("x" * 300)) == related.QUERY_MAX
    same = related.normalize
    assert (
        same("https://youtu.be/abc")
        == same(f"{YT}abc&t=5")
        == same("https://m.youtube.com/watch?v=abc")
    )
    assert same("https://a.com/x/") == same("https://www.a.com/x")
    assert same(f"{YT}abc") != same(f"{YT}abd")


def entry(video: str, title: str) -> dict[str, object]:
    return {
        "url": YT + video,
        "title": title,
        "duration": 90,
        "thumbnails": [{"url": "https://i/1.jpg"}, {"url": "https://i/2.jpg"}],
    }


def test_parse_skips_known_repeated_and_the_seed_itself() -> None:
    seed = Seed("Mi canción", YT + "seed")
    lines = [
        {"id": "Mi canción", "entries": [
            entry("seed", "Mi canción"),
            entry("old", "Ya descargado"),
            entry("a", "Otra A"),
            entry("a", "Otra A repetida"),
            entry("b", "Otra B"),
            entry("c", "Otra C"),
        ]},
        {"id": "no-esperada", "entries": [entry("z", "Z")]},
    ]  # fmt: skip
    out = "\n".join(["no es json", *map(json.dumps, lines), "[1,2]"])
    known = {related.normalize(YT + "old")}
    found = related.parse(out, {"Mi canción": seed}, known, per_seed=2)
    assert [f.title for f in found] == ["Otra A", "Otra B"]
    assert found[0].thumbnail == "https://i/2.jpg" and found[0].duration_s == 90
    assert found[0].reason == "Mi canción"


def fake_ytdlp(tmp_path: Path, body: str, code: int = 0) -> list[str]:
    script = tmp_path / "fake.py"
    script.write_text(body)
    return [sys.executable, str(script)]


def test_search_runs_one_process_with_a_query_per_seed(tmp_path: Path) -> None:
    command = fake_ytdlp(
        tmp_path,
        "import json, sys\n"
        "for a in sys.argv[1:]:\n"
        "    if a.startswith('ytsearch'):\n"
        "        q = a.split(':', 1)[1]\n"
        "        print(json.dumps({'id': q, 'entries': ["
        "{'url': 'https://www.youtube.com/watch?v=' + q.replace(' ', ''),"
        " 'title': 'R ' + q}]}))\n",
    )
    seeds = [Seed("Uno (HD)", "u1"), Seed("Dos", "u2"), Seed("", "u3")]
    found = RelatedSearch(command).search(seeds, set(), per_seed=1)
    assert [f.title for f in found] == ["R Uno", "R Dos"]
    assert RelatedSearch(command).search([], set()) == []


def test_search_failure_is_an_error_only_when_nothing_came_out(
    tmp_path: Path,
) -> None:
    broken = fake_ytdlp(
        tmp_path, "import sys\nsys.stderr.write('HTTP 429')\nsys.exit(1)"
    )
    with pytest.raises(RuntimeError, match="429"):
        RelatedSearch(broken).search([Seed("Uno", "u")], set())
    with pytest.raises(RuntimeError):
        RelatedSearch(["/no/existe"]).search([Seed("Uno", "u")], set())


def test_history_tips_cover_failed_canceled_and_missing(tmp_path: Path) -> None:
    kept = tmp_path / "ok.mp4"
    kept.write_text("x")
    items = [
        download("1", YT + "f", JobState.FAILED),
        download("2", YT + "c", JobState.CANCELED),
        download("3", YT + "m", JobState.COMPLETED, path=str(tmp_path / "no.mp4")),
        download("4", YT + "ok", JobState.COMPLETED, path=str(kept)),
        # falló antes pero luego se completó con su archivo: ya no se sugiere
        download("5", YT + "again", JobState.FAILED, age_min=5),
        download("6", YT + "again", JobState.COMPLETED, path=str(kept), age_min=1),
        download("7", YT + "other-pc", JobState.FAILED, device="PORTATIL"),
        download("8", YT + "f", JobState.FAILED, age_min=9),  # misma URL: una vez
    ]
    items[4], items[5] = items[5], items[4]  # más reciente primero
    out = tips.from_history(items)
    assert [(t.id, t.kind) for t in out] == [
        ("retry:1", SuggestionKind.RETRY),
        ("retry:2", SuggestionKind.RETRY),
        ("missing:3", SuggestionKind.MISSING),
    ]
    assert out[1].reason == "Lo cancelaste"


class FakeSearch(RelatedSearch):
    def __init__(self, results: list[Found] | None = None) -> None:
        super().__init__(["unused"])
        self.results = results or []
        self.calls: list[list[str]] = []
        self.fail = False

    def search(
        self, seeds: list[Seed], known: set[str], per_seed: int = 4
    ) -> list[Found]:
        self.calls.append([s.title for s in seeds])
        if self.fail:
            raise RuntimeError("HTTP 429")
        return [f for f in self.results if related.normalize(f.url) not in known]


@pytest.fixture
def parts(tmp_path: Path, clip: Path) -> Iterator[tuple[TestClient, FakeSearch, Paths]]:  # noqa: F811
    paths = Paths(tmp_path)
    settings = config.default_settings()
    settings.download_dir = str(tmp_path / "salida")
    config.save(settings, paths.settings)
    backend = RealBackend(
        paths,
        lambda s, j: FakeEngine(clip),
        resolver=lambda host: ["93.184.216.34"],
        tick_s=0.02,
    )
    search = FakeSearch([Found("Nuevo", YT + "new", "youtube", None, 30, "Un video")])
    backend.searcher = lambda settings: search
    app = create_app(backend, TOKEN)
    with TestClient(app, base_url="http://127.0.0.1", headers=HEADERS) as client:
        yield client, search, paths


pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg"
)


def finish_one(client: TestClient) -> None:
    from test_api_real import add, state, wait

    job = add(client, "https://example.com/v1").created[0].id
    wait(lambda: state(client, job).state is JobState.COMPLETED)


def ask(client: TestClient, refresh: bool = False) -> SuggestionList:
    response = client.get(f"{V1}/suggestions", params={"refresh": refresh})
    assert response.status_code == 200, response.text
    return SuggestionList.model_validate(response.json())


def test_endpoint_without_history_is_empty_and_searches_nothing(
    parts: tuple[TestClient, FakeSearch, Paths],
) -> None:
    client, search, _ = parts
    answer = ask(client)
    assert answer.items == [] and answer.refreshed_at is None
    assert search.calls == []


def test_related_are_searched_once_cached_and_refreshable(
    parts: tuple[TestClient, FakeSearch, Paths],
) -> None:
    client, search, paths = parts
    finish_one(client)
    first = ask(client)
    assert [i.kind for i in first.items] == [SuggestionKind.RELATED]
    assert first.items[0].reason.startswith("Parecido a: ")
    assert first.refreshed_at is not None and len(search.calls) == 1
    assert ask(client).items == first.items and len(search.calls) == 1  # caché
    ask(client, refresh=True)
    assert len(search.calls) == 2
    assert (paths.base / "sugerencias.json").is_file()


def test_download_removes_the_suggestion_and_failure_keeps_the_old_ones(
    parts: tuple[TestClient, FakeSearch, Paths],
) -> None:
    from test_api_real import add, state, wait

    client, search, _ = parts
    finish_one(client)
    ask(client)
    search.fail = True
    stale = ask(client, refresh=True)
    assert stale.related_error and "429" in stale.related_error
    assert len(stale.items) == 1  # lo anterior sigue visible
    again = ask(client)  # sin refresh no insiste durante unos minutos
    assert again.related_error is None and len(search.calls) == 3 - 1
    job = add(client, YT + "new").created[0].id
    wait(lambda: state(client, job).state is JobState.COMPLETED)
    assert all(i.kind is not SuggestionKind.RELATED for i in ask(client).items)


def test_app_update_endpoints(
    parts: tuple[TestClient, FakeSearch, Paths], monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_api_real import add

    from core.updater import app as updater

    client, _, _ = parts
    newer = updater.Manifest("2099.01.01.1", "https://github.com/x", "a" * 64, "nota")
    monkeypatch.setattr("api.real_update.VERSION", "2026.12.05.1")
    monkeypatch.setattr(RealBackend, "app_manifest", staticmethod(lambda: newer))
    launched: list[Path] = []
    monkeypatch.setattr(
        RealBackend, "app_download", staticmethod(lambda m: Path("/tmp/setup.exe"))
    )
    monkeypatch.setattr(RealBackend, "app_launch", staticmethod(launched.append))
    status = client.get(f"{V1}/app/update").json()
    assert status["available"] is True and status["latest"] == "2099.01.01.1"
    add(client, YT + "ocupada")  # con descargas en cola también se actualiza
    applied = client.post(f"{V1}/app/update")
    assert applied.status_code == 200 and launched == [Path("/tmp/setup.exe")]
    monkeypatch.setattr("api.real_update.VERSION", "2099.01.01.1")
    again = client.post(f"{V1}/app/update")
    assert again.status_code == 409 and "última" in again.json()["detail"]


def test_empty_search_is_not_cached_and_pauses_retries(
    parts: tuple[TestClient, FakeSearch, Paths],
) -> None:
    client, search, paths = parts
    search.results = []
    finish_one(client)
    assert ask(client).refreshed_at is None and len(search.calls) == 1
    ask(client)
    assert len(search.calls) == 1  # pausa de reintento
    assert not (paths.base / "sugerencias.json").exists()


def test_parse_falls_back_to_line_order_when_the_id_differs() -> None:
    seeds = {"mi video": Seed("Mi video", "https://x.test/1")}
    line = json.dumps(
        {
            "id": "Mi%20video",  # no es idéntico a la consulta enviada
            "entries": [{"url": YT + "abc", "title": "Otro"}],
        }
    )
    [one] = related.parse(line, seeds, set(), 4)
    assert one.url == YT + "abc" and one.reason == "Mi video"


def test_adult_downloads_and_hot_reactions_are_never_youtube_seeds(
    parts: tuple[TestClient, FakeSearch, Paths],
) -> None:
    from test_api_real import add, state, wait

    client, search, _ = parts
    # Una descarga de sitio +18 y una reacción «hot» +18 NO deben buscarse en YouTube
    client.post(
        f"{V1}/reactions",
        headers=HEADERS,
        json={
            "url": "https://www.xvideos.com/video123/algo",
            "title": "Titulo adulto hot",
            "value": "hot",
        },
    )
    job = add(client, "https://www.eporner.com/video-abc/adulto/").created[0].id
    wait(lambda: state(client, job).state is JobState.COMPLETED)
    res = ask(client, refresh=True)
    assert search.calls == []
    assert all(i.kind is not SuggestionKind.RELATED for i in res.items)
