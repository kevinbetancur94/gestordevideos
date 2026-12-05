"""Historial compartido: archivos por PC, lectura solo en el principal."""

import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import HEADERS, TOKEN, V1
from test_queue import FakeEngine, clip  # noqa: F401  (clip es un fixture)

from api.real import RealBackend
from api.server import create_app
from core.api_schema import Download, DownloadList
from core.contracts import JobState
from core.storage import config
from core.storage.paths import Paths
from core.sync import share

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def download(
    job_id: str = "a1", state: JobState = JobState.COMPLETED, **extra: object
) -> Download:
    fields: dict[str, object] = {
        "id": job_id, "url": "https://site.test/watch?v=abc&token=SECRETO",
        "title": "Clip", "site": "site.test", "state": state, "paused": False,
        "dismissed": False, "is_live": False, "quality": "720p",
        "path": "/home/kev/V/clip.mp4",
        "size_bytes": 1000, "duration_s": 5.0, "thumbnail_url": None, "error": None,
        "progress": None, "created_at": NOW, "finished_at": NOW,
    }  # fmt: skip
    return Download.model_validate(fields | extra)


def test_writer_records_only_final_states_once(tmp_path: Path) -> None:
    writer = share.ShareWriter(tmp_path, "PC Trabajo")
    assert writer.path.name == "historial-PC-Trabajo.jsonl"
    assert not writer.record(download(state=JobState.DOWNLOADING))
    assert writer.record(download())
    assert not writer.record(download())  # sin cambios: no repite
    assert writer.record(download(state=JobState.FAILED))  # cambió
    assert len(writer.path.read_text().splitlines()) == 2


def test_line_has_no_secrets_or_full_paths(tmp_path: Path) -> None:
    writer = share.ShareWriter(tmp_path, "PC")
    writer.record(download())
    line = json.loads(writer.path.read_text())
    assert "SECRETO" not in json.dumps(line) and "v=abc" in line["url"]
    assert line["file"] == "clip.mp4" and "/home/kev" not in json.dumps(line)
    assert {"path", "cookie", "headers", "log"}.isdisjoint(line)


def test_reader_merges_other_pcs_and_skips_its_own(tmp_path: Path) -> None:
    for name in ("Casa", "Portatil", "Principal"):
        share.ShareWriter(tmp_path, name).record(download(job_id=f"id-{name}"))
    items = share.ShareReader(tmp_path, "Principal").items()
    assert sorted(d.device or "" for d in items) == ["Casa", "Portatil"]
    assert all(share.is_remote_id(d.id) and d.path is None for d in items)


def test_last_line_wins_and_tombstones_remove(tmp_path: Path) -> None:
    writer = share.ShareWriter(tmp_path, "Casa")
    writer.record(
        download(state=JobState.FAILED, error={"code": "network", "detail": ""})
    )
    writer.record(download())
    [only] = share.ShareReader(tmp_path, "Principal").items()
    assert only.state is JobState.COMPLETED
    writer.forget("a1")
    assert share.ShareReader(tmp_path, "Principal").items() == []


def test_broken_lines_and_missing_folder_are_harmless(tmp_path: Path) -> None:
    writer = share.ShareWriter(tmp_path, "Casa")
    writer.record(download())
    with writer.path.open("a") as out:
        out.write("{esto no es json\n[1,2]\n{}\n")
    assert len(share.ShareReader(tmp_path, "X").items()) == 1
    assert share.ShareReader(tmp_path / "no-existe", "X").items() == []


def test_reader_picks_up_new_lines_after_a_change(tmp_path: Path) -> None:
    writer = share.ShareWriter(tmp_path, "Casa")
    reader = share.ShareReader(tmp_path, "Principal")
    assert reader.items() == []
    writer.record(download("uno"))
    assert len(reader.items()) == 1
    writer.record(download("dos"))
    assert len(reader.items()) == 2


# --- a través de la API real


