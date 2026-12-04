import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from pathlib import Path
from typing import Any

from .config import DATABASE_PATH, DATABASE_URL, ROOT


MIGRATIONS_DIR = ROOT / "migrations"


class PostgresConnection:
    """Small adapter for the shared SQL used by SQLite and PostgreSQL."""

    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type:
                self.connection.rollback()
            else:
                self.connection.commit()
        finally:
            self.connection.close()

    def execute(self, query: str, params: tuple = ()):
        ignore_duplicates = bool(re.match(r"\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", query, re.I))
        if ignore_duplicates:
            query = re.sub(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", "INSERT INTO ", query, count=1, flags=re.I)
            query = query.strip().rstrip(";") + " ON CONFLICT DO NOTHING"
        return self.connection.execute(query.replace("?", "%s"), params)

    def executescript(self, script: str):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)


def connect():
    if DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row

        return PostgresConnection(
            psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=10)
        )
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init_db() -> None:
    """Apply ordered, versioned SQL migrations once, safely across API replicas."""
    migration_files = sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))
    if not migration_files:
        raise RuntimeError(f"No database migrations found in {MIGRATIONS_DIR}")

    with connect() as db:
        if DATABASE_URL:
            # Prevent two API replicas from applying the same migration concurrently.
            db.execute("SELECT pg_advisory_xact_lock(824391027)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
        """)
        applied = {row["version"] for row in db.execute(
            "SELECT version FROM schema_migrations"
        ).fetchall()}

        for migration in migration_files:
            version = int(migration.name.split("_", 1)[0])
            if version in applied:
                continue
            for statement in migration.read_text(encoding="utf-8").split(";"):
                if statement.strip():
                    db.execute(statement)
            db.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (version, migration.name, datetime.now(timezone.utc).isoformat()),
            )


def iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def insert_event(event: dict[str, Any]) -> bool:
    with connect() as db:
        cur = db.execute("""INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (event["id"], iso(datetime.fromisoformat(event["timestamp"])), event["service"],
             event.get("environment", "demo"), event.get("kind", "log"), event.get("severity", "info"),
             event.get("message", ""), event.get("trace_id"), json.dumps(event.get("attributes", {}))))
        return cur.rowcount > 0


def insert_deployment(deploy: dict[str, Any]) -> bool:
    with connect() as db:
        cur = db.execute("INSERT OR IGNORE INTO deployments VALUES (?, ?, ?, ?, ?, ?)",
            (deploy["id"], iso(datetime.fromisoformat(deploy["timestamp"])), deploy["service"],
             deploy["version"], deploy["summary"], deploy.get("environment", "demo")))
        return cur.rowcount > 0




def _event_params(event: dict[str, Any]) -> tuple:
    return (
        event["id"], iso(datetime.fromisoformat(event["timestamp"])), event["service"],
        event.get("environment", "demo"), event.get("kind", "log"), event.get("severity", "info"),
        event.get("message", ""), event.get("trace_id"), json.dumps(event.get("attributes", {})),
    )


def _deployment_params(deploy: dict[str, Any]) -> tuple:
    return (
        deploy["id"], iso(datetime.fromisoformat(deploy["timestamp"])), deploy["service"],
        deploy["version"], deploy["summary"], deploy.get("environment", "demo"),
    )


def _insert_job(db, job_type: str, payload: dict[str, Any], dedupe_key: str | None = None) -> str:
    now = iso(datetime.now(timezone.utc))
    for _ in range(3):
        job_id = str(uuid4())
        cur = db.execute(
            """INSERT INTO analysis_jobs
               (id, job_type, dedupe_key, payload, status, attempts, max_attempts,
                rerun_requested, available_at, locked_until, last_error, created_at, updated_at)
               VALUES (?, ?, ?, ?, 'queued', 0, 5, FALSE, ?, NULL, NULL, ?, ?)
               ON CONFLICT DO NOTHING""",
            (job_id, job_type, dedupe_key, json.dumps(payload), now, now, now),
        )
        if cur.rowcount == 1:
            return job_id
        if not dedupe_key:
            return job_id

        existing = db.execute(
            "SELECT id FROM analysis_jobs WHERE dedupe_key=? AND status IN ('queued','retry','processing')",
            (dedupe_key,),
        ).fetchone()
        if not existing:
            continue
        cur = db.execute(
            """UPDATE analysis_jobs
               SET rerun_requested=CASE WHEN status='processing' THEN TRUE ELSE rerun_requested END,
                   updated_at=?
               WHERE id=? AND status IN ('queued','retry','processing')""",
            (now, existing["id"]),
        )
        if cur.rowcount == 1:
            return existing["id"]
    raise RuntimeError("Could not enqueue analysis job after concurrent queue updates")

def insert_events_and_enqueue(events: list[dict[str, Any]]) -> tuple[int, str | None]:
    """Persist an event batch and its analysis signal in one transaction."""
    with connect() as db:
        inserted = 0
        for event in events:
            cur = db.execute(
                "INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                _event_params(event),
            )
            inserted += int(cur.rowcount > 0)
        job_id = _insert_job(db, "analyze_ingestion", {}, "telemetry-analysis") if inserted else None
        return inserted, job_id


