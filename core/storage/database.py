"""Cola e historial en SQLite, con migraciones por `PRAGMA user_version`."""

import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.auth.secrets import strip_secrets
from core.contracts import (
    DownloadSpec,
    ErrorCode,
    JobState,
    Model,
    can_transition,
)

_SCHEMA_V1 = """
CREATE TABLE downloads (
  id TEXT PRIMARY KEY,
  url TEXT NOT NULL,
  url_normalized TEXT NOT NULL,
  engine TEXT,
  extractor TEXT,
  media_id TEXT,
  title TEXT,
  uploader TEXT,
  site TEXT,
  domain TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('queued','resolving','downloading',
    'processing','completed','failed','canceled')),
  paused INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0,1)),
  dismissed INTEGER NOT NULL DEFAULT 0 CHECK (dismissed IN (0,1)),
  is_live INTEGER NOT NULL DEFAULT 0 CHECK (is_live IN (0,1)),
  spec_json TEXT NOT NULL,
  quality TEXT,
  path TEXT,
  work_dir TEXT,
  thumbnail_url TEXT,
  size_bytes INTEGER,
  duration_s REAL,
  avg_speed_bps REAL,
  attempts INTEGER NOT NULL DEFAULT 0,
  error_code TEXT,
  error_detail TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE INDEX idx_downloads_state ON downloads(state, created_at);
CREATE INDEX idx_downloads_url ON downloads(url_normalized);
CREATE INDEX idx_downloads_media ON downloads(extractor, media_id);
"""
# Quitada del historial pero con el archivo en la biblioteca.
_SCHEMA_V2 = """
ALTER TABLE downloads ADD COLUMN archived INTEGER NOT NULL DEFAULT 0
  CHECK (archived IN (0,1));
"""
MIGRATIONS: tuple[str, ...] = (_SCHEMA_V1, _SCHEMA_V2)

# Columnas que se pueden cambiar sin pasar por la máquina de estados.
_EDITABLE = frozenset(
    {
        "engine",
        "extractor",
        "media_id",
        "title",
        "uploader",
        "site",
        "is_live",
        "quality",
        "path",
        "work_dir",
        "thumbnail_url",
        "size_bytes",
        "duration_s",
        "avg_speed_bps",
        "attempts",
        "dismissed",
        "archived",
        "paused",
        "spec_json",
    }
)


class InvalidTransition(Exception):
    """Cambio de estado que la máquina de estados no permite."""


class JobRecord(Model):
    """Fila completa de una descarga."""

    id: str
    url: str
    url_normalized: str
    engine: str | None
    extractor: str | None
    media_id: str | None
    title: str | None
    uploader: str | None
    site: str | None
    domain: str
    state: JobState
    paused: bool
    dismissed: bool
    archived: bool = False
    is_live: bool
    spec_json: str
    quality: str | None
    path: str | None
    work_dir: str | None
    thumbnail_url: str | None
    size_bytes: int | None
    duration_s: float | None
    avg_speed_bps: float | None
    attempts: int
    error_code: ErrorCode | None
    error_detail: str | None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None


