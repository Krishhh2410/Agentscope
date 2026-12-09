CREATE TABLE IF NOT EXISTS runs (
  id UUID PRIMARY KEY, project TEXT NOT NULL, name TEXT, status TEXT,
  started_at TIMESTAMPTZ, ended_at TIMESTAMPTZ, metadata JSONB DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS runs_project_time ON runs (project, started_at DESC);

CREATE TABLE IF NOT EXISTS spans (
  id UUID PRIMARY KEY, run_id UUID NOT NULL, parent_id UUID,
  kind TEXT NOT NULL, name TEXT, status TEXT,
  started_at TIMESTAMPTZ, ended_at TIMESTAMPTZ,
  input JSONB, output JSONB, error TEXT,
  model TEXT, prompt_tokens INT, completion_tokens INT, cost_usd NUMERIC(16,10),
  raw_request JSONB, attributes JSONB DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS spans_run ON spans (run_id, started_at);

-- filled by detectors in week 3
CREATE TABLE IF NOT EXISTS findings (
  id BIGSERIAL PRIMARY KEY, run_id UUID NOT NULL, span_id UUID,
  detector TEXT NOT NULL, severity TEXT NOT NULL, message TEXT,
  created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS findings_run ON findings (run_id);

-- week 3
ALTER TABLE spans ALTER COLUMN cost_usd TYPE NUMERIC(16,10);
CREATE INDEX IF NOT EXISTS findings_span ON findings (span_id);
CREATE TABLE IF NOT EXISTS replays (
  id BIGSERIAL PRIMARY KEY, span_id UUID NOT NULL, model TEXT,
  messages JSONB, output JSONB, prompt_tokens INT, completion_tokens INT,
  cost_usd NUMERIC(16,10), latency_ms INT, error TEXT, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS replays_span ON replays (span_id, created_at DESC);
