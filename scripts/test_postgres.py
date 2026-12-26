"""Run against a disposable PostgreSQL database using DATABASE_URL."""
from datetime import datetime, timezone
from uuid import uuid4

from app import db


def main() -> None:
    db.init_db()
    db.init_db()
    event = {
        "id": str(uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "service": "migration-test",
        "message": "PostgreSQL migration test",
    }
    inserted, job_id = db.insert_events_and_enqueue([event])
    assert inserted == 1 and job_id
    assert db.insert_events_and_enqueue([event]) == (0, None)
    assert db.rows("SELECT id FROM events WHERE id=?", (event["id"],))
    job = db.claim_job()
    assert job and job["id"] == job_id
    assert db.complete_job(job["id"], job["attempts"])
    assert db.get_job(job_id)["status"] == "succeeded"
    print("PostgreSQL migrations, duplicate ingestion and job lifecycle passed.")


if __name__ == "__main__":
    main()
