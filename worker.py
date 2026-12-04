"""Background orchestration boundary; replace with a durable queue for multi-instance deployments."""
from .detector import detect_recent
from .investigator import investigate


def process_ingestion() -> list[str]:
    incident_ids = detect_recent()
    for incident_id in incident_ids:
        investigate(incident_id)
    return incident_ids


def process_incident(incident_id: str) -> dict:
    return investigate(incident_id)
