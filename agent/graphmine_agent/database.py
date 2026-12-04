from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from typing import Any

from .history import HistoryStore
from .identity import current_principal
from .models import (
    ConversationEvent,
    FeedbackCreate,
    FeedbackRecord,
    JobRecord,
    JobStatus,
    ResultRecord,
    SessionRecord,
    StoredFile,
    utc_now,
)

# 1: sessions carry owner_id and accounts keep workspaces private. Code that
# predates a schema version must not open it, or it would ignore its protections.
# 2: durable, owner-scoped datasets survive conversation deletion and count
# against storage. Older code must not bypass that accounting.
# 3: explicitly shared project snapshots and their storage accounting.
# 4: private saved connections and uploaded SQLite databases count toward storage.
# 5: temporary query previews share private blobs and count toward storage.
# 6: saved Cypher and bounded execution history are private and quota-accounted.
# 7: dataset and preview content can contain typed, reusable table artifacts.
# 8: durable owner-scoped database jobs reserve bounded metadata storage.
# 9: bounded conversation exploration settings are private and quota-accounted.
# 10: transactional dataset summaries and change tokens for indexed tables.
# 11: indexed public conversation entries and stable question numbering.
# 13: Neo4j-derived records are private to the selected database backend.
SCHEMA_VERSION = 13


class RecordNotFound(KeyError):
    pass


class SchemaVersionError(RuntimeError):
    pass


class QueueCapacityError(ValueError):
    def __init__(self, *, limit: int, pending: int, requested: int):
        super().__init__(
            "The analysis queue has no room for this request. Please retry after pending analyses finish."
        )
        self.limit, self.pending, self.requested = limit, pending, requested