def insert_deployment_and_enqueue(deploy: dict[str, Any]) -> tuple[bool, str | None]:
    """Persist a deployment and its analysis signal in one transaction."""
    with connect() as db:
        cur = db.execute(
            "INSERT OR IGNORE INTO deployments VALUES (?, ?, ?, ?, ?, ?)",
            _deployment_params(deploy),
        )
        inserted = cur.rowcount > 0
        job_id = _insert_job(db, "analyze_ingestion", {}, "telemetry-analysis") if inserted else None
        return inserted, job_id


def record_scenario(deploy: dict[str, Any], events: list[dict[str, Any]]) -> tuple[int, bool, str | None]:
    """Atomically store the seeded demo data and queue its analysis."""
    with connect() as db:
        deploy_cur = db.execute(
            "INSERT OR IGNORE INTO deployments VALUES (?, ?, ?, ?, ?, ?)",
            _deployment_params(deploy),
        )
        inserted = 0
        for event in events:
            cur = db.execute(
                "INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                _event_params(event),
            )
            inserted += int(cur.rowcount > 0)
        job_id = _insert_job(db, "analyze_ingestion", {}, "telemetry-analysis") if inserted else None
        return inserted, deploy_cur.rowcount > 0, job_id


def enqueue_job(job_type: str, payload: dict[str, Any]) -> str:
    with connect() as db:
        return _insert_job(db, job_type, payload)


def claim_job(lease_seconds: int = 300) -> dict[str, Any] | None:
    now = datetime.now(timezone.utc)
    now_text = iso(now)
    lease_text = iso(now + timedelta(seconds=lease_seconds))
    with connect() as db:
        db.execute(
            """UPDATE analysis_jobs
               SET status='failed', locked_until=NULL, updated_at=?,
                   last_error=COALESCE(last_error, 'Worker lease expired after final attempt')
               WHERE status='processing' AND locked_until<=? AND attempts>=max_attempts""",
            (now_text, now_text),
        )
        query = """SELECT * FROM analysis_jobs
                   WHERE (status IN ('queued','retry') AND available_at<=?)
                      OR (status='processing' AND locked_until<=?)
                   ORDER BY created_at, id LIMIT 1"""
        if DATABASE_URL:
            query += " FOR UPDATE SKIP LOCKED"
        row = db.execute(query, (now_text, now_text)).fetchone()
        if not row:
            return None
        job = dict(row)
        next_attempt = job["attempts"] + 1
        cur = db.execute(
            """UPDATE analysis_jobs
               SET status='processing', attempts=?, locked_until=?, updated_at=?
               WHERE id=? AND (
                 (status IN ('queued','retry') AND available_at<=?)
                 OR (status='processing' AND locked_until<=?)
               )""",
            (next_attempt, lease_text, now_text, job["id"], now_text, now_text),
        )
        if cur.rowcount != 1:
            return None
        job.update(status="processing", attempts=next_attempt, locked_until=lease_text)
        return job


def complete_job(job_id: str, attempts: int) -> bool:
    now = iso(datetime.now(timezone.utc))
    with connect() as db:
        cur = db.execute(
            """UPDATE analysis_jobs
               SET status=CASE WHEN job_type='analyze_ingestion' AND rerun_requested THEN 'queued' ELSE 'succeeded' END,
                   attempts=CASE WHEN job_type='analyze_ingestion' AND rerun_requested THEN 0 ELSE attempts END,
                   available_at=CASE WHEN job_type='analyze_ingestion' AND rerun_requested THEN ? ELSE available_at END,
                   rerun_requested=FALSE, locked_until=NULL, last_error=NULL, updated_at=?
               WHERE id=? AND status='processing' AND attempts=?""",
            (now, now, job_id, attempts),
        )
        return cur.rowcount == 1


def retry_job(job_id: str, attempts: int, max_attempts: int, error: str) -> bool:
    now = datetime.now(timezone.utc)
    now_text = iso(now)
    delay = min(300, 2 ** min(max(attempts - 1, 0), 8))
    retry_at = iso(now + timedelta(seconds=delay))
    status = "retry" if attempts < max_attempts else "failed"
    with connect() as db:
        cur = db.execute(
            """UPDATE analysis_jobs
               SET status=?, available_at=?, locked_until=NULL, last_error=?, updated_at=?
               WHERE id=? AND status='processing' AND attempts=?""",
            (status, retry_at, error[:2000], now_text, job_id, attempts),
        )
        return cur.rowcount == 1


def queue_stats() -> dict[str, int]:
    stats = {key: 0 for key in ("queued", "processing", "retry", "failed")}
    for row in rows("SELECT status, COUNT(*) AS total FROM analysis_jobs GROUP BY status"):
        if row["status"] in stats:
            stats[row["status"]] = row["total"]
    return stats


def get_job(job_id: str) -> dict[str, Any] | None:
    found = rows(
        "SELECT id, job_type, status, attempts, max_attempts, created_at, updated_at FROM analysis_jobs WHERE id=?",
        (job_id,),
    )
    return found[0] if found else None


def rows(query: str, params: tuple = ()) -> list[dict[str, Any]]:
    with connect() as db:
        return [dict(r) for r in db.execute(query, params).fetchall()]


def execute(query: str, params: tuple = ()) -> None:
    with connect() as db:
        db.execute(query, params)


def event_dict(row: dict[str, Any]) -> dict[str, Any]:
    row["attributes"] = json.loads(row["attributes"])
    return row
