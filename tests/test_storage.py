"""Pruebas de la base de datos y de la configuración."""

import sqlite3
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr

from core.contracts import (
    DownloadSpec,
    ErrorCode,
    JobState,
    RequestContext,
)
from core.storage import config
from core.storage.database import Database, InvalidTransition


@pytest.fixture
def db(tmp_path: Path):  # type: ignore[no-untyped-def]
    database = Database(tmp_path / "data.db")
    yield database
    database.close()


def add(db: Database, url: str = "https://example.com/v/1") -> str:
    return db.add(DownloadSpec(url=url), url, "example.com").id


def test_cookie_is_never_stored(db: Database) -> None:
    context = RequestContext(
        cookie=SecretStr("sesion=secreta"), referer="https://example.com/"
    )
    job = db.add(DownloadSpec(url="https://a.test/x", context=context), "x", "a.test")
    restored = DownloadSpec.model_validate_json(job.spec_json)
    assert restored.context.cookie is None
    assert restored.context.referer == "https://example.com/"
    assert "cookie" not in job.spec_json


def test_state_machine_and_errors(db: Database) -> None:
    job_id = add(db)
    with pytest.raises(InvalidTransition):
        db.set_state(job_id, JobState.COMPLETED)
    failed = db.set_state(job_id, JobState.FAILED, ErrorCode.TIMEOUT, "sin respuesta")
    assert failed.error_code is ErrorCode.TIMEOUT and failed.finished_at
    retried = db.set_state(job_id, JobState.QUEUED)
    assert retried.error_code is None and retried.finished_at is None


def test_recover_and_persistence(tmp_path: Path) -> None:
    first = Database(tmp_path / "data.db")
    running, failed = add(first), add(first, "https://example.com/v/2")
    first.set_state(running, JobState.RESOLVING)
    first.set_state(failed, JobState.FAILED, ErrorCode.NETWORK)
    first.close()
    second = Database(tmp_path / "data.db")
    assert second.recover() == 1
    assert second.get(running).state is JobState.QUEUED
    assert second.get(failed).state is JobState.FAILED
    second.close()


def test_pending_skips_paused_and_keeps_order(db: Database) -> None:
    ids = [add(db, f"https://example.com/{n}") for n in range(3)]
    db.update(ids[1], paused=True)
    assert [job.id for job in db.pending()] == [ids[0], ids[2]]


def test_duplicates_by_url_and_media_id(db: Database) -> None:
    job_id = add(db)
    db.update(job_id, extractor="demo", media_id="42")
    assert db.find_duplicate("https://example.com/v/1")
    assert db.find_duplicate("otra", "demo", "42")
    assert db.find_duplicate("otra") is None
    assert db.find_duplicate("https://example.com/v/1", exclude_id=job_id) is None
    db.set_state(job_id, JobState.CANCELED)
    assert db.find_duplicate("https://example.com/v/1") is None


def test_search_escapes_wildcards(db: Database) -> None:
    first, second = add(db), add(db, "https://example.com/v/2")
    db.update(first, title="100% real")
    db.update(second, title="1000 reales")
    items, total = db.search("100%")
    assert total == 1 and items[0].id == first
    assert db.search(limit=1)[1] == 2
    assert db.delete(first) and not db.delete(first)
    with pytest.raises(KeyError):
        db.get(first)


def test_update_rejects_protected_columns(db: Database) -> None:
    with pytest.raises(ValueError):
        db.update(add(db), state="completed")


def test_newer_database_is_rejected(tmp_path: Path) -> None:
    raw = sqlite3.connect(tmp_path / "new.db")
    raw.execute("PRAGMA user_version=99")
    raw.close()
    with pytest.raises(RuntimeError):
        Database(tmp_path / "new.db")


def test_config_roundtrip_and_reset(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    assert config.load(path) == config.default_settings()
    assert not path.exists()
    custom = config.default_settings().model_copy(
        update={"download_dir": 'C:\\Videos\\ñ "x" \x7f', "max_concurrent": 5}
    )
    config.save(custom, path)
    assert config.load(path) == custom
    assert list(tmp_path.glob("*.tmp")) == []
    assert config.reset(path) == config.default_settings() == config.load(path)


@pytest.mark.parametrize("text", ["max_concurrent = 99", "otra = 1", "= roto"])
def test_config_invalid(tmp_path: Path, text: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(config.ConfigError):
        config.load(path)


@pytest.mark.skipif(sys.platform == "win32", reason="permisos POSIX")
def test_config_permissions(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    config.reset(path)
    assert path.stat().st_mode & 0o777 == 0o600