class Database:
    """Small durable metadata store; bulk graph/results remain in workspaces."""

    def __init__(self, path: Path, history: HistoryStore | None = None):
        self.path = path
        self.backend_settings = SimpleNamespace(data_root=path.parent)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self.history = history or HistoryStore(path.parent / "history")
        # Set by the runtime; tools that open the store directly capture nothing.
        self.capture = None
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        try:
            connection.row_factory = sqlite3.Row
            connection.create_function("casefold", 1, lambda value: (value or "").casefold(), deterministic=True)
            from .neo4j_records import register_visibility
            register_visibility(connection, self.backend_settings)
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._lock, self._connect() as connection:
            stored = connection.execute("PRAGMA user_version").fetchone()[0]
            if stored > SCHEMA_VERSION:
                raise SchemaVersionError(
                    f"{self.path} was written by a newer GraphMine (data schema "
                    f"{stored}; this version supports {SCHEMA_VERSION}). Run the newer "
                    "version, or give this one its own GRAPHMINE_AGENT_DATA_ROOT."
                )
            # Schema 12 separates private conversation payloads from problemal metadata.
            if any(row[1] == "session_id" for row in connection.execute("PRAGMA table_info(events)")):
                connection.execute("ALTER TABLE events RENAME TO conversation_events")
                # Renaming preserves indexes and trigger SQL. Recreate the old named
                # timeline triggers under their new names to avoid double execution.
                for suffix in ("insert", "update", "delete"):
                    connection.execute(f"DROP TRIGGER IF EXISTS conversation_events_{suffix}")
            from .admin_events import initialize as initialize_admin_events
            initialize_admin_events(connection)
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                  id TEXT PRIMARY KEY,
                  payload TEXT NOT NULL,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS files (
                  id TEXT PRIMARY KEY,
                  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                  role TEXT NOT NULL,
                  payload TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS files_session_idx ON files(session_id);
                CREATE TABLE IF NOT EXISTS session_exploration (
                  session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
                  revision INTEGER NOT NULL, document TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS jobs (
                  id TEXT PRIMARY KEY,
                  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                  status TEXT NOT NULL,
                  payload TEXT NOT NULL,
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS jobs_session_idx ON jobs(session_id);
                CREATE INDEX IF NOT EXISTS jobs_status_idx ON jobs(status);
                CREATE INDEX IF NOT EXISTS jobs_status_created_idx ON jobs(status,created_at);
                CREATE TABLE IF NOT EXISTS results (
                  id TEXT PRIMARY KEY,
                  job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                  payload TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS results_session_idx ON results(session_id);
                CREATE TABLE IF NOT EXISTS messages (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                  role TEXT NOT NULL,
                  mode TEXT,
                  payload TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS messages_session_idx ON messages(session_id, id);
                CREATE TABLE IF NOT EXISTS conversation_events (
                  sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                  job_id TEXT,
                  type TEXT NOT NULL,
                  payload TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS events_session_idx ON conversation_events(session_id, sequence);
                CREATE TABLE IF NOT EXISTS feedback (
                  id TEXT PRIMARY KEY,
                  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                  payload TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS feedback_session_idx ON feedback(session_id);
                CREATE TABLE IF NOT EXISTS dataset_versions (
                  id TEXT PRIMARY KEY,
                  dataset_id TEXT NOT NULL,
                  version INTEGER NOT NULL,
                  owner_id TEXT,
                  metadata TEXT NOT NULL,
                  content BLOB NOT NULL,
                  size_bytes INTEGER NOT NULL,
                  UNIQUE(dataset_id,version)
                );
                CREATE INDEX IF NOT EXISTS datasets_owner ON dataset_versions(owner_id);
                CREATE TABLE IF NOT EXISTS query_preview_blobs (
                  owner_id TEXT NOT NULL, sha256 TEXT NOT NULL,
                  content BLOB NOT NULL, size_bytes INTEGER NOT NULL,
                  PRIMARY KEY(owner_id,sha256)
                );
                CREATE TABLE IF NOT EXISTS query_previews (
                  id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
                  metadata TEXT NOT NULL, sha256 TEXT NOT NULL,
                  expires_at REAL NOT NULL,
                  FOREIGN KEY(owner_id,sha256) REFERENCES query_preview_blobs(owner_id,sha256)
                );
                CREATE INDEX IF NOT EXISTS query_previews_expiry ON query_previews(expires_at);
                CREATE INDEX IF NOT EXISTS query_previews_blob ON query_previews(owner_id,sha256);
                CREATE TABLE IF NOT EXISTS database_jobs (
                  id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
                  source_id TEXT NOT NULL, kind TEXT NOT NULL,
                  status TEXT NOT NULL, document TEXT NOT NULL,
                  request_key TEXT, request_hash TEXT NOT NULL,
                  reserved_bytes INTEGER NOT NULL,
                  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                  UNIQUE(owner_id,request_key)
                );
                CREATE INDEX IF NOT EXISTS database_jobs_queue
                  ON database_jobs(status,created_at,id);
                CREATE INDEX IF NOT EXISTS database_jobs_owner
                  ON database_jobs(owner_id,source_id,updated_at DESC,id DESC);
                CREATE TABLE IF NOT EXISTS workflow_templates (
                  id TEXT PRIMARY KEY,
                  owner_id TEXT,
                  document TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS dataset_catalog (
                  id TEXT PRIMARY KEY,
                  owner_id TEXT,
                  kind TEXT NOT NULL,
                  last_version INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS projects (
                  id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
                  name TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS project_members (
                  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                  user_id TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('editor','viewer')),
                  PRIMARY KEY(project_id,user_id)
                );
                CREATE TABLE IF NOT EXISTS project_items (
                  id TEXT PRIMARY KEY,
                  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                  metadata TEXT NOT NULL, content BLOB NOT NULL, size_bytes INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS project_notes (
                  id TEXT PRIMARY KEY,
                  item_id TEXT NOT NULL REFERENCES project_items(id) ON DELETE CASCADE,
                  author_id TEXT NOT NULL, kind TEXT NOT NULL, document TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS project_links (
                  id TEXT PRIMARY KEY,
                  item_id TEXT NOT NULL REFERENCES project_items(id) ON DELETE CASCADE,
                  token_hash TEXT NOT NULL UNIQUE, expires_at REAL NOT NULL, created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS project_items_project ON project_items(project_id);
                CREATE INDEX IF NOT EXISTS project_notes_item ON project_notes(item_id);
                CREATE TABLE IF NOT EXISTS user_connectors (
                  id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
                  document TEXT NOT NULL, content BLOB NOT NULL,
                  size_bytes INTEGER NOT NULL, sha256 TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS user_connectors_owner ON user_connectors(owner_id);
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(sessions)")
            }
            if "owner_id" not in columns:
                connection.execute("ALTER TABLE sessions ADD COLUMN owner_id TEXT")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS sessions_owner ON sessions(owner_id)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS sessions_owner_recent ON sessions(owner_id, updated_at DESC, id DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS sessions_recent ON sessions(updated_at DESC, id DESC)"
            )
            from .dataset_index import initialize

            initialize(connection)
            from .conversation_timeline import initialize as initialize_timeline

            initialize_timeline(connection, backfill=stored < 11)
            if stored < 13:
                from .neo4j_records import migrate_database
                migrate_database(connection)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _json(model: Any) -> str:
        if hasattr(model, "model_dump"):
            model = model.model_dump(mode="json")
        return json.dumps(model, ensure_ascii=False, separators=(",", ":"))

    def create_session(self, session: SessionRecord) -> SessionRecord:
        payload = self._json(session)
        with self._lock, self._connect() as connection:
            connection.execute(
                "INSERT INTO sessions(id,payload,created_at,updated_at,owner_id) VALUES(?,?,?,?,?)",
                (
                    session.id,
                    payload,
                    session.created_at.isoformat(),
                    session.updated_at.isoformat(),
                    current_principal.get().user_id
                    if current_principal.get()
                    else None,
                ),
            )
        self.history.snapshot(session.id, "session.json", session)
        self.history.record(session.id, "session.created", session)
        return session

    def get_session(self, session_id: str) -> SessionRecord:
        principal = current_principal.get()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM sessions WHERE id=?"
                + (" AND owner_id=?" if principal else ""),
                (session_id, principal.user_id) if principal else (session_id,),
            ).fetchone()
        if row is None:
            raise RecordNotFound(f"unknown session: {session_id}")
        return SessionRecord.model_validate_json(row["payload"])

    def session_owner(self, session_id: str) -> dict[str, Any] | None:
        """The owning account regardless of the caller, for training captures."""
        with self._connect() as connection:
            try:
                row = connection.execute(
                    "SELECT s.owner_id AS id, a.username AS username FROM sessions s"
                    " LEFT JOIN accounts a ON a.id = s.owner_id WHERE s.id=?",
                    (session_id,),
                ).fetchone()
            except sqlite3.OperationalError:
                # The accounts table exists only once the account service starts.
                row = connection.execute(
                    "SELECT owner_id AS id, NULL AS username FROM sessions WHERE id=?",
                    (session_id,),
                ).fetchone()
        return dict(row) if row else None

    def list_sessions(
        self, limit: int = 100, *, offset: int = 0, q: str = "",
        include_archived: bool = True, hide_empty: bool = False,
    ) -> list[SessionRecord]:
        principal = current_principal.get()
        conditions, values = [], []
        if principal:
            conditions.append("owner_id=?")
            values.append(principal.user_id)
        if not include_archived:
            conditions.append("COALESCE(json_extract(payload, '$.archived'), 0)=0")
        if hide_empty:
            # An untitled conversation nobody has used yet is not history.
            conditions.append(
                "(json_extract(payload, '$.title') IS NOT NULL"
                " OR EXISTS (SELECT 1 FROM conversation_events e WHERE e.session_id=sessions.id)"
                " OR EXISTS (SELECT 1 FROM files f WHERE f.session_id=sessions.id)"
                " OR EXISTS (SELECT 1 FROM messages m WHERE m.session_id=sessions.id))"
            )
        query = q.strip().casefold()
        if query:
            # Literal, Unicode-aware title search; % and _ are not wildcards.
            conditions.append("instr(graphmine_casefold(COALESCE(json_extract(payload, '$.title'), '')), ?) > 0")
            values.append(query)
        with self._connect() as connection:
            if query:
                connection.create_function("graphmine_casefold", 1, str.casefold, deterministic=True)
            rows = connection.execute(
                "SELECT payload FROM sessions"
                + (" WHERE " + " AND ".join(conditions) if conditions else "")
                + " ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
                (*values, limit, offset),
            ).fetchall()
        return [SessionRecord.model_validate_json(row["payload"]) for row in rows]

    def touch_session(self, session_id: str) -> None:
        self.get_session(session_id)
        with self._lock, self._connect() as connection:
            updated = self._touch_session(connection, session_id)
        self.history.snapshot(session_id, "session.json", updated)

    def update_session(self, session_id: str, changes: dict[str, Any]) -> SessionRecord:
        session = self.get_session(session_id)
        updated = session.model_copy(update={**changes, "updated_at": utc_now()})
        with self._lock, self._connect() as connection:
            connection.execute(
                "UPDATE sessions SET payload=?,updated_at=? WHERE id=?",
                (self._json(updated), updated.updated_at.isoformat(), session_id),
            )
        self.history.snapshot(session_id, "session.json", updated)
        return updated

    def delete_session(self, session_id: str) -> list[str]:
        """Delete a conversation's records; returns its job IDs for file cleanup."""
        self.get_session(session_id)
        with self._lock, self._connect() as connection:
            jobs = [
                row["id"]
                for row in connection.execute(
                    "SELECT id FROM jobs WHERE session_id=?", (session_id,)
                )
            ]
            # Files, jobs, results, messages, events and feedback cascade.
            connection.execute("DELETE FROM sessions WHERE id=?", (session_id,))
        return jobs

    def recent_payloads(self, event_type: str, since, limit: int = 5000) -> list[dict]:
        """Server-wide event payloads of one type, for aggregate metrics only."""
        with self._connect() as connection:
            return [
                json.loads(row["payload"])
                for row in connection.execute(
                    "SELECT payload FROM conversation_events WHERE type=? AND created_at>=? "
                    "ORDER BY sequence DESC LIMIT ?",
                    (event_type, since.isoformat(), limit),
                )
            ]

    def inactive_sessions(self, before) -> list[str]:
        """Conversations whose last activity is older than the given time."""
        with self._connect() as connection:
            return [
                row["id"]
                for row in connection.execute(
                    "SELECT id FROM sessions WHERE updated_at<?", (before.isoformat(),)
                )
            ]

    def delete_file(self, file_id: str) -> StoredFile:
        record = self.get_file(file_id)
        with self._lock, self._connect() as connection:
            connection.execute("DELETE FROM files WHERE id=?", (file_id,))
        return record

    def _touch_session(
        self, connection: sqlite3.Connection, session_id: str
    ) -> SessionRecord:
        row = connection.execute(
            "SELECT payload FROM sessions WHERE id=?", (session_id,)
        ).fetchone()
        if row is None:
            raise RecordNotFound(f"unknown session: {session_id}")
        session = SessionRecord.model_validate_json(row["payload"])
        updated = session.model_copy(update={"updated_at": utc_now()})
        connection.execute(
            "UPDATE sessions SET payload=?,updated_at=? WHERE id=?",
            (self._json(updated), updated.updated_at.isoformat(), session_id),
        )
        return updated

    def add_file(self, record: StoredFile) -> StoredFile:
        from .neo4j_records import backend_id
        record.backend_id = record.backend_id or backend_id(record.provenance)
        self.get_session(record.session_id)
        with self._lock, self._connect() as connection:
            connection.execute(
                "INSERT INTO files(id,session_id,role,payload,created_at) VALUES(?,?,?,?,?)",
                (
                    record.id,
                    record.session_id,
                    record.role.value,
                    self._json(record),
                    record.created_at.isoformat(),
                ),
            )
            session = self._touch_session(connection, record.session_id)
        self.history.snapshot(record.session_id, "session.json", session)
        self.history.file(record)
        return record

    def get_file(self, file_id: str) -> StoredFile:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM files WHERE id=?", (file_id,)
            ).fetchone()
        if row is None:
            raise RecordNotFound(f"unknown file: {file_id}")
        record = StoredFile.model_validate_json(row["payload"])
        self.get_session(record.session_id)
        from .neo4j_records import require_visible
        require_visible(record.model_dump(), self.backend_settings)
        from .admin_data import touch
        touch(self, "file", file_id)
        return record

    def list_files(self, session_id: str) -> list[StoredFile]:
        self.get_session(session_id)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload FROM files WHERE session_id=? AND neo4j_visible(payload) ORDER BY created_at",
                (session_id,),
            ).fetchall()
        return [StoredFile.model_validate_json(row["payload"]) for row in rows]

    def save_job(self, job: JobRecord) -> JobRecord:
        now = utc_now().isoformat()
        with self._lock, self._connect() as connection:
            from .neo4j_records import tag_references
            job.backend_id = tag_references(connection, job.model_dump()).get("backend_id")
            connection.execute(
                """
                INSERT INTO jobs(id,session_id,status,payload,created_at,updated_at)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                  status=excluded.status,payload=excluded.payload,updated_at=excluded.updated_at
                """,
                (
                    job.id,
                    job.session_id,
                    job.status.value,
                    self._json(job),
                    job.created_at.isoformat(),
                    now,
                ),
            )
            session = self._touch_session(connection, job.session_id)
        self.history.snapshot(job.session_id, "session.json", session)
        self._record_job(job)
        return job

    def _record_job(self, job: JobRecord) -> None:
        self.history.snapshot(job.session_id, f"jobs/{job.id}/job.json", job)
        self.history.record(job.session_id, "job.state", job)

    def admit_jobs(self, jobs: list[JobRecord], *, max_pending: int) -> list[JobRecord]:
        """Atomically admit an entire analysis against durable pending counts."""
        if (
            not jobs
            or max_pending < 1
            or any(job.status != JobStatus.queued for job in jobs)
        ):
            raise ValueError(
                "Admission requires queued jobs and a positive pending limit"
            )
        with self._lock, self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            from .neo4j_records import tag_references, require_visible
            for job in jobs:
                job.backend_id = tag_references(connection, job.model_dump()).get("backend_id")
                require_visible(job.model_dump(), self.backend_settings)
            pending = connection.execute(
                "SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running','interpreting')"
            ).fetchone()[0]
            if pending + len(jobs) > max_pending:
                raise QueueCapacityError(
                    limit=max_pending, pending=pending, requested=len(jobs)
                )
            now = utc_now().isoformat()
            connection.executemany(
                "INSERT INTO jobs(id,session_id,status,payload,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                [
                    (
                        job.id,
                        job.session_id,
                        job.status.value,
                        self._json(job),
                        job.created_at.isoformat(),
                        now,
                    )
                    for job in jobs
                ],
            )
            sessions = [
                self._touch_session(connection, sid)
                for sid in {job.session_id for job in jobs}
            ]
        for session in sessions:
            self.history.snapshot(session.id, "session.json", session)
        for job in jobs:
            self._record_job(job)
        return jobs

    def pending_job_counts(self) -> dict[str, int]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT status,COUNT(*) AS count FROM jobs WHERE status IN ('queued','running','interpreting') GROUP BY status"
            ).fetchall()
        return {"queued": 0, "running": 0, "interpreting": 0} | {
            row["status"]: row["count"] for row in rows
        }

    def next_queued_job(self) -> JobRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM jobs WHERE status='queued' ORDER BY created_at,rowid LIMIT 1"
            ).fetchone()
        return None if row is None else JobRecord.model_validate_json(row["payload"])

    def get_job(self, job_id: str) -> JobRecord:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM jobs WHERE id=?", (job_id,)
            ).fetchone()
        if row is None:
            raise RecordNotFound(f"unknown job: {job_id}")
        record = JobRecord.model_validate_json(row["payload"])
        self.get_session(record.session_id)
        from .neo4j_records import require_visible
        require_visible(record.model_dump(), self.backend_settings)
        return record

    def list_jobs(
        self, session_id: str | None = None, statuses: set[JobStatus] | None = None, *, limit: int | None = None
    ) -> list[JobRecord]:
        clauses: list[str] = ["neo4j_visible(payload)"]
        arguments: list[Any] = []
        principal = current_principal.get()
        if principal:
            clauses.append("session_id IN (SELECT id FROM sessions WHERE owner_id=?)")
            arguments.append(principal.user_id)
        if session_id:
            clauses.append("session_id=?")
            arguments.append(session_id)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            arguments.extend(item.value for item in statuses)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT payload FROM jobs{where} ORDER BY created_at" + (" DESC,id DESC LIMIT ?" if limit is not None else ""),
                [*arguments, limit] if limit is not None else arguments,
            ).fetchall()
        if limit is not None:
            rows.reverse()
        return [JobRecord.model_validate_json(row["payload"]) for row in rows]

    def save_result(self, result: ResultRecord) -> ResultRecord:
        with self._lock, self._connect() as connection:
            from .neo4j_records import tag_references
            result.backend_id = tag_references(connection, result.model_dump()).get("backend_id")
            connection.execute(
                "INSERT INTO results(id,job_id,session_id,payload,created_at) VALUES(?,?,?,?,?)",
                (
                    result.id,
                    result.job_id,
                    result.session_id,
                    self._json(result),
                    result.created_at.isoformat(),
                ),
            )
        self._record_result(result)
        return result

    def update_result(self, result: ResultRecord) -> ResultRecord:
        with self._lock, self._connect() as connection:
            from .neo4j_records import tag_references
            result.backend_id = tag_references(connection, result.model_dump()).get("backend_id")
            cursor = connection.execute(
                "UPDATE results SET payload=? WHERE id=?",
                (self._json(result), result.id),
            )
        if cursor.rowcount == 0:
            raise RecordNotFound(f"unknown result: {result.id}")
        self._record_result(result)
        return result

    def _record_result(self, result: ResultRecord) -> None:
        relative = f"results/{result.id}"
        self.history.snapshot(result.session_id, f"{relative}/result.json", result)
        self.history.record(result.session_id, "result.saved", result)
        if result.interpretation:
            self.history.snapshot(
                result.session_id,
                f"{relative}/interpretation.json",
                result.interpretation,
            )
            self.history.snapshot(
                result.session_id,
                f"{relative}/visualizations.json",
                result.interpretation.visualizations,
            )

    def get_result(self, result_id: str) -> ResultRecord:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM results WHERE id=?", (result_id,)
            ).fetchone()
        if row is None:
            raise RecordNotFound(f"unknown result: {result_id}")
        record = ResultRecord.model_validate_json(row["payload"])
        self.get_session(record.session_id)
        from .neo4j_records import require_visible
        require_visible(record.model_dump(), self.backend_settings)
        from .admin_data import touch
        touch(self, "result", result_id)
        return record

    def latest_result(
        self, session_id: str, *, graph_id: str | None = None
    ) -> ResultRecord | None:
        self.get_session(session_id)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT results.payload FROM results JOIN jobs ON jobs.id=results.job_id "
                "WHERE results.session_id=? AND neo4j_visible(results.payload) "
                + (
                    "AND json_extract(jobs.payload, '$.plan.graph_id')=? "
                    if graph_id
                    else ""
                )
                + "ORDER BY results.created_at DESC, results.rowid DESC LIMIT 1",
                (session_id, graph_id) if graph_id else (session_id,),
            ).fetchone()
        if row is None:
            return None
        record = ResultRecord.model_validate_json(row["payload"])
        from .admin_data import touch
        touch(self, "result", record.id)
        return record

    def add_message(
        self,
        session_id: str,
        role: str,
        payload: dict[str, Any],
        mode: str | None = None,
    ) -> None:
        self.get_session(session_id)
        with self._lock, self._connect() as connection:
            from .neo4j_records import tag_references
            payload = tag_references(connection, payload)
            connection.execute(
                "INSERT INTO messages(session_id,role,mode,payload,created_at) VALUES(?,?,?,?,?)",
                (session_id, role, mode, self._json(payload), utc_now().isoformat()),
            )
            session = self._touch_session(connection, session_id)
        self.history.snapshot(session_id, "session.json", session)
        self.history.record(
            session_id,
            "conversation.message",
            {
                "role": role,
                "mode": mode,
                "payload": payload,
            },
        )

    def messages(self, session_id: str, limit: int | None = 40) -> list[dict[str, Any]]:
        self.get_session(session_id)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT role,mode,payload,created_at FROM messages
                WHERE session_id=? AND neo4j_visible(payload) ORDER BY id DESC
                """
                + (" LIMIT ?" if limit is not None else ""),
                (session_id, limit) if limit is not None else (session_id,),
            ).fetchall()
        return [
            {
                "role": row["role"],
                "mode": row["mode"],
                "payload": json.loads(row["payload"]),
                "created_at": row["created_at"],
            }
            for row in reversed(rows)
        ]

    def conversation_transcript(self, session_id: str) -> list[dict[str, Any]]:
        """Include chats created before the append-only history feature existed."""
        self.get_session(session_id)
        current = self.history.transcript(session_id)
        from .neo4j_records import tag_references, visible
        with self._connect() as connection:
            current = [row for row in current if visible(tag_references(connection, row), self.backend_settings)]
        boundary = min((row["created_at"] for row in current), default=None)
        legacy = []
        for index, row in enumerate(self.messages(session_id, limit=None)):
            if boundary is not None and row["created_at"] >= boundary:
                continue
            payload = row["payload"]
            message = (
                payload.get("message")
                or payload.get("summary")
                or payload.get("interpretation", {}).get("summary")
            )
            if message:
                legacy.append(
                    {
                        "id": f"legacy_{index}",
                        "kind": "conversation.legacy",
                        "role": row["role"],
                        "created_at": row["created_at"],
                        "message": message,
                        "plan": payload.get("plan"),
                    }
                )
        analytics = [
            {
                **event.payload,
                "id": f"event_{event.sequence}",
                "kind": "workflow.chat",
                "created_at": event.created_at.isoformat(),
            }
            for event in self.events(session_id)
            if event.type == "workflow.chat" and not event.payload.get("evaluation_id")
        ]
        return sorted(legacy + current + analytics, key=lambda row: row["created_at"])

    def last_feedback_turn(self, session_id: str) -> dict[str, Any] | None:
        """Local commands never become the target of the next annotation."""
        self.get_session(session_id)
        previous = self.history.last_chat(session_id)
        latest_reply = None
        for event in self.events(session_id):
            if event.payload.get("evaluation_id"):
                continue
            reply = event.type == "workflow.chat" and event.payload.get("role") == "assistant"
            if reply:
                latest_reply = {"type": event.type, "turn_id": event.payload.get("turn_id"),
                                "timestamp": event.created_at.isoformat(), "data": event.payload}
            answered = event.type == "workflow.answer" and not event.payload.get("pending")
            answered |= reply and event.payload.get("status") in {None, "answered", "ready"}
            if not answered:
                continue
            timestamp = event.created_at.isoformat()
            if previous is None or timestamp >= previous["timestamp"]:
                previous = {
                    "type": event.type,
                    "turn_id": event.payload.get("turn_id"),
                    "timestamp": timestamp,
                    "data": event.payload,
                }
        return previous or latest_reply

    def add_event(self, event: ConversationEvent) -> ConversationEvent:
        with self._lock, self._connect() as connection:
            from .neo4j_records import tag_references
            tagged = tag_references(connection, {**event.payload, **({"job_id": event.job_id} if event.job_id else {})})
            if tagged.get("backend_id"):
                event.payload = {**event.payload, "backend_id": tagged["backend_id"]}
            cursor = connection.execute(
                "INSERT INTO conversation_events(session_id,job_id,type,payload,created_at) VALUES(?,?,?,?,?)",
                (
                    event.session_id,
                    event.job_id,
                    event.type,
                    self._json(event.payload),
                    event.created_at.isoformat(),
                ),
            )
            from .admin_events import conversation_event
            conversation_event(connection, event)
        return event.model_copy(update={"sequence": int(cursor.lastrowid)})

    def close_unanswered_planning(self) -> int:
        """Answer questions whose planning a restart interrupted.

        Called at startup, before any request can be planning.
        """
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT u.session_id,
                       json_extract(u.payload,'$.turn_id') AS turn_id,
                       json_extract(u.payload,'$.evaluation_id') AS evaluation_id
                FROM conversation_events u
                WHERE u.type='workflow.chat'
                  AND json_extract(u.payload,'$.role')='user'
                  AND NOT EXISTS (
                    SELECT 1 FROM conversation_events a
                    WHERE a.session_id=u.session_id AND a.type='workflow.chat'
                      AND json_extract(a.payload,'$.role')='assistant'
                      AND json_extract(a.payload,'$.turn_id')
                        =json_extract(u.payload,'$.turn_id'))
                """
            ).fetchall()
        for row in rows:
            self.add_event(
                ConversationEvent(
                    session_id=row["session_id"],
                    type="workflow.chat",
                    payload={
                        "turn_id": row["turn_id"],
                        "role": "assistant",
                        "status": "failed",
                        "code": "interrupted",
                        "retryable": True,
                        "message": "Planning was interrupted by a server restart. Please try again.",
                        "evaluation_id": row["evaluation_id"],
                    },
                )
            )
        return len(rows)

    def events(
        self, session_id: str, after: int = 0, *, limit: int | None = None,
        types: tuple[str, ...] | None = None,
    ) -> list[ConversationEvent]:
        """Ordered events; ``types`` skips decoding unrelated rows such as reasoning."""
        self.get_session(session_id)
        values: list[Any] = [session_id, after]
        kinds = ""
        if types is not None:
            kinds = f" AND type IN ({','.join('?' for _ in types)})"
            values.extend(types)
        if limit is not None:
            values.append(limit)
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT sequence,session_id,job_id,type,payload,created_at
                FROM conversation_events WHERE session_id=? AND sequence>? AND neo4j_visible(payload)
                """ + kinds + " ORDER BY sequence" + (" LIMIT ?" if limit is not None else ""),
                values,
            ).fetchall()
        return [
            ConversationEvent(
                sequence=row["sequence"],
                session_id=row["session_id"],
                job_id=row["job_id"],
                type=row["type"],
                payload=json.loads(row["payload"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def chat_turn_exists(
        self, session_id: str, turn_id: str, *, role: str | None = None,
        status: str | None = None,
    ) -> bool:
        """Whether a matching chat event exists, without reading the session's log."""
        self.get_session(session_id)
        sql = (
            "SELECT 1 FROM conversation_events WHERE session_id=? AND type='workflow.chat'"
            " AND json_extract(payload,'$.turn_id')=?"
        )
        values = [session_id, turn_id]
        for field, value in (("role", role), ("status", status)):
            if value is not None:
                sql += f" AND json_extract(payload,'$.{field}')=?"
                values.append(value)
        with self._connect() as connection:
            return connection.execute(sql + " LIMIT 1", values).fetchone() is not None

    def mark_interrupted_jobs_failed(self, *, include_queued: bool = False) -> int:
        statuses = {JobStatus.running, JobStatus.interpreting}
        if include_queued:
            statuses.add(JobStatus.queued)
        jobs = self.list_jobs(statuses=statuses)
        for job in jobs:
            failed = job.model_copy(
                update={
                    "status": JobStatus.failed,
                    "finished_at": utc_now(),
                    "error": {
                        "code": "server_restarted",
                        "message": "the agent server restarted while this job was "
                        + ("pending" if job.status == JobStatus.queued else "active"),
                    },
                }
            )
            self.save_job(failed)
        return len(jobs)

    def statistics(self) -> dict[str, Any]:
        """Return bounded problemal counters without exposing stored payloads."""

        tables = (
            "sessions",
            "files",
            "jobs",
            "results",
            "messages",
            "events",
            "feedback",
        )
        with self._connect() as connection:
            counts = {
                table: int(
                    connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                )
                for table in tables
            }
            status_rows = connection.execute(
                "SELECT status,COUNT(*) AS count FROM jobs GROUP BY status"
            ).fetchall()
        counts["jobs_by_status"] = {status.value: 0 for status in JobStatus} | {
            str(row["status"]): int(row["count"]) for row in status_rows
        }
        return counts

    def add_feedback(self, session_id: str, request: FeedbackCreate) -> FeedbackRecord:
        self.get_session(session_id)
        values = request.model_dump()
        if request.result_id:
            result = self.get_result(request.result_id)
            if result.session_id != session_id:
                raise ValueError("feedback result must belong to this session")
            if request.job_id and request.job_id != result.job_id:
                raise ValueError("feedback job and result do not match")
            values["job_id"] = result.job_id
        if values["job_id"]:
            job = self.get_job(values["job_id"])
            if job.session_id != session_id:
                raise ValueError("feedback job must belong to this session")
            if not values["turn_id"]:
                values["turn_id"] = job.turn_id
        if not values["turn_id"]:
            previous = self.last_feedback_turn(session_id)
            values["turn_id"] = previous.get("turn_id") if previous else None
        analysis_events = [
            event
            for event in self.events(session_id)
            if not event.payload.get("evaluation_id")
        ]
        if values["turn_id"]:
            identifier = self.history.identifier(values["turn_id"])
            if not (
                self.history.session_path(session_id) / "turns" / f"{identifier}.json"
            ).is_file() and not any(
                event.type == "workflow.chat"
                and event.payload.get("turn_id") == identifier
                for event in analysis_events
            ):
                raise ValueError("feedback turn must belong to this session")
        context = self.history.feedback_context(session_id, values["turn_id"])
        context["transcript"] = self.conversation_transcript(session_id)
        turn_events = (
            [
                event
                for event in analysis_events
                if event.payload.get("turn_id") == values["turn_id"]
            ]
            if values["turn_id"]
            else []
        )
        if turn_events:
            context["analysis_events"] = [
                event.model_dump(mode="json") for event in turn_events
            ]
            context["deployment"] = next(
                (
                    event.payload["deployment"]
                    for event in turn_events
                    if event.payload.get("deployment")
                ),
                context["deployment"],
            )
        context["session"] = self.get_session(session_id).model_dump(mode="json")
        context["files"] = [
            {
                "id": item.id,
                "original_name": item.original_name,
                "role": item.role.value,
            }
            for item in self.list_files(session_id)
        ]
        record = FeedbackRecord(session_id=session_id, context=context, **values)
        with self._lock, self._connect() as connection:
            connection.execute(
                "INSERT INTO feedback(id,session_id,payload,created_at) VALUES(?,?,?,?)",
                (
                    record.id,
                    session_id,
                    self._json(record),
                    record.created_at.isoformat(),
                ),
            )
            session = self._touch_session(connection, session_id)
        self.history.snapshot(session_id, f"feedback/{record.id}.json", record)
        self.history.record(session_id, "feedback.saved", record)
        from .commands import feedback_summary
        self.history.record(session_id, "feedback.summary", {
            "turn_id": record.turn_id,
            "message": feedback_summary([item for item in self.feedback(session_id) if item.turn_id == record.turn_id]),
        })
        if self.capture:
            self.capture.record(
                session_id, "feedback.saved", record,
                turn_id=record.turn_id, job_id=record.job_id,
            )
        self.history.snapshot(session_id, "session.json", session)
        return record

    def feedback_count(self, session_id: str) -> int:
        self.get_session(session_id)
        with self._connect() as db:
            return db.execute("SELECT count(*) FROM feedback WHERE session_id=?", (session_id,)).fetchone()[0]

    def feedback(self, session_id: str) -> list[FeedbackRecord]:
        return list(self.iter_feedback(session_id))

    def iter_feedback(self, session_id: str) -> Iterator[FeedbackRecord]:
        self.get_session(session_id)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload FROM feedback WHERE session_id=? ORDER BY created_at",
                (session_id,),
            )
            for row in rows:
                yield FeedbackRecord.model_validate_json(row["payload"])