def _now() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    """Acceso seguro entre hilos a la tabla de descargas."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self) -> None:
        version = int(self._db.execute("PRAGMA user_version").fetchone()[0])
        if version > len(MIGRATIONS):
            self._db.close()
            raise RuntimeError(f"base de datos de una versión más nueva: {version}")
        for number in range(version, len(MIGRATIONS)):
            self._db.executescript(
                f"BEGIN;{MIGRATIONS[number]}PRAGMA user_version={number + 1};COMMIT;"
            )

    def close(self) -> None:
        """Cierra la conexión."""
        with self._lock:
            self._db.close()

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[JobRecord]:
        with self._lock:
            rows = self._db.execute(sql, params).fetchall()
        return [JobRecord.model_validate(dict(row)) for row in rows]

    def _execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._lock, self._db:
            return self._db.execute(sql, params).rowcount

    def add(self, spec: DownloadSpec, url_normalized: str, domain: str) -> JobRecord:
        """Encola una descarga sin secretos; ver `SecretStore`."""
        job_id, now = uuid.uuid4().hex, _now()
        self._execute(
            "INSERT INTO downloads (id,url,url_normalized,domain,state,spec_json,"
            "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                job_id,
                spec.url,
                url_normalized,
                domain,
                JobState.QUEUED,
                strip_secrets(spec).model_dump_json(exclude={"context": {"cookie"}}),
                now,
                now,
            ),
        )
        return self.get(job_id)

    def get(self, job_id: str) -> JobRecord:
        """Devuelve una descarga o lanza `KeyError`."""
        found = self._query("SELECT * FROM downloads WHERE id=?", (job_id,))
        if not found:
            raise KeyError(job_id)
        return found[0]

    def update(self, job_id: str, **fields: str | float | None) -> JobRecord:
        """Actualiza columnas editables (no el estado)."""
        unknown = set(fields) - _EDITABLE
        if unknown:
            raise ValueError(f"columnas no editables: {sorted(unknown)}")
        fields["updated_at"] = _now()
        columns = ",".join(f"{name}=?" for name in fields)  # nombres ya validados
        self._execute(
            f"UPDATE downloads SET {columns} WHERE id=?", (*fields.values(), job_id)
        )
        return self.get(job_id)

    def set_state(
        self,
        job_id: str,
        target: JobState,
        error_code: ErrorCode | None = None,
        error_detail: str | None = None,
    ) -> JobRecord:
        """Cambia de estado validando la transición. El detalle llega redactado."""
        with self._lock:
            current = self.get(job_id).state
            if not can_transition(current, target):
                raise InvalidTransition(f"{current} -> {target}")
            now = _now()
            ended = target in (JobState.COMPLETED, JobState.FAILED, JobState.CANCELED)
            self._execute(
                "UPDATE downloads SET state=?,error_code=?,error_detail=?,"
                "updated_at=?,finished_at=?,dismissed=0 WHERE id=?",
                (
                    target,
                    error_code,
                    error_detail,
                    now,
                    now if ended else None,
                    job_id,
                ),
            )
            return self.get(job_id)

    def recover(self) -> int:
        """Tras un cierre, devuelve a la cola lo que quedó a medias."""
        return self._execute(
            "UPDATE downloads SET state='queued',updated_at=? "
            "WHERE state IN ('resolving','downloading','processing')",
            (_now(),),
        )

    def pending(self) -> list[JobRecord]:
        """Descargas en cola no pausadas, las más antiguas primero."""
        return self._query(
            "SELECT * FROM downloads WHERE state='queued' AND paused=0 "
            "ORDER BY created_at, rowid"
        )

    def find_duplicate(
        self,
        url_normalized: str,
        extractor: str | None = None,
        media_id: str | None = None,
        exclude_id: str = "",
    ) -> JobRecord | None:
        """Busca por URL o por ID; lo cancelado o fallido no cuenta."""
        found = self._query(
            "SELECT * FROM downloads WHERE id<>? "
            "AND state NOT IN ('failed','canceled') "
            "AND (url_normalized=? OR (extractor=? AND media_id=?)) LIMIT 1",
            (exclude_id, url_normalized, extractor, media_id),
        )
        return found[0] if found else None

    def search(
        self,
        text: str = "",
        state: JobState | None = None,
        site: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[JobRecord], int]:
        """Historial filtrado, lo más reciente primero, y el total."""
        clauses, params = ["1=1"], list[Any]()
        if text:
            escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            clauses.append("(title LIKE ? ESCAPE '\\' OR url LIKE ? ESCAPE '\\')")
            params += [f"%{escaped}%"] * 2
        if state:
            clauses.append("state=?")
            params.append(state)
        if site:
            clauses.append("site=?")
            params.append(site)
        where = " AND ".join(clauses)
        with self._lock:
            total = int(
                self._db.execute(
                    f"SELECT COUNT(*) FROM downloads WHERE {where}", params
                ).fetchone()[0]
            )
            items = self._query(
                f"SELECT * FROM downloads WHERE {where} "
                "ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            )
        return items, total

    def delete(self, job_id: str) -> bool:
        """Quita una descarga del historial; no toca archivos."""
        return self._execute("DELETE FROM downloads WHERE id=?", (job_id,)) > 0
