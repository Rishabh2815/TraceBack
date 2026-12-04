CREATE TABLE IF NOT EXISTS analysis_jobs (
  id TEXT PRIMARY KEY,
  job_type TEXT NOT NULL,
  dedupe_key TEXT,
  payload TEXT NOT NULL,
  status TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  max_attempts INTEGER NOT NULL DEFAULT 5,
  rerun_requested BOOLEAN NOT NULL DEFAULT FALSE,
  available_at TEXT NOT NULL,
  locked_until TEXT,
  last_error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_claim ON analysis_jobs(status, available_at, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_analysis_jobs_active_dedupe
  ON analysis_jobs(dedupe_key)
  WHERE dedupe_key IS NOT NULL AND status IN ('queued','retry','processing');
