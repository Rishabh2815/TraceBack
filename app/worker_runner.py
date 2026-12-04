"""Long-running consumer for durable analysis jobs stored in PostgreSQL."""
import json
import logging
import os
import time

from . import db
from .worker import process_incident, process_ingestion


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("traceback.worker")


def run_job(job: dict) -> None:
    payload = json.loads(job["payload"])
    if job["job_type"] == "analyze_ingestion":
        process_ingestion()
    elif job["job_type"] == "investigate_incident":
        incident_id = payload.get("incident_id")
        if not incident_id:
            raise ValueError("investigate_incident job requires incident_id")
        process_incident(incident_id)
    else:
        raise ValueError(f"Unknown job type: {job['job_type']}")


def run_forever() -> None:
    db.init_db()
    poll_seconds = max(0.05, float(os.getenv("WORKER_POLL_INTERVAL_SECONDS", "0.5")))
    lease_seconds = max(30, int(os.getenv("JOB_LEASE_SECONDS", "300")))
    logger.info("Worker started (poll=%ss, lease=%ss)", poll_seconds, lease_seconds)

    while True:
        job = db.claim_job(lease_seconds)
        if not job:
            time.sleep(poll_seconds)
            continue

        logger.info(
            "Claimed job id=%s type=%s attempt=%s/%s",
            job["id"], job["job_type"], job["attempts"], job["max_attempts"],
        )
        try:
            if job["job_type"] == "analyze_ingestion":
                # Let short bursts share one pass; new writes during processing
                # set rerun_requested transactionally on this active job.
                time.sleep(min(poll_seconds, 0.5))
            run_job(job)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            updated = db.retry_job(
                job["id"], job["attempts"], job["max_attempts"], error
            )
            logger.exception(
                "Job failed id=%s attempt=%s retry_recorded=%s",
                job["id"], job["attempts"], updated,
            )
        else:
            updated = db.complete_job(job["id"], job["attempts"])
            logger.info("Job completed id=%s state_updated=%s", job["id"], updated)


if __name__ == "__main__":
    try:
        run_forever()
    except KeyboardInterrupt:
        logger.info("Worker stopped")
