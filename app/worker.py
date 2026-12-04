"""Incident analysis operations executed by the durable queue worker."""
from . import db
from .detector import detect_recent
from .investigator import investigate


def process_ingestion() -> list[str]:
    # Retry investigations left incomplete by a worker crash after detection.
    incident_ids = set(detect_recent())
    incident_ids.update(
        row["id"] for row in db.rows(
            "SELECT id FROM incidents WHERE report IS NULL OR report=''"
        )
    )
    for incident_id in sorted(incident_ids):
        investigate(incident_id)
    return sorted(incident_ids)


def process_incident(incident_id: str) -> dict:
    return investigate(incident_id)
