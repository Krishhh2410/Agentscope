import json, os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional
import asyncpg
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

DB_URL = os.getenv("DATABASE_URL", "postgresql://agentscope:agentscope@localhost:5432/agentscope")
API_KEY = os.getenv("AGENTSCOPE_API_KEY")  # optional

class RunIn(BaseModel):
    id: str; name: Optional[str] = None; status: str = "running"
    started_at: float; ended_at: Optional[float] = None; metadata: dict = {}

class SpanIn(BaseModel):
    id: str; run_id: str; parent_id: Optional[str] = None; kind: str; name: Optional[str] = None
    status: str = "ok"; started_at: float; ended_at: Optional[float] = None
    input: Any = None; output: Any = None; error: Optional[str] = None
    model: Optional[str] = None; prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None; cost_usd: Optional[float] = None
    raw_request: Any = None; attributes: dict = {}

class Batch(BaseModel):
    project: str = "default"; runs: list[RunIn] = []; spans: list[SpanIn] = []

@asynccontextmanager
async def lifespan(app):
    app.state.pool = await asyncpg.create_pool(DB_URL, min_size=1, max_size=10)
    async with app.state.pool.acquire() as c:
        await c.execute((Path(__file__).parent.parent / "schema.sql").read_text())
    yield
    await app.state.pool.close()

app = FastAPI(title="AgentScope", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
J = lambda v: json.dumps(v, default=str) if v is not None else None

@app.get("/health")
async def health(): return {"ok": True}

@app.post("/v1/ingest")
async def ingest(b: Batch, x_api_key: Optional[str] = Header(None)):
    if API_KEY and x_api_key != API_KEY: raise HTTPException(401, "bad api key")
    async with app.state.pool.acquire() as c, c.transaction():
        for r in b.runs:
            await c.execute("""
              INSERT INTO runs (id, project, name, status, started_at, ended_at, metadata)
              VALUES ($1,$2,$3,$4,to_timestamp($5),to_timestamp($6),$7::jsonb)
              ON CONFLICT (id) DO UPDATE SET status=EXCLUDED.status,
                ended_at=COALESCE(EXCLUDED.ended_at, runs.ended_at),
                metadata=runs.metadata || EXCLUDED.metadata""",
              r.id, b.project, r.name, r.status, r.started_at, r.ended_at, J(r.metadata))
        for s in b.spans:
            await c.execute("""
              INSERT INTO spans (id, run_id, parent_id, kind, name, status, started_at, ended_at,
                input, output, error, model, prompt_tokens, completion_tokens, cost_usd, raw_request, attributes)
              VALUES ($1,$2,$3,$4,$5,$6,to_timestamp($7),to_timestamp($8),$9::jsonb,$10::jsonb,$11,$12,$13,$14,$15,$16::jsonb,$17::jsonb)
              ON CONFLICT (id) DO NOTHING""",
              s.id, s.run_id, s.parent_id, s.kind, s.name, s.status, s.started_at, s.ended_at,
              J(s.input), J(s.output), s.error, s.model, s.prompt_tokens, s.completion_tokens,
              s.cost_usd, J(s.raw_request), J(s.attributes))
    return {"runs": len(b.runs), "spans": len(b.spans)}

RUN_SUMMARY = """
  SELECT r.*, count(s.id) AS steps,
    COALESCE(sum(s.cost_usd),0)::float AS cost_usd,
    COALESCE(sum(COALESCE(s.prompt_tokens,0)+COALESCE(s.completion_tokens,0)),0) AS tokens,
    count(s.id) FILTER (WHERE s.status='error') AS errors
  FROM runs r LEFT JOIN spans s ON s.run_id = r.id"""

def row(r):
    d = dict(r)
    for k, v in d.items():
        if isinstance(v, str) and k in ("metadata","input","output","raw_request","attributes"):
            d[k] = json.loads(v)
    return d

@app.get("/v1/runs")
async def list_runs(project: str = "default", limit: int = 50):
    rows = await app.state.pool.fetch(RUN_SUMMARY + " WHERE r.project=$1 GROUP BY r.id ORDER BY r.started_at DESC LIMIT $2", project, limit)
    return [row(r) for r in rows]

@app.get("/v1/runs/{run_id}")
async def get_run(run_id: str):
    p = app.state.pool
    run = await p.fetchrow(RUN_SUMMARY + " WHERE r.id=$1 GROUP BY r.id", run_id)
    if not run: raise HTTPException(404, "run not found")
    spans = await p.fetch("SELECT * FROM spans WHERE run_id=$1 ORDER BY started_at", run_id)
    findings = await p.fetch("SELECT * FROM findings WHERE run_id=$1 ORDER BY id", run_id)
    return {"run": row(run), "spans": [row(s) for s in spans], "findings": [dict(f) for f in findings]}
