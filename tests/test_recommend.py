"""Recomendaciones del PC principal a los demás por la carpeta sincronizada."""

from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from pytestqt.qtbot import QtBot
from test_api import V1
from test_queue import clip  # noqa: F401  (fixture: video de prueba)
from test_suggest import FakeSearch, finish_one, parts  # noqa: F401  (fixture)

from core.api_schema import (
    Recommendation,
    RecommendationList,
    Settings,
    SuggestionKind,
    SuggestionList,
)
from core.storage.paths import Paths
from core.suggest.recommend import FILE, MAX, RecommendStore
from ui.suggestions_controller import can_recommend


def rec(n: int, target: str | None = None) -> Recommendation:
    return Recommendation(
        id=f"r{n}",
        url=f"https://sitio.test/v/{n}",
        title=f"Video {n}",
        target=target,
        author="Principal",
        created_at=datetime.now(UTC),
    )


def test_store_keeps_the_last_ten_replaces_repeats_and_survives_damage(
    tmp_path: Path,
) -> None:
    store = RecommendStore(tmp_path)
    assert store.read() == []
    for n in range(MAX + 2):
        store.add(rec(n))
    kept = store.read()
    assert [r.id for r in kept] == [f"r{n}" for n in range(2, MAX + 2)]
    assert len(kept) == MAX
    again = store.add(rec(5))  # la misma URL: sube al final, no se duplica
    assert [r.id for r in again][-1] == "r5" and len(again) == MAX
    (tmp_path / FILE).write_text("{roto")
    assert store.read() == []
    (tmp_path / FILE).write_text('{"items": [{"x": 1}, 5]}')
    assert store.read() == []


def put(client: TestClient, **changes: object) -> None:
    settings = client.get(f"{V1}/settings").json() | changes
    assert client.put(f"{V1}/settings", json=settings).status_code == 200


def recommend(client: TestClient, url: str, **extra: object) -> RecommendationList:
    response = client.post(
        f"{V1}/recommendations", json={"url": url, "title": "T", **extra}
    )
    assert response.status_code == 200, response.text
    return RecommendationList.model_validate(response.json())


def test_only_the_main_pc_with_a_sync_folder_can_recommend(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
    tmp_path: Path,
) -> None:
    client = parts[0]
    refused = client.post(f"{V1}/recommendations", json={"url": "https://a.test/v"})
    assert refused.status_code == 409
    (tmp_path / "sync").mkdir()
    put(
        client, sync_dir=str(tmp_path / "sync"), sync_main=True, device_name="Principal"
    )
    bad = client.post(f"{V1}/recommendations", json={"url": "ftp://a.test/v"})
    assert bad.status_code == 422
    result = recommend(client, "https://a.test/v?token=secreto")
    assert result.limit == MAX and len(result.items) == 1
    assert "secreto" not in result.items[0].url  # la URL sale sin parámetros secretos


def test_other_pcs_see_recommendations_first_and_only_their_own(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
    tmp_path: Path,
) -> None:
    client = parts[0]
    sync = tmp_path / "sync"
    sync.mkdir()
    put(client, sync_dir=str(sync), sync_main=True, device_name="Principal")
    recommend(client, "https://a.test/para-todos")
    recommend(client, "https://a.test/solo-portatil", target="Portatil")
    recommend(client, "https://a.test/solo-otro", target="Otro")
    finish_one(client)
    mine = client.get(f"{V1}/suggestions").json()
    mine_recos = [i for i in mine["items"] if i["kind"] == "recommended"]
    assert [i["url"] for i in mine_recos] == [
        "https://a.test/solo-otro",
        "https://a.test/solo-portatil",
        "https://a.test/para-todos",
    ]  # el principal ve todas para gestionarlas o retirarlas
    assert mine_recos[0]["reason"].startswith("Para Otro · ")
    assert mine_recos[2]["reason"].startswith("Para todos · ")
    put(client, sync_main=False, device_name="Portatil")
    items = SuggestionList.model_validate(client.get(f"{V1}/suggestions").json()).items
    sent = [i for i in items if i.kind is SuggestionKind.RECOMMENDED]
    assert [i.url for i in sent] == [
        "https://a.test/solo-portatil",
        "https://a.test/para-todos",
    ]
    assert items[0].kind is SuggestionKind.RECOMMENDED
    assert sent[0].reason.startswith("La app te susurra: ")
    assert "Principal" not in sent[0].reason  # el autor no se muestra


def test_related_are_capped_at_ten_in_total(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
) -> None:
    from core.suggest.related import Found

    client, search, _ = parts
    search.results = [
        Found(f"V{n}", f"https://www.youtube.com/watch?v={n}", "youtube", None, 9, "x")
        for n in range(14)
    ]
    finish_one(client)
    items = SuggestionList.model_validate(client.get(f"{V1}/suggestions").json()).items
    assert len([i for i in items if i.kind is SuggestionKind.RELATED]) == 10


def test_can_recommend_needs_main_and_folder() -> None:
    assert not can_recommend(Settings(download_dir="/x"))
    assert not can_recommend(Settings(download_dir="/x", sync_main=True))
    assert can_recommend(Settings(download_dir="/x", sync_main=True, sync_dir="/s"))


