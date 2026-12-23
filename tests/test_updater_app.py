"""Actualizador de la app: versiones, manifiesto, descarga verificada y endpoints."""

import hashlib
import json
from pathlib import Path

import pytest
from webserver import Site

from core.updater import app
from core.updater.ytdlp import UpdateError


@pytest.fixture
def site():  # type: ignore[no-untyped-def]
    server = Site().start()
    yield server
    server.stop()


def manifest_json(site: Site, data: bytes, version: str = "2099.01.01.5") -> str:
    return json.dumps(
        {
            "version": version,
            "url": f"{site.base}/Descargador-Setup.exe",
            "sha256": hashlib.sha256(data).hexdigest(),
            "notes": "cambios",
        }
    )


def test_version_order_and_dev_never_updates() -> None:
    assert app.parse_version("2026.12.05.7") == (2026, 12, 5, 7)
    assert app.parse_version("dev") is None
    assert app.is_newer("2026.12.05.8", "2026.12.05.7")
    assert app.is_newer("2026.12.06.1", "2026.12.05.99")
    assert not app.is_newer("2026.12.05.7", "2026.12.05.7")
    assert not app.is_newer("2026.12.05.6", "2026.12.05.7")
    assert not app.is_newer("2026.12.05.8", "dev")
    assert not app.is_newer("basura", "2026.12.05.7")


def test_manifest_is_read_and_validated(site: Site) -> None:
    site.add("/version.json", manifest_json(site, b"x"))
    found = app.read_manifest(f"{site.base}/version.json", allow_http=True)
    assert found.version == "2099.01.01.5" and found.notes == "cambios"
    with pytest.raises(UpdateError, match="origen"):  # http y host no permitidos
        app.read_manifest(f"{site.base}/version.json")


@pytest.mark.parametrize(
    "body",
    [
        "no es json",
        "[1]",
        '{"version": "x"}',
        '{"version":"dev","url":"u","sha256":"a"}',
    ],
)
def test_invalid_manifest_is_a_clear_error(site: Site, body: str) -> None:
    site.add("/version.json", body)
    with pytest.raises(UpdateError, match="no es válida"):
        app.read_manifest(f"{site.base}/version.json", allow_http=True)
    with pytest.raises(UpdateError, match="consultar"):
        app.read_manifest(f"{site.base}/missing.json", allow_http=True)


def test_download_verifies_sha256_and_discards_bad_files(
    site: Site, tmp_path: Path
) -> None:
    data = b"instalador" * 1000
    site.add("/Descargador-Setup.exe", data)
    good = app.Manifest(
        "2099.01.01.5",
        f"{site.base}/Descargador-Setup.exe",
        hashlib.sha256(data).hexdigest(),
    )
    path = app.download(good, tmp_path)
    assert path.read_bytes() == data
    bad = app.Manifest("2099.01.01.5", good.url, "0" * 64)
    with pytest.raises(UpdateError, match="SHA-256"):
        app.download(bad, tmp_path)
    assert not (tmp_path / "Descargador-Setup.exe").exists()


def test_launch_only_on_windows(tmp_path: Path) -> None:
    with pytest.raises(UpdateError, match="Windows"):
        app.launch(tmp_path / "x.exe", platform="linux")


def test_installer_waits_for_the_app_processes_and_leaves_a_log(
    tmp_path: Path,
) -> None:
    args = app.install_args(tmp_path / "Descargador-Setup.exe", (4321, 1234, 0))
    assert args[0].endswith("Descargador-Setup.exe")
    assert {"/SILENT", "/CLOSEAPPLICATIONS", "/RELAUNCH=1"} <= set(args)
    assert "/WAITPID=4321,1234" in args  # el 0 (sin padre) no se pasa
    log = [a for a in args if a.startswith("/LOG=")]
    assert log == [f"/LOG={tmp_path / 'instalacion.log'}"]


def test_apply_app_update_reads_manifest_only_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api.real_update import AppUpdateEndpoints

    monkeypatch.setattr("api.real_update.VERSION", "2026.12.01.1")
    manifest = app.Manifest("2099.01.01.5", "https://github.com/x", "a" * 64, "ok")
    calls = {"manifest": 0}
    endpoints = AppUpdateEndpoints()

    def read() -> app.Manifest:
        calls["manifest"] += 1
        return manifest

    endpoints.app_manifest = read
    endpoints.app_download = lambda m: tmp_path / "setup.exe"
    endpoints.app_launch = lambda p: None
    result = endpoints.apply_app_update()
    assert result.available and result.latest == "2099.01.01.5"
    assert calls["manifest"] == 1
