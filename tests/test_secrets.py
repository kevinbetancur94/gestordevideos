"""Pruebas de los secretos por descarga."""

import sys
from pathlib import Path

import pytest
from pydantic import SecretStr

from core.auth.secrets import SecretStore, public_proxy
from core.contracts import DownloadSpec, RequestContext
from core.storage.database import Database

JOB = "a" * 32


def spec_with_secrets() -> DownloadSpec:
    context = RequestContext(
        cookie=SecretStr("sid=SECRETO"),
        proxy="socks5://yo:SECRETO@127.0.0.1:1080",
        referer="https://example.com/",
    )
    return DownloadSpec(url="https://example.com/v", context=context)


@pytest.mark.parametrize(
    ("proxy", "expected"),
    [
        ("http://u:p@host:8080", "http://host:8080"),
        ("socks5://u:a/b#c@d@host:1", "socks5://host:1"),
        ("u:p@host:3128", "host:3128"),
        ("http://host:8080", "http://host:8080"),
        ("", ""),
        (None, None),
    ],
)
def test_public_proxy(proxy: str | None, expected: str | None) -> None:
    assert public_proxy(proxy) == expected


def test_survives_restart_without_secrets_in_database(tmp_path: Path) -> None:
    original = spec_with_secrets()
    database = Database(tmp_path / "data.db")
    job = database.add(original, original.url, "example.com")
    SecretStore(tmp_path / "secrets").save(job.id, original)
    database.close()
    assert b"SECRETO" not in (tmp_path / "data.db").read_bytes()

    database = Database(tmp_path / "data.db")
    stored = DownloadSpec.model_validate_json(database.get(job.id).spec_json)
    database.close()
    assert stored.context.proxy == "socks5://127.0.0.1:1080"
    assert SecretStore(tmp_path / "secrets").restore(job.id, stored) == original


def test_delete_and_nothing_to_hide(tmp_path: Path) -> None:
    store = SecretStore(tmp_path)
    store.save(JOB, spec_with_secrets())
    assert (tmp_path / f"{JOB}.json").exists()
    plain = DownloadSpec(url="https://example.com/v")
    store.save(JOB, plain)
    assert list(tmp_path.iterdir()) == []
    assert store.restore(JOB, plain) == plain
    store.delete(JOB)


@pytest.mark.parametrize("job_id", ["../fuera", "a" * 31, ""])
def test_rejects_unsafe_ids(tmp_path: Path, job_id: str) -> None:
    with pytest.raises(ValueError):
        SecretStore(tmp_path).save(job_id, spec_with_secrets())


@pytest.mark.skipif(sys.platform == "win32", reason="permisos POSIX")
def test_permissions(tmp_path: Path) -> None:
    SecretStore(tmp_path).save(JOB, spec_with_secrets())
    assert (tmp_path / f"{JOB}.json").stat().st_mode & 0o777 == 0o600