def make_client(
    root: Path, clip_file: Path, name: str, shared: Path, main: bool
) -> TestClient:
    paths = Paths(root)
    settings = config.default_settings()
    settings.download_dir = str(root / "salida")
    settings.device_name, settings.sync_dir = name, str(shared)
    settings.sync_main = main
    config.save(settings, paths.settings)
    backend = RealBackend(
        paths,
        lambda s, j: FakeEngine(clip_file),
        resolver=lambda host: ["93.184.216.34"],
        tick_s=0.02,
    )
    return TestClient(
        create_app(backend, TOKEN), base_url="http://127.0.0.1", headers=HEADERS
    )


@pytest.fixture
def pcs(tmp_path: Path, clip: Path) -> Iterator[Callable[[str, bool], TestClient]]:  # noqa: F811
    shared = tmp_path / "nube"
    opened: list[TestClient] = []

    def open_pc(name: str, main: bool) -> TestClient:
        client = make_client(tmp_path / name, clip, name, shared, main)
        client.__enter__()
        opened.append(client)
        return client

    yield open_pc
    for client in opened:
        client.__exit__(None, None, None)


def finish(client: TestClient, url: str) -> str:
    import time

    created = client.post(f"{V1}/downloads", json={"items": [{"url": url}]}).json()
    job = created["created"][0]["id"]
    deadline = time.monotonic() + 20
    while True:
        found = DownloadList.model_validate(client.get(f"{V1}/history").json()).items
        mine = next((d for d in found if d.id == job), None)
        if mine and mine.state is JobState.COMPLETED:
            return str(job)
        assert time.monotonic() < deadline, "tiempo agotado"
        time.sleep(0.02)


def history(client: TestClient, query: str = "") -> list[Download]:
    reply = client.get(f"{V1}/history{query}")
    assert reply.status_code == 200, reply.text
    return DownloadList.model_validate(reply.json()).items


def test_only_the_main_pc_sees_the_others(
    pcs: Callable[[str, bool], TestClient],
) -> None:
    casa, portatil = pcs("Casa", False), pcs("Portatil", False)
    principal = pcs("Principal", True)
    finish(casa, "https://example.test/de-casa")
    finish(portatil, "https://example.test/del-portatil")
    own = finish(principal, "https://example.test/propia")
    seen = {d.url.rsplit("/", 1)[1]: d.device for d in history(principal)}
    assert seen == {
        "de-casa": "Casa",
        "del-portatil": "Portatil",
        "propia": "Principal",
    }
    assert [d.id for d in history(principal, "?device=Principal")] == [own]
    assert [d.device for d in history(principal, "?device=Casa")] == ["Casa"]
    assert [d.url.rsplit("/", 1)[1] for d in history(principal, "?q=portatil")] == [
        "del-portatil"
    ]
    # los demás PCs siguen viendo solo lo suyo, sin columna de PC
    assert [d.device for d in history(casa)] == [None]
    assert len(history(portatil)) == 1


def test_remote_items_are_read_only_and_can_be_hidden(
    pcs: Callable[[str, bool], TestClient],
) -> None:
    casa, principal = pcs("Casa", False), pcs("Principal", True)
    finish(casa, "https://example.test/de-casa")
    [remote] = [d for d in history(principal) if d.device == "Casa"]
    assert principal.post(f"{V1}/downloads/{remote.id}/retry").status_code == 404
    assert principal.delete(f"{V1}/history/{remote.id}").status_code == 204
    assert [d for d in history(principal) if d.device == "Casa"] == []
    assert len(history(casa)) == 1  # en su PC sigue intacta


def test_deleting_on_a_pc_removes_it_from_the_main_view(
    pcs: Callable[[str, bool], TestClient],
) -> None:
    casa, principal = pcs("Casa", False), pcs("Principal", True)
    job = finish(casa, "https://example.test/de-casa")
    assert any(d.device == "Casa" for d in history(principal))
    assert casa.delete(f"{V1}/history/{job}").status_code == 204
    assert not any(d.device == "Casa" for d in history(principal))


def test_unreachable_folder_never_breaks_a_download(
    tmp_path: Path,
    clip: Path,  # noqa: F811
) -> None:
    blocked = tmp_path / "archivo"
    blocked.write_text("no es una carpeta")
    client = make_client(tmp_path / "pc", clip, "Casa", blocked, False)
    with client:
        finish(client, "https://example.test/x")
        assert len(history(client)) == 1
