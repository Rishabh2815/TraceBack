CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY,
  timestamp TEXT NOT NULL,
  service TEXT NOT NULL,
  environment TEXT NOT NULL,
  kind TEXT NOT NULL,
  severity TEXT NOT NULL,
  message TEXT NOT NULL,
  trace_id TEXT,
  attributes TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_time ON events(timestamp);
CREATE INDEX IF NOT EXISTS idx_events_service_time ON events(service, timestamp);

CREATE TABLE IF NOT EXISTS deployments (
  id TEXT PRIMARY KEY,
  timestamp TEXT NOT NULL,
  service TEXT NOT NULL,
  version TEXT NOT NULL,
  summary TEXT NOT NULL,
  environment TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_deploy_time ON deployments(timestamp);

CREATE TABLE IF NOT EXISTS incidents (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  status TEXT NOT NULL,
  severity TEXT NOT NULL,
  service TEXT NOT NULL,
  started_at TEXT NOT NULL,
  detected_at TEXT NOT NULL,
  summary TEXT NOT NULL,
  report TEXT
);

CREATE TABLE IF NOT EXISTS evidence (
  id TEXT PRIMARY KEY,
  incident_id TEXT NOT NULL,
  source_type TEXT NOT NULL,
  source_id TEXT NOT NULL,
  relevance REAL NOT NULL,
  explanation TEXT NOT NULL,
  FOREIGN KEY(incident_id) REFERENCES incidents(id) ON DELETE CASCADE
);
