import json, os, time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional
import asyncpg
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from .detectors import run_detectors

DB_URL = os.getenv("DATABASE_URL", "postgresql://agentscope:agentscope@localhost:5432/agentscope")
API_KEY = os.getenv("AGENTSCOPE_API_KEY")  # optional
JSON_COLS = ("metadata", "input", "output", "raw_request", "attributes", "messages", "config", "missing", "forbidden_hit")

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

class ReplayIn(BaseModel):
    model: Optional[str] = None; messages: Optional[list] = None; temperature: Optional[float] = None

@asynccontextmanager
async def lifespan(app):
    if os.getenv("AGENTSCOPE_ENV") == "prod" and not API_KEY:
        raise RuntimeError("AGENTSCOPE_API_KEY must be set when AGENTSCOPE_ENV=prod")
    app.state.pool = await asyncpg.create_pool(DB_URL, min_size=1, max_size=10)
    async with app.state.pool.acquire() as c:
        await c.execute((Path(__file__).parent.parent / "schema.sql").read_text())
    yield
    await app.state.pool.close()

app = FastAPI(title="AgentScope", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
J = lambda v: json.dumps(v, default=str) if v is not None else None

def row(r):
    d = dict(r)
    for k in JSON_COLS:
        if isinstance(d.get(k), str):
            try: d[k] = json.loads(d[k])
            except ValueError: pass
    return d

@app.get("/health")
async def health(): return {"ok": True}

# ---------- ingest ----------
@app.post("/v1/ingest")
async def ingest(b: Batch, bg: BackgroundTasks, x_api_key: Optional[str] = Header(None)):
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
    # re-check every finished run this batch touched (late spans re-trigger it; detectors are idempotent)
    touched = {r.id for r in b.runs} | {s.run_id for s in b.spans}
    bg.add_task(analyze_many, list(touched))
    return {"runs": len(b.runs), "spans": len(b.spans)}

# ---------- detectors ----------
async def analyze(c, run_id: str) -> int:
    run = await c.fetchrow("SELECT * FROM runs WHERE id=$1", run_id)
    if not run or run["status"] == "running": return 0
    run = row(run)
    spans = [row(s) for s in await c.fetch("SELECT * FROM spans WHERE run_id=$1 ORDER BY started_at", run_id)]
    hist = await c.fetch("""
      SELECT COALESCE(sum(s.cost_usd),0)::float AS cost FROM runs r LEFT JOIN spans s ON s.run_id=r.id
      WHERE r.project=$1 AND r.name=$2 AND r.id<>$3 AND r.status<>'running' AND r.started_at < $4
      GROUP BY r.id ORDER BY r.started_at DESC LIMIT 20""", run["project"], run["name"], run["id"], run["started_at"])
    findings = run_detectors(run, spans, {"history_costs": [h["cost"] for h in hist]})
    async with c.transaction():
        # serialize per run: two batches finishing at once must not both insert findings
        await c.execute("SELECT pg_advisory_xact_lock(hashtext($1))", run_id)
        await c.execute("DELETE FROM findings WHERE run_id=$1", run_id)
        for f in findings:
            await c.execute("INSERT INTO findings (run_id, span_id, detector, severity, message) VALUES ($1,$2,$3,$4,$5)",
                            run_id, f["span_id"], f["detector"], f["severity"], f["message"])
    return len(findings)

async def analyze_many(ids):
    async with app.state.pool.acquire() as c:
        for i in ids:
            await analyze(c, i)

@app.post("/v1/runs/{run_id}/analyze")
async def analyze_one(run_id: str):
    async with app.state.pool.acquire() as c:
        return {"findings": await analyze(c, run_id)}

@app.post("/v1/analyze")
async def analyze_project(project: str = "default"):
    """Backfill: re-run all detectors on every finished run in a project."""
    async with app.state.pool.acquire() as c:
        ids = [r["id"] for r in await c.fetch("SELECT id FROM runs WHERE project=$1 AND status<>'running'", project)]
        total = 0
        for i in ids:
            total += await analyze(c, str(i))
    return {"runs": len(ids), "findings": total}

# ---------- read ----------
RUN_SUMMARY = """
  SELECT r.*, count(s.id) AS steps,
    COALESCE(sum(s.cost_usd),0)::float AS cost_usd,
    COALESCE(sum(COALESCE(s.prompt_tokens,0)+COALESCE(s.completion_tokens,0)),0) AS tokens,
    count(s.id) FILTER (WHERE s.status='error') AS errors,
    (SELECT count(*) FROM findings f WHERE f.run_id=r.id AND f.severity<>'info') AS issues
  FROM runs r LEFT JOIN spans s ON s.run_id = r.id"""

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
    findings = await p.fetch("""SELECT * FROM findings WHERE run_id=$1
      ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, id""", run_id)
    return {"run": row(run), "spans": [row(s) for s in spans], "findings": [dict(f) for f in findings]}

# ---------- replay ----------
def full_model(span) -> str:
    model, provider = span["model"] or "", (span["attributes"] or {}).get("provider")
    return f"{provider}/{model}" if provider and not model.startswith(provider + "/") else model

@app.post("/v1/spans/{span_id}/replay")
async def replay(span_id: str, body: ReplayIn):
    import litellm  # imported lazily: only replay needs it
    s = await app.state.pool.fetchrow("SELECT * FROM spans WHERE id=$1", span_id)
    if not s: raise HTTPException(404, "step not found")
    s = row(s)
    if s["kind"] != "llm": raise HTTPException(400, "only LLM steps can be replayed")
    if isinstance(s["input"], dict) and s["input"].get("_truncated"):
        raise HTTPException(400, "this prompt was truncated when recorded, so it can't be replayed exactly")
    msgs = body.messages or (s["input"] or {}).get("messages")
    if not msgs: raise HTTPException(400, "no prompt was recorded for this step")
    params = {"model": body.model or full_model(s), "messages": msgs}
    op = (s["attributes"] or {}).get("optional_params") or {}
    if op.get("tools"): params["tools"] = op["tools"]
    temp = body.temperature if body.temperature is not None else op.get("temperature")
    if temp is not None: params["temperature"] = temp

    t0, out, err, usage, cost = time.perf_counter(), None, None, None, None
    try:
        resp = await litellm.acompletion(**params)
        m = resp.choices[0].message
        out = {"content": m.content, "tool_calls": [tc.model_dump() for tc in (m.tool_calls or [])],
               "finish_reason": resp.choices[0].finish_reason}
        usage = resp.usage
        try:  # price by the full provider/model name we called (resp.model drops the provider prefix)
            a, b = litellm.cost_per_token(model=params["model"], prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens)
            cost = a + b
        except Exception: cost = None
    except Exception as e:
        err = str(e)[:1000]
    latency = int((time.perf_counter() - t0) * 1000)
    rec = await app.state.pool.fetchrow("""
      INSERT INTO replays (span_id, model, messages, output, prompt_tokens, completion_tokens, cost_usd, latency_ms, error)
      VALUES ($1,$2,$3::jsonb,$4::jsonb,$5,$6,$7,$8,$9) RETURNING *""",
      span_id, params["model"], J(msgs), J(out), getattr(usage, "prompt_tokens", None),
      getattr(usage, "completion_tokens", None), cost, latency, err)
    return row(rec)

@app.get("/v1/spans/{span_id}/replays")
async def list_replays(span_id: str):
    rows = await app.state.pool.fetch("SELECT * FROM replays WHERE span_id=$1 ORDER BY created_at DESC LIMIT 20", span_id)
    return [row(r) for r in rows]


# ---------- quality tracking (evals) ----------
class EvalResultIn(BaseModel):
    case_id: str; question: str = ""; answer: str = ""; score: float = 0.0; passed: bool = False
    missing: list = []; forbidden_hit: list = []; latency_ms: int = 0; cost_usd: float = 0.0
    trace_run_id: Optional[str] = None

class EvalIn(BaseModel):
    project: str = "default"; label: Optional[str] = None; git_sha: Optional[str] = None; model: Optional[str] = None
    config: dict = {}; results: list[EvalResultIn]

@app.post("/v1/evals")
async def create_eval(e: EvalIn, x_api_key: Optional[str] = Header(None)):
    if API_KEY and x_api_key != API_KEY: raise HTTPException(401, "bad api key")
    if not e.results: raise HTTPException(400, "no results")
    n = len(e.results); passed = sum(r.passed for r in e.results)
    async with app.state.pool.acquire() as c, c.transaction():
        eid = await c.fetchval("""INSERT INTO eval_runs (project,label,git_sha,model,config,n,passed,pass_rate,avg_score,total_cost,avg_latency_ms)
          VALUES ($1,$2,$3,$4,$5::jsonb,$6,$7,$8,$9,$10,$11) RETURNING id""",
          e.project, e.label, e.git_sha, e.model, J(e.config), n, passed, passed / n,
          sum(r.score for r in e.results) / n, sum(r.cost_usd for r in e.results),
          int(sum(r.latency_ms for r in e.results) / n))
        for r in e.results:
            await c.execute("""INSERT INTO eval_results (eval_run_id,case_id,question,answer,score,passed,missing,forbidden_hit,latency_ms,cost_usd,trace_run_id)
              VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb,$9,$10,$11)""",
              eid, r.case_id, r.question, r.answer, r.score, r.passed, J(r.missing), J(r.forbidden_hit),
              r.latency_ms, r.cost_usd, r.trace_run_id)
    return {"id": eid, "pass_rate": passed / n}

@app.get("/v1/evals")
async def list_evals(project: str = "doc-analyst-evals", limit: int = 30):
    rows = [row(r) for r in await app.state.pool.fetch(
        "SELECT * FROM eval_runs WHERE project=$1 ORDER BY created_at DESC LIMIT $2", project, limit + 1)]
    for i, r in enumerate(rows):
        r["prev_pass_rate"] = rows[i + 1]["pass_rate"] if i + 1 < len(rows) else None
    return rows[:limit]

@app.get("/v1/evals/{eval_id}")
async def get_eval(eval_id: int):
    p = app.state.pool
    ev = await p.fetchrow("SELECT * FROM eval_runs WHERE id=$1", eval_id)
    if not ev: raise HTTPException(404, "eval not found")
    ev = row(ev)
    prev = await p.fetchrow("SELECT * FROM eval_runs WHERE project=$1 AND created_at < $2 ORDER BY created_at DESC LIMIT 1",
                            ev["project"], ev["created_at"])
    results = [row(r) for r in await p.fetch("SELECT * FROM eval_results WHERE eval_run_id=$1 ORDER BY id", eval_id)]
    before = {}
    if prev:
        before = {r["case_id"]: r["passed"] for r in await p.fetch("SELECT case_id, passed FROM eval_results WHERE eval_run_id=$1", prev["id"])}
    for r in results:
        was = before.get(r["case_id"])
        r["status"] = "new" if was is None else "regressed" if was and not r["passed"] else "fixed" if (not was) and r["passed"] else "same"
    return {"eval": ev, "previous": row(prev) if prev else None, "results": results}
