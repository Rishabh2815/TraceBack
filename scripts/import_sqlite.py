"""Copy a SQLite snapshot into PostgreSQL. Run with DATABASE_URL set."""
import argparse
import sqlite3
from pathlib import Path

from app import db


TABLES = {
    "events": ("id", "timestamp", "service", "environment", "kind", "severity", "message", "trace_id", "attributes"),
    "deployments": ("id", "timestamp", "service", "version", "summary", "environment"),
    "incidents": ("id", "title", "status", "severity", "service", "started_at", "detected_at", "summary", "report"),
    "evidence": ("id", "incident_id", "source_type", "source_id", "relevance", "explanation"),
    "analysis_jobs": ("id", "job_type", "dedupe_key", "payload", "status", "attempts", "max_attempts",
                      "rerun_requested", "available_at", "locked_until", "last_error", "created_at", "updated_at"),
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="Path to a consistent SQLite backup")
    args = parser.parse_args()
    snapshot = args.snapshot.resolve(strict=True)
    with sqlite3.connect(snapshot.as_uri() + "?mode=ro", uri=True) as source:
        source.execute("BEGIN")
        existing = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if missing := set(TABLES) - existing:
            raise RuntimeError(f"Snapshot is missing tables: {', '.join(sorted(missing))}")
        db.init_db()
        with db.connect() as target:
            for table, columns in TABLES.items():
                names = ", ".join(columns)
                placeholders = ", ".join("?" for _ in columns)
                inserted = skipped = 0
                for row in source.execute(f"SELECT {names} FROM {table}"):
                    values = list(row)
                    if table == "analysis_jobs":
                        values[7] = bool(values[7])
                    cur = target.execute(
                        f"INSERT INTO {table} ({names}) VALUES ({placeholders}) ON CONFLICT DO NOTHING",
                        tuple(values),
                    )
                    inserted += cur.rowcount
                    skipped += int(cur.rowcount == 0)
                print(f"{table}: {inserted} inserted, {skipped} skipped")
    print("Import committed. Review skipped rows before switching traffic.")


if __name__ == "__main__":
    main()
