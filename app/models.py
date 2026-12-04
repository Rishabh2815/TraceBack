from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TelemetryEvent(BaseModel):
    id: str = Field(min_length=1, max_length=160)
    timestamp: datetime = Field(default_factory=utcnow)
    service: str = Field(min_length=1, max_length=120)
    environment: str = "demo"
    kind: Literal["request", "log", "metric", "trace"] = "log"
    severity: Literal["debug", "info", "warning", "error", "critical"] = "info"
    message: str = ""
    trace_id: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class EventBatch(BaseModel):
    events: list[TelemetryEvent] = Field(min_length=1, max_length=2000)


class Deployment(BaseModel):
    id: str = Field(min_length=1, max_length=160)
    timestamp: datetime = Field(default_factory=utcnow)
    service: str
    version: str
    summary: str
    environment: str = "demo"


class ScenarioRequest(BaseModel):
    scenario_id: str = "bad-deploy"
