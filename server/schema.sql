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

-- week 4: quality tracking
CREATE TABLE IF NOT EXISTS eval_runs (
  id BIGSERIAL PRIMARY KEY, project TEXT NOT NULL, label TEXT, git_sha TEXT, model TEXT,
  config JSONB DEFAULT '{}'::jsonb, n INT, passed INT, pass_rate DOUBLE PRECISION, avg_score DOUBLE PRECISION,
  total_cost NUMERIC(16,10), avg_latency_ms INT, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS eval_runs_project ON eval_runs (project, created_at DESC);
CREATE TABLE IF NOT EXISTS eval_results (
  id BIGSERIAL PRIMARY KEY, eval_run_id BIGINT NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE,
  case_id TEXT, question TEXT, answer TEXT, score DOUBLE PRECISION, passed BOOLEAN,
  missing JSONB, forbidden_hit JSONB, latency_ms INT, cost_usd NUMERIC(16,10), trace_run_id UUID
);
CREATE INDEX IF NOT EXISTS eval_results_run ON eval_results (eval_run_id);
