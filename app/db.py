import json
import re
import sqlite3
from datetime import datetime, timezone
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


def rows(query: str, params: tuple = ()) -> list[dict[str, Any]]:
    with connect() as db:
        return [dict(r) for r in db.execute(query, params).fetchall()]


def execute(query: str, params: tuple = ()) -> None:
    with connect() as db:
        db.execute(query, params)


def event_dict(row: dict[str, Any]) -> dict[str, Any]:
    row["attributes"] = json.loads(row["attributes"])
    return row
