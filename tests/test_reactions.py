"""«Me encendió» / «no me prendió»: efectos, envío al principal y menú."""

from pathlib import Path

from fastapi.testclient import TestClient
from test_api import V1
from test_queue import clip  # noqa: F401  (fixture: video de prueba)
from test_recommend import put, recommend
from test_suggest import FakeSearch, finish_one, parts  # noqa: F401  (fixture)

from core.api_schema import (
    DeviceReactionsList,
    ReactionList,
    SuggestionKind,
    SuggestionList,
)
from core.storage.paths import Paths
from core.suggest.reactions import FILE, ReactionStore


def react(client: TestClient, url: str, value: str | None, title: str = "T") -> None:
    reply = client.put(
        f"{V1}/reactions", json={"url": url, "title": title, "value": value}
    )
    assert reply.status_code == 200, reply.text


def test_store_replaces_removes_and_survives_damage(tmp_path: Path) -> None:
    store = ReactionStore(tmp_path)
    assert store.read() == []
    store.set("https://a.test/v?x=1", "A", "hot")
    assert [r.value for r in store.set("https://a.test/v?x=1", "A", "cold")] == ["cold"]
    assert store.set("https://a.test/v?x=1", "A", None) == []
    (tmp_path / FILE).write_text("{roto")
    assert store.read() == []


def test_cold_items_are_never_suggested_again(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
    tmp_path: Path,
) -> None:
    client = parts[0]
    sync = tmp_path / "sync"
    sync.mkdir()
    put(client, sync_dir=str(sync), sync_main=True, device_name="Principal")
    recommend(client, "https://a.test/para-todos")
    put(client, sync_main=False, device_name="Portatil")
    finish_one(client)
    shown = SuggestionList.model_validate(client.get(f"{V1}/suggestions").json())
    assert any(i.url == "https://a.test/para-todos" for i in shown.items)
    react(client, "https://a.test/para-todos", "cold")
    after = SuggestionList.model_validate(client.get(f"{V1}/suggestions").json())
    assert not [i for i in after.items if i.url == "https://a.test/para-todos"]
    saved = ReactionList.model_validate(client.get(f"{V1}/reactions").json())
    assert [r.value for r in saved.items] == ["cold"]
    assert all(i.kind is not SuggestionKind.RECOMMENDED for i in after.items)


def test_hot_reactions_reach_the_main_pc_only_with_permission(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
    tmp_path: Path,
) -> None:
    client = parts[0]
    sync = tmp_path / "sync"
    sync.mkdir()
    put(client, sync_dir=str(sync), sync_main=False, device_name="Portatil")
    react(client, "https://a.test/caliente", "hot", "Algo caliente")
    assert not list(sync.glob("reacciones-*.json"))  # sin permiso no se comparte
    client.put(f"{V1}/tastes", json={"adult": True, "tags": ["erotico"], "share": True})
    react(client, "https://a.test/caliente", "hot", "Algo caliente")
    assert [p.name for p in sync.glob("reacciones-*.json")] == [
        "reacciones-Portatil.json"
    ]
    assert client.get(f"{V1}/reactions/others").json() == {
        "items": []
    }  # no es el principal
    put(client, sync_main=True, device_name="Principal")
    others = DeviceReactionsList.model_validate(
        client.get(f"{V1}/reactions/others").json()
    )
    assert [d.device for d in others.items] == ["Portatil"]
    assert others.items[0].items[0].title == "Algo caliente"
