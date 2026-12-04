import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .config import DATABASE_PATH, DATABASE_URL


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
        return PostgresConnection(psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=10))
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init_db() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS events (
          id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, service TEXT NOT NULL,
          environment TEXT NOT NULL, kind TEXT NOT NULL, severity TEXT NOT NULL,
          message TEXT NOT NULL, trace_id TEXT, attributes TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_events_time ON events(timestamp);
        CREATE INDEX IF NOT EXISTS idx_events_service_time ON events(service, timestamp);
        CREATE TABLE IF NOT EXISTS deployments (
          id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, service TEXT NOT NULL,
          version TEXT NOT NULL, summary TEXT NOT NULL, environment TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_deploy_time ON deployments(timestamp);
        CREATE TABLE IF NOT EXISTS incidents (
          id TEXT PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL,
          severity TEXT NOT NULL, service TEXT NOT NULL, started_at TEXT NOT NULL,
          detected_at TEXT NOT NULL, summary TEXT NOT NULL, report TEXT
        );
        CREATE TABLE IF NOT EXISTS evidence (
          id TEXT PRIMARY KEY, incident_id TEXT NOT NULL, source_type TEXT NOT NULL,
          source_id TEXT NOT NULL, relevance REAL NOT NULL, explanation TEXT NOT NULL,
          FOREIGN KEY(incident_id) REFERENCES incidents(id) ON DELETE CASCADE
        );
        """)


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