def test_view_bar_is_hidden_until_main_and_emits_the_link(qtbot: QtBot) -> None:
    from ui import fonts
    from ui.views.suggestions import SuggestionsView

    fonts.load()
    view = SuggestionsView()
    qtbot.addWidget(view)
    view.show()
    assert not view.reco_bar.isVisible()
    view.reco_bar.setVisible(True)
    got: list[tuple[str, str, str]] = []
    view.recommend.connect(lambda link, note, to: got.append((link, note, to)))
    view.set_targets(["Portatil"])
    view.reco_target.setCurrentIndex(1)
    view.reco_field.setText("  https://a.test/v ")
    view.reco_note.setText(" para ver con calma ")
    view.reco_button.click()
    assert got == [("https://a.test/v", "para ver con calma", "Portatil")]


def test_teaser_uses_the_note_or_a_stable_phrase_by_title() -> None:
    from core.suggest.teasers import PREFIX, clean_note, teaser

    assert (
        teaser("Lo que sea", "  para ver   con calma ") == PREFIX + "para ver con calma"
    )
    assert clean_note("   ") is None and len(clean_note("x" * 500) or "") == 140
    one = teaser("Noche de lencería y pasión")
    assert one == teaser("Noche de lencería y pasión")  # siempre la misma
    assert one.startswith(PREFIX) and teaser("Algo sin pistas").startswith(PREFIX)


def test_dismissing_a_recommendation_hides_it_only_on_this_pc(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
    tmp_path: Path,
) -> None:
    client = parts[0]
    sync = tmp_path / "sync"
    sync.mkdir()
    put(client, sync_dir=str(sync), sync_main=True, device_name="Principal")
    keep = recommend(client, "https://a.test/queda").items[-1]
    gone = recommend(client, "https://a.test/se-va").items[-1]
    finish_one(client)
    put(client, sync_main=False, device_name="Portatil")
    assert client.delete(f"{V1}/recommendations/no-existe").status_code == 404
    left = client.delete(f"{V1}/recommendations/{gone.id}")
    assert left.status_code == 200
    # el archivo compartido no se toca: otros PCs y el principal lo siguen viendo
    assert len(RecommendationList.model_validate(left.json()).items) == 2
    items = SuggestionList.model_validate(client.get(f"{V1}/suggestions").json()).items
    sent = [i.url for i in items if i.kind is SuggestionKind.RECOMMENDED]
    assert sent == ["https://a.test/queda"] and keep.id
    # no cuenta como «no me prendió»: los gustos no cambian
    assert client.get(f"{V1}/reactions").json()["items"] == []


def test_the_main_pc_retracts_a_recommendation_for_everyone(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
    tmp_path: Path,
) -> None:
    client = parts[0]
    sync = tmp_path / "sync"
    sync.mkdir()
    put(client, sync_dir=str(sync), sync_main=True, device_name="Principal")
    first = recommend(client, "https://a.test/uno").items[-1]
    recommend(client, "https://a.test/dos")
    result = client.delete(f"{V1}/recommendations/{first.id}")
    assert [r.url for r in RecommendationList.model_validate(result.json()).items] == [
        "https://a.test/dos"
    ]
    assert [r.url for r in RecommendStore(sync).read()] == ["https://a.test/dos"]
    put(client, sync_dir="")
    assert client.delete(f"{V1}/recommendations/x").status_code == 409


def test_main_pc_keeps_all_three_recommendations_and_picks_best_thumb(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
    tmp_path: Path,
) -> None:
    from api.real_recommend import _pick_thumb

    assert (
        _pick_thumb(
            [
                "https://c.test/small.jpg",
                "https://c.test/best.jpg",
                "https://c.test/high.avif",
            ]
        )
        == "https://c.test/best.jpg"
    )
    client = parts[0]
    sync = tmp_path / "sync"
    sync.mkdir()
    put(client, sync_dir=str(sync), sync_main=True, device_name="Principal")
    finish_one(client)  # ya descargado en este PC
    recommend(client, "https://a.test/1")
    recommend(client, "https://a.test/2")
    recommend(client, "https://a.test/3")
    items = SuggestionList.model_validate(client.get(f"{V1}/suggestions").json()).items
    sent = [i.url for i in items if i.kind is SuggestionKind.RECOMMENDED]
    assert sent == ["https://a.test/3", "https://a.test/2", "https://a.test/1"]


def test_main_pc_sees_when_others_reveal_watch_download_or_dismiss(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
    tmp_path: Path,
) -> None:
    client = parts[0]
    sync = tmp_path / "sync"
    sync.mkdir()
    put(client, sync_dir=str(sync), sync_main=True, device_name="Principal")
    item = recommend(client, "https://a.test/vip").items[-1]
    before = SuggestionList.model_validate(client.get(f"{V1}/suggestions").json()).items
    assert before[0].reason == "Para todos · Aún sin ver"

    put(client, sync_main=False, device_name="Portatil")
    for action in ("revealed", "opened", "downloaded"):
        res = client.post(
            f"{V1}/recommendations/status",
            json={"url": "https://a.test/vip", "action": action},
        )
        assert res.status_code == 204
    assert client.delete(f"{V1}/recommendations/{item.id}").status_code == 200

    put(client, sync_main=True, device_name="Principal")
    after = SuggestionList.model_validate(client.get(f"{V1}/suggestions").json()).items
    reason = after[0].reason
    assert "Portatil:" in reason
    assert "destapó" in reason and "vio" in reason
    assert "descargó" in reason and "eliminó" in reason
