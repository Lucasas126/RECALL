"""Local SQLite store for observability: run identity, clean-stop records and deployment history.

The caller injects the database path; nothing here knows where RECALL keeps its data. Timestamps are UTC epoch seconds.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
import uuid
from collections.abc import Callable, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Final, Iterator

from src.observability.records import (
    CallFunction, CallOutcome, ContentEncoding, HttpMeasurement, HttpMethod, ModelCallRecord, ModelProvider,
    ProcessSample, ReplyRecord, RouteGroup, SessionHourRecord, StepKind, StepOutcome, StepRecord, TrafficKind,
    TurnChannel, TurnOutcome, TurnRecord,
)
from src.utils.version import UNKNOWN, version_info

APPLICATION_ID: Final = 0x52434F42  # "RCOB": refuses to adopt a foreign SQLite file
DEFAULT_BUSY_TIMEOUT_MS: Final = 2000
MAX_BUSY_TIMEOUT_MS: Final = 30000
_ROLE_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

# Run kinds, decided when the run starts by comparing it with earlier runs of the same role.
KIND_FIRST: Final = "first"          # no earlier run of this role
KIND_RESTART: Final = "restart"      # same proven deployment as the previous run
KIND_DEPLOY: Final = "deploy"        # a proven deployment never seen before, or after another one
KIND_ROLLBACK: Final = "rollback"    # a proven deployment seen earlier, not the previous run's
KIND_UNPROVEN: Final = "unproven"    # unknown build or version: no deployment claim is made

MIGRATIONS: Final[tuple[tuple[str, ...], ...]] = (
    (
        """CREATE TABLE deployments (
            id INTEGER PRIMARY KEY,
            version TEXT NOT NULL,
            build TEXT NOT NULL,
            first_seen_at REAL NOT NULL,
            last_seen_at REAL NOT NULL,
            UNIQUE (version, build)
        )""",
        """CREATE TABLE runs (
            run_id TEXT PRIMARY KEY,
            role TEXT NOT NULL,
            version TEXT NOT NULL,
            build TEXT,
            deployment_id INTEGER REFERENCES deployments(id),
            kind TEXT NOT NULL,
            started_at REAL NOT NULL,
            ended_at REAL,
            duration_s REAL,
            stop_reason TEXT
        )""",
        "CREATE INDEX runs_role_started ON runs (role, started_at)",
        "CREATE INDEX runs_deployment ON runs (deployment_id)",
    ),
    (
        # NULL byte counts and status mean unknown or not sent, never zero.
        """CREATE TABLE http_samples (
            id INTEGER PRIMARY KEY,
            run_id TEXT NOT NULL,
            at REAL NOT NULL,
            route TEXT NOT NULL,
            method TEXT NOT NULL,
            status INTEGER,
            request_bytes INTEGER,
            response_bytes INTEGER,
            duration_s REAL NOT NULL,
            incomplete INTEGER NOT NULL,
            stream INTEGER NOT NULL
        )""",
        "CREATE INDEX http_samples_at ON http_samples (at)",
        "CREATE INDEX http_samples_run_at ON http_samples (run_id, at)",
    ),
    (
        # NULL token counts, cost, ttft and error_type mean unknown or not applicable, never zero.
        """CREATE TABLE model_calls (
            id INTEGER PRIMARY KEY,
            run_id TEXT NOT NULL,
            at REAL NOT NULL,
            user_id TEXT NOT NULL,
            function TEXT NOT NULL,
            provider TEXT NOT NULL,
            model TEXT,
            outcome TEXT NOT NULL,
            duration_ms INTEGER NOT NULL,
            input_tokens INTEGER,
            output_tokens INTEGER,
            cached_tokens INTEGER,
            reasoning_tokens INTEGER,
            cost_usd REAL,
            ttft_ms INTEGER,
            error_type TEXT
        )""",
        "CREATE INDEX model_calls_at ON model_calls (at)",
        "CREATE INDEX model_calls_user_at ON model_calls (user_id, at)",
        "CREATE INDEX model_calls_run_at ON model_calls (run_id, at)",
    ),
    (
        # NULL means the platform did not give the value (or no previous sample for cpu_percent), never zero.
        """CREATE TABLE process_samples (
            id INTEGER PRIMARY KEY,
            run_id TEXT NOT NULL,
            at REAL NOT NULL,
            rss_bytes INTEGER,
            cpu_percent REAL,
            threads INTEGER,
            open_files INTEGER
        )""",
        "CREATE INDEX process_samples_at ON process_samples (at)",
        "CREATE INDEX process_samples_run_at ON process_samples (run_id, at)",
    ),
    (
        # NULL count and error_type mean not applicable, never zero. Closed vocabularies only, no content.
        """CREATE TABLE agent_steps (
            id INTEGER PRIMARY KEY,
            run_id TEXT NOT NULL,
            at REAL NOT NULL,
            user_id TEXT NOT NULL,
            step TEXT NOT NULL,
            kind TEXT NOT NULL,
            outcome TEXT NOT NULL,
            duration_ms INTEGER NOT NULL,
            count INTEGER,
            error_type TEXT
        )""",
        "CREATE INDEX agent_steps_at ON agent_steps (at)",
        "CREATE INDEX agent_steps_user_at ON agent_steps (user_id, at)",
        "CREATE INDEX agent_steps_run_at ON agent_steps (run_id, at)",
    ),
    (
        # Route detail (v6). NULL means unknown or not applicable (unmatched route, no response), never zero.
        "ALTER TABLE http_samples ADD COLUMN template TEXT",
        "ALTER TABLE http_samples ADD COLUMN encoding TEXT",
        "ALTER TABLE http_samples ADD COLUMN body_bytes_pre INTEGER",
        "ALTER TABLE http_samples ADD COLUMN kind TEXT",
    ),
    (
        # Turns, reads after web replies and per-hour session aggregates. No text, no session or chat identity.
        """CREATE TABLE turns (
            id INTEGER PRIMARY KEY,
            run_id TEXT NOT NULL,
            at REAL NOT NULL,
            user_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            outcome TEXT NOT NULL,
            duration_ms INTEGER NOT NULL
        )""",
        "CREATE INDEX turns_at ON turns (at)",
        "CREATE INDEX turns_user_at ON turns (user_id, at)",
        "CREATE INDEX turns_run_at ON turns (run_id, at)",
        """CREATE TABLE replies (
            id INTEGER PRIMARY KEY,
            run_id TEXT NOT NULL,
            at REAL NOT NULL,
            reads_after INTEGER NOT NULL,
            window_s INTEGER NOT NULL
        )""",
        "CREATE INDEX replies_at ON replies (at)",
        "CREATE INDEX replies_run_at ON replies (run_id, at)",
        """CREATE TABLE session_hours (
            id INTEGER PRIMARY KEY,
            run_id TEXT NOT NULL,
            hour_start INTEGER NOT NULL,
            sessions_active INTEGER NOT NULL,
            sessions_idle INTEGER NOT NULL,
            requests_active INTEGER NOT NULL,
            requests_idle INTEGER NOT NULL,
            bytes_active INTEGER NOT NULL,
            bytes_idle INTEGER NOT NULL,
            anonymous_requests INTEGER NOT NULL,
            anonymous_bytes INTEGER NOT NULL,
            overflow_requests INTEGER NOT NULL,
            overflow_bytes INTEGER NOT NULL,
            partial INTEGER NOT NULL
        )""",
        "CREATE INDEX session_hours_hour ON session_hours (hour_start)",
        "CREATE INDEX session_hours_run_hour ON session_hours (run_id, hour_start)",
    ),
)
SCHEMA_VERSION: Final = len(MIGRATIONS)


class StoreError(RuntimeError):
    """The observability store cannot be used."""


class StoreBusyError(StoreError):
    """Another connection held the write lock longer than the bounded wait."""


class StoreSchemaError(StoreError):
    """The file is not an observability database this code understands (foreign file or newer schema)."""


@dataclass(frozen=True)
class RunIdentity:
    """Who a process is: a unique run id plus role, running version and build (None when unavailable)."""

    run_id: str
    role: str
    version: str
    build: str | None

    @classmethod
    def current(cls, role: str) -> "RunIdentity":
        """A fresh identity for this process, with version and build as `/api/version` reports them."""
        info = version_info()
        return cls.create(role, str(info["version"]), info["build"])

    @classmethod
    def create(cls, role: str, version: str, build: str | None) -> "RunIdentity":
        if not _ROLE_RE.fullmatch(role):
            raise ValueError("role must be lowercase letters, digits or underscore, starting with a letter (max 32)")
        if not version:
            raise ValueError("version must not be empty")
        return cls(uuid.uuid4().hex, role, version, build or None)

    @property
    def proven(self) -> bool:
        """True only when both version and build are known: the only case that identifies a deployment."""
        return self.build is not None and self.version != UNKNOWN


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    role: str
    version: str
    build: str | None
    deployment_id: int | None
    kind: str
    started_at: float
    ended_at: float | None
    duration_s: float | None
    stop_reason: str | None

    @property
    def state(self) -> str:
        """"open" until a stop is recorded: open means unconfirmed (still running, crashed or killed), not alive."""
        return "open" if self.ended_at is None else "ended"


@dataclass(frozen=True)
class DeploymentRecord:
    id: int
    version: str
    build: str
    first_seen_at: float
    last_seen_at: float


def utc_iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat(timespec="seconds")


class ObservabilityStore:
    """SQLite file with WAL. Every operation opens a short connection, so threads and processes can share the file."""

    def __init__(
        self, path: Path, *, clock: Callable[[], float] = time.time, monotonic: Callable[[], float] = time.monotonic,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS, migrations: Sequence[Sequence[str]] = MIGRATIONS,
    ) -> None:
        if not isinstance(path, Path) or str(path) in ("", ".") or str(path) == ":memory:":
            raise ValueError("path must be an explicit file Path")
        if not 0 < busy_timeout_ms <= MAX_BUSY_TIMEOUT_MS:
            raise ValueError(f"busy_timeout_ms must be between 1 and {MAX_BUSY_TIMEOUT_MS}")
        self.path = path
        self._clock = clock
        self._monotonic = monotonic
        self._busy_ms = busy_timeout_ms
        self._migrations = tuple(tuple(step) for step in migrations)
        self._started_mono: dict[str, float] = {}
        self._prepare_file()
        self._setup()

    # -------------------------------------------------------------- setup
    def _prepare_file(self) -> None:
        """Create the private folder and file; a symlink as the folder or the file is refused."""
        parent = self.path.parent
        if parent.is_symlink():
            raise StoreError("the observability folder must not be a symlink")
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if parent.is_symlink() or not parent.is_dir():
            raise StoreError("the observability folder must be a real directory")
        try:
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        except OSError as exc:
            raise StoreError(f"cannot open the observability database file safely: {exc.strerror}") from exc
        os.close(fd)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=self._busy_ms / 1000, isolation_level=None)
        conn.execute(f"PRAGMA busy_timeout = {int(self._busy_ms)}")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    def _check_file(self, conn: sqlite3.Connection) -> int:
        """The schema version of an empty or observability database; anything else raises. Reads only.

        The three reads need one snapshot: apart, another process could commit its first migration between them and
        the file would look like tables without our application id."""
        if getattr(conn, "in_transaction", False):  # the write lock already gives one snapshot
            version, app_id, tables = self._read_identity(conn)
        else:
            conn.execute("BEGIN")
            try:
                version, app_id, tables = self._read_identity(conn)
            finally:
                conn.execute("ROLLBACK")
        if app_id != APPLICATION_ID and (version != 0 or tables != 0 or app_id != 0):
            raise StoreSchemaError("the file is not an observability database")
        if version > len(self._migrations):
            raise StoreSchemaError(
                f"database schema version {version} is newer than this code supports ({len(self._migrations)})"
            )
        return version

    @staticmethod
    def _read_identity(conn: sqlite3.Connection) -> tuple[int, int, int]:
        return (
            conn.execute("PRAGMA user_version").fetchone()[0],
            conn.execute("PRAGMA application_id").fetchone()[0],
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0],
        )

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """One immediate transaction: committed on success, rolled back on any error."""
        with closing(self._connect()) as conn:
            try:
                conn.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                raise self._translate(exc) from exc
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            try:
                conn.execute("COMMIT")
            except sqlite3.OperationalError as exc:
                conn.execute("ROLLBACK")
                raise self._translate(exc) from exc

    @staticmethod
    def _translate(exc: sqlite3.OperationalError) -> StoreError:
        text = str(exc).lower()
        if "locked" in text or "busy" in text:
            return StoreBusyError("the observability database stayed locked past the bounded wait")
        return StoreError(f"observability database error: {exc}")

    def _setup(self) -> None:
        # Validate first: a refused file must keep its journal mode and contents. Rechecked under the lock below.
        deadline = time.monotonic() + self._busy_ms / 1000
        while True:
            try:
                with closing(self._connect()) as conn:
                    self._check_file(conn)
                    mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
                break
            except sqlite3.OperationalError as exc:
                # the journal mode switch can fail at once with "locked" without waiting: retry within the same bound
                if self._translate(exc).__class__ is not StoreBusyError or time.monotonic() >= deadline:
                    raise self._translate(exc) from exc
                time.sleep(0.01)
        if str(mode).lower() != "wal":
            raise StoreError(f"the observability database needs WAL but the filesystem gave journal mode {mode!r}")
        with self._write() as conn:
            version = self._check_file(conn)
            for number in range(version, len(self._migrations)):
                for statement in self._migrations[number]:
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {number + 1}")
            conn.execute(f"PRAGMA application_id = {APPLICATION_ID}")

    @contextmanager
    def reader(self) -> Iterator[sqlite3.Connection]:
        """A read-only connection for aggregate queries: it cannot write, whatever SQL it is given."""
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=self._busy_ms / 1000, isolation_level=None)) as conn:
            conn.execute(f"PRAGMA busy_timeout = {int(self._busy_ms)}")
            conn.execute("PRAGMA query_only = ON")
            yield conn

    @property
    def schema_version(self) -> int:
        with closing(self._connect()) as conn:
            return conn.execute("PRAGMA user_version").fetchone()[0]

    # -------------------------------------------------------------- http samples
    def insert_http_samples(self, samples: Sequence[HttpMeasurement]) -> int:
        """Insert a batch in one transaction (all or nothing) and return its size."""
        rows = [
            (
                m.run_id, float(m.at), m.route.value, m.method.value, m.status, m.request_bytes, m.response_bytes,
                float(m.duration_s), int(m.incomplete), int(m.stream),
                m.template, None if m.encoding is None else m.encoding.value, m.body_bytes_pre,
                None if m.kind is None else m.kind.value,
            )
            for m in samples
        ]
        if not rows:
            return 0
        with self._write() as conn:
            conn.executemany(
                "INSERT INTO http_samples (run_id, at, route, method, status, request_bytes, response_bytes,"
                " duration_s, incomplete, stream, template, encoding, body_bytes_pre, kind)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    def delete_http_samples_before(self, cutoff: float, limit: int) -> int:
        """Delete at most `limit` samples older than `cutoff` (oldest first) in one short transaction; runs are kept."""
        if limit < 1:
            raise ValueError("limit must be at least 1")
        with self._write() as conn:
            return conn.execute(
                "DELETE FROM http_samples WHERE id IN (SELECT id FROM http_samples WHERE at < ? ORDER BY at, id LIMIT ?)",
                (float(cutoff), int(limit)),
            ).rowcount

    def delete_model_calls_before(self, cutoff: float, limit: int) -> int:
        """Delete at most `limit` model call records older than `cutoff` (oldest first) in one short transaction."""
        if limit < 1:
            raise ValueError("limit must be at least 1")
        with self._write() as conn:
            return conn.execute(
                "DELETE FROM model_calls WHERE id IN (SELECT id FROM model_calls WHERE at < ? ORDER BY at, id LIMIT ?)",
                (float(cutoff), int(limit)),
            ).rowcount

    def delete_agent_steps_before(self, cutoff: float, limit: int) -> int:
        """Delete at most `limit` agent steps older than `cutoff` (oldest first) in one short transaction."""
        if limit < 1:
            raise ValueError("limit must be at least 1")
        with self._write() as conn:
            return conn.execute(
                "DELETE FROM agent_steps WHERE id IN (SELECT id FROM agent_steps WHERE at < ? ORDER BY at, id LIMIT ?)",
                (float(cutoff), int(limit)),
            ).rowcount

    def delete_process_samples_before(self, cutoff: float, limit: int) -> int:
        """Delete at most `limit` process samples older than `cutoff` (oldest first) in one short transaction."""
        if limit < 1:
            raise ValueError("limit must be at least 1")
        with self._write() as conn:
            return conn.execute(
                "DELETE FROM process_samples WHERE id IN"
                " (SELECT id FROM process_samples WHERE at < ? ORDER BY at, id LIMIT ?)",
                (float(cutoff), int(limit)),
            ).rowcount

    def count_http_samples(self, run_id: str | None = None) -> int:
        query, args = "SELECT count(*) FROM http_samples", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            return conn.execute(query, args).fetchone()[0]

    def list_http_samples(self, run_id: str | None = None) -> list[HttpMeasurement]:
        """Stored samples in insertion order (for checks and later readers; no unbounded use in request paths)."""
        query, args = "SELECT run_id, at, route, method, status, request_bytes, response_bytes, duration_s," \
            " incomplete, stream, template, encoding, body_bytes_pre, kind FROM http_samples", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            rows = conn.execute(query + " ORDER BY id", args).fetchall()
        return [
            HttpMeasurement(r[0], r[1], RouteGroup(r[2]), HttpMethod(r[3]), r[4], r[5], r[6], r[7], bool(r[8]), bool(r[9]),
                r[10], None if r[11] is None else ContentEncoding(r[11]), r[12],
                None if r[13] is None else TrafficKind(r[13]))
            for r in rows
        ]

    # -------------------------------------------------------------- model calls
    _CALL_COLUMNS = (
        "run_id, at, user_id, function, provider, model, outcome, duration_ms, input_tokens, output_tokens,"
        " cached_tokens, reasoning_tokens, cost_usd, ttft_ms, error_type"
    )

    def insert_model_calls(self, calls: Sequence[ModelCallRecord]) -> int:
        """Insert a batch in one transaction (all or nothing) and return its size."""
        rows = [
            (
                c.run_id, float(c.at), c.user_id, c.function.value, c.provider.value, c.model, c.outcome.value,
                c.duration_ms, c.input_tokens, c.output_tokens, c.cached_tokens, c.reasoning_tokens,
                None if c.cost_usd is None else float(c.cost_usd), c.ttft_ms, c.error_type,
            )
            for c in calls
        ]
        if not rows:
            return 0
        with self._write() as conn:
            conn.executemany(
                f"INSERT INTO model_calls ({self._CALL_COLUMNS}) VALUES ({', '.join('?' * 15)})", rows
            )
        return len(rows)

    def count_model_calls(self, run_id: str | None = None) -> int:
        query, args = "SELECT count(*) FROM model_calls", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            return conn.execute(query, args).fetchone()[0]

    def list_model_calls(self, run_id: str | None = None) -> list[ModelCallRecord]:
        """Stored records in insertion order (for checks and later readers; no unbounded use in request paths)."""
        query, args = f"SELECT {self._CALL_COLUMNS} FROM model_calls", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            rows = conn.execute(query + " ORDER BY id", args).fetchall()
        return [
            ModelCallRecord(
                r[0], r[1], r[2], CallFunction(r[3]), ModelProvider(r[4]), r[5], CallOutcome(r[6]), *r[7:]
            )
            for r in rows
        ]

    # -------------------------------------------------------------- process samples
    _PROCESS_COLUMNS = "run_id, at, rss_bytes, cpu_percent, threads, open_files"

    def insert_process_samples(self, samples: Sequence[ProcessSample]) -> int:
        """Insert a batch in one transaction (all or nothing) and return its size."""
        rows = [
            (
                p.run_id, float(p.at), p.rss_bytes, None if p.cpu_percent is None else float(p.cpu_percent),
                p.threads, p.open_files,
            )
            for p in samples
        ]
        if not rows:
            return 0
        with self._write() as conn:
            conn.executemany(
                f"INSERT INTO process_samples ({self._PROCESS_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?)", rows
            )
        return len(rows)

    def count_process_samples(self, run_id: str | None = None) -> int:
        query, args = "SELECT count(*) FROM process_samples", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            return conn.execute(query, args).fetchone()[0]

    def list_process_samples(self, run_id: str | None = None) -> list[ProcessSample]:
        """Stored samples in insertion order (for checks and later readers; no unbounded use in request paths)."""
        query, args = f"SELECT {self._PROCESS_COLUMNS} FROM process_samples", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            rows = conn.execute(query + " ORDER BY id", args).fetchall()
        return [ProcessSample(*row) for row in rows]

    # -------------------------------------------------------------- agent steps
    _STEP_COLUMNS = "run_id, at, user_id, step, kind, outcome, duration_ms, count, error_type"

    def insert_agent_steps(self, steps: Sequence[StepRecord]) -> int:
        """Insert a batch in one transaction (all or nothing) and return its size."""
        rows = [
            (s.run_id, float(s.at), s.user_id, s.step.value, s.kind, s.outcome.value, s.duration_ms, s.count, s.error_type)
            for s in steps
        ]
        if not rows:
            return 0
        with self._write() as conn:
            conn.executemany(f"INSERT INTO agent_steps ({self._STEP_COLUMNS}) VALUES ({', '.join('?' * 9)})", rows)
        return len(rows)

    def count_agent_steps(self, run_id: str | None = None) -> int:
        query, args = "SELECT count(*) FROM agent_steps", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            return conn.execute(query, args).fetchone()[0]

    def list_agent_steps(self, run_id: str | None = None) -> list[StepRecord]:
        """Stored steps in insertion order (for checks and later readers; no unbounded use in request paths)."""
        query, args = f"SELECT {self._STEP_COLUMNS} FROM agent_steps", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            rows = conn.execute(query + " ORDER BY id", args).fetchall()
        return [StepRecord(r[0], r[1], r[2], StepKind(r[3]), r[4], StepOutcome(r[5]), *r[6:]) for r in rows]

    def insert_turns(self, turns: Sequence[TurnRecord]) -> int:
        """Insert a batch in one transaction (all or nothing) and return its size."""
        rows = [(t.run_id, float(t.at), t.user_id, t.channel.value, t.outcome.value, t.duration_ms) for t in turns]
        if not rows:
            return 0
        with self._write() as conn:
            conn.executemany("INSERT INTO turns (run_id, at, user_id, channel, outcome, duration_ms) VALUES (?,?,?,?,?,?)", rows)
        return len(rows)

    def list_turns(self, run_id: str | None = None) -> list[TurnRecord]:
        query, args = "SELECT run_id, at, user_id, channel, outcome, duration_ms FROM turns", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            rows = conn.execute(query + " ORDER BY id", args).fetchall()
        return [TurnRecord(r[0], r[1], r[2], TurnChannel(r[3]), TurnOutcome(r[4]), r[5]) for r in rows]

    def insert_replies(self, replies: Sequence[ReplyRecord]) -> int:
        rows = [(r.run_id, float(r.at), r.reads_after, r.window_s) for r in replies]
        if not rows:
            return 0
        with self._write() as conn:
            conn.executemany("INSERT INTO replies (run_id, at, reads_after, window_s) VALUES (?,?,?,?)", rows)
        return len(rows)

    def list_replies(self, run_id: str | None = None) -> list[ReplyRecord]:
        query, args = "SELECT run_id, at, reads_after, window_s FROM replies", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            return [ReplyRecord(*r) for r in conn.execute(query + " ORDER BY id", args).fetchall()]

    _SESSION_HOUR_COLUMNS = (
        "run_id, hour_start, sessions_active, sessions_idle, requests_active, requests_idle, bytes_active, bytes_idle,"
        " anonymous_requests, anonymous_bytes, overflow_requests, overflow_bytes, partial"
    )

    def insert_session_hours(self, hours: Sequence[SessionHourRecord]) -> int:
        rows = [
            (h.run_id, h.hour_start, h.sessions_active, h.sessions_idle, h.requests_active, h.requests_idle,
             h.bytes_active, h.bytes_idle, h.anonymous_requests, h.anonymous_bytes, h.overflow_requests,
             h.overflow_bytes, int(h.partial))
            for h in hours
        ]
        if not rows:
            return 0
        with self._write() as conn:
            conn.executemany(
                f"INSERT INTO session_hours ({self._SESSION_HOUR_COLUMNS}) VALUES ({', '.join('?' * 13)})", rows,
            )
        return len(rows)

    def list_session_hours(self, run_id: str | None = None) -> list[SessionHourRecord]:
        query, args = f"SELECT {self._SESSION_HOUR_COLUMNS} FROM session_hours", ()
        if run_id is not None:
            query, args = query + " WHERE run_id = ?", (run_id,)
        with closing(self._connect()) as conn:
            rows = conn.execute(query + " ORDER BY id", args).fetchall()
        return [SessionHourRecord(*r[:12], bool(r[12])) for r in rows]

    def _delete_before(self, table: str, column: str, cutoff: float, limit: int) -> int:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        with self._write() as conn:
            return conn.execute(
                f"DELETE FROM {table} WHERE id IN (SELECT id FROM {table} WHERE {column} < ? ORDER BY {column}, id LIMIT ?)",
                (float(cutoff), int(limit)),
            ).rowcount

    def delete_turns_before(self, cutoff: float, limit: int) -> int:
        """Delete at most `limit` turns older than `cutoff` (oldest first) in one short transaction."""
        return self._delete_before("turns", "at", cutoff, limit)

    def delete_replies_before(self, cutoff: float, limit: int) -> int:
        return self._delete_before("replies", "at", cutoff, limit)

    def delete_session_hours_before(self, cutoff: float, limit: int) -> int:
        return self._delete_before("session_hours", "hour_start", cutoff, limit)

    # -------------------------------------------------------------- runs
    def start_run(self, identity: RunIdentity) -> RunRecord:
        """Record a process start. Earlier runs, including still-running ones of another build, are kept."""
        now = self._clock()
        try:
            with self._write() as conn:
                deployment_id = self._touch_deployment(conn, identity, now) if identity.proven else None
                kind = self._classify(conn, identity, deployment_id)
                conn.execute(
                    "INSERT INTO runs (run_id, role, version, build, deployment_id, kind, started_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (identity.run_id, identity.role, identity.version, identity.build, deployment_id, kind, now),
                )
        except sqlite3.IntegrityError as exc:
            raise StoreError(f"run {identity.run_id} is already recorded") from exc
        self._started_mono[identity.run_id] = self._monotonic()
        return self.get_run(identity.run_id)

    @staticmethod
    def _touch_deployment(conn: sqlite3.Connection, identity: RunIdentity, now: float) -> int:
        conn.execute(
            "INSERT INTO deployments (version, build, first_seen_at, last_seen_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (version, build) DO UPDATE SET last_seen_at = max(last_seen_at, excluded.last_seen_at)",
            (identity.version, identity.build, now, now),
        )
        return conn.execute(
            "SELECT id FROM deployments WHERE version = ? AND build = ?", (identity.version, identity.build)
        ).fetchone()[0]

    @staticmethod
    def _classify(conn: sqlite3.Connection, identity: RunIdentity, deployment_id: int | None) -> str:
        previous = conn.execute(
            "SELECT deployment_id FROM runs WHERE role = ? ORDER BY started_at DESC, rowid DESC LIMIT 1",
            (identity.role,),
        ).fetchone()
        if deployment_id is None:
            return KIND_UNPROVEN
        if previous is None:
            return KIND_FIRST
        if previous[0] == deployment_id:
            return KIND_RESTART
        seen = conn.execute(
            "SELECT 1 FROM runs WHERE role = ? AND deployment_id = ? LIMIT 1", (identity.role, deployment_id)
        ).fetchone()
        return KIND_ROLLBACK if seen else KIND_DEPLOY

    def end_run(self, run_id: str, reason: str = "clean") -> RunRecord:
        """Record a stop. Only this call writes a stop; a run without one stays open (unconfirmed)."""
        if not reason or len(reason) > 32 or not _ROLE_RE.fullmatch(reason):
            raise ValueError("reason must be a short lowercase token such as 'clean'")
        now = self._clock()
        started_mono = self._started_mono.pop(run_id, None)
        duration = None if started_mono is None else max(0.0, self._monotonic() - started_mono)
        with self._write() as conn:
            row = conn.execute("SELECT ended_at FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is None:
                raise StoreError(f"unknown run {run_id}")
            if row[0] is not None:
                raise StoreError(f"run {run_id} already ended")
            conn.execute(
                "UPDATE runs SET ended_at = ?, duration_s = ?, stop_reason = ? WHERE run_id = ?",
                (now, duration, reason, run_id),
            )
        return self.get_run(run_id)

    _RUN_COLUMNS = "run_id, role, version, build, deployment_id, kind, started_at, ended_at, duration_s, stop_reason"

    def get_run(self, run_id: str) -> RunRecord:
        with closing(self._connect()) as conn:
            row = conn.execute(f"SELECT {self._RUN_COLUMNS} FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise StoreError(f"unknown run {run_id}")
        return RunRecord(*row)

    def list_runs(self, role: str | None = None) -> list[RunRecord]:
        """Every run, oldest first, with their original kind."""
        query, args = f"SELECT {self._RUN_COLUMNS} FROM runs", ()
        if role is not None:
            query, args = query + " WHERE role = ?", (role,)
        with closing(self._connect()) as conn:
            rows = conn.execute(query + " ORDER BY started_at, rowid", args).fetchall()
        return [RunRecord(*row) for row in rows]

    def open_runs(self) -> list[RunRecord]:
        """Runs with no stop record. Not proof they are alive; nothing closes them automatically, overlap included."""
        return [run for run in self.list_runs() if run.ended_at is None]

    def deployments(self) -> list[DeploymentRecord]:
        """Proven deployments (known version and build), first seen first. Unproven runs never appear."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, version, build, first_seen_at, last_seen_at FROM deployments ORDER BY first_seen_at, id"
            ).fetchall()
        return [DeploymentRecord(*row) for row in rows]
