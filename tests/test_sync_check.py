"""«Probar carpeta»: qué ve la app en la carpeta sincronizada."""

from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from test_api import V1
from test_queue import clip  # noqa: F401  (fixture: video de prueba)
from test_recommend import put
from test_suggest import FakeSearch, parts  # noqa: F401  (fixture)

from core.api_schema import SyncCheck, SyncDevice
from core.storage.paths import Paths
from ui.settings_controller import sync_report


def check(client: TestClient) -> SyncCheck:
    reply = client.get(f"{V1}/sync/check")
    assert reply.status_code == 200, reply.text
    return SyncCheck.model_validate(reply.json())


def test_check_reports_each_state(
    parts: tuple[TestClient, FakeSearch, Paths],  # noqa: F811
    tmp_path: Path,
) -> None:
    client = parts[0]
    assert check(client).status == "no_folder"
    put(client, sync_dir=str(tmp_path / "no-existe"), device_name="Principal")
    assert check(client).status == "missing"
    sync = tmp_path / "sync"
    sync.mkdir()
    put(client, sync_dir=str(sync), device_name="Principal")
    (sync / "historial-Portatil.jsonl").write_text("")
    (sync / "gustos-Portatil.json").write_text("{}")
    (sync / "reacciones-Torre.json").write_text("{}")
    (sync / "recomendaciones.json").write_text("{}")
    result = check(client)
    assert result.status == "ok" and result.has_recommendations
    names = {d.name: d.files for d in result.devices}
    assert names == {"Portatil": ["historial", "gustos"], "Torre": ["reacciones"]} or {
        k: sorted(v) for k, v in names.items()
    } == {"Portatil": ["gustos", "historial"], "Torre": ["reacciones"]}
    assert not list(sync.glob("prueba-*"))  # la prueba no deja basura


def test_report_text_explains_each_case() -> None:
    assert "elegido" in sync_report(SyncCheck(status="no_folder"))
    assert "no existe" in sync_report(SyncCheck(status="missing"))
    text = sync_report(
        SyncCheck(
            status="ok",
            devices=[
                SyncDevice(
                    name="Portatil", last_seen=datetime.now(UTC), files=["historial"]
                )
            ],
            has_recommendations=True,
        )
    )
    assert "Portatil" in text and "historial" in text and "recomendaciones" in text
    assert "Aún no hay archivos" in sync_report(SyncCheck(status="ok"))
