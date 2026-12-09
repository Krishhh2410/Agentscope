export type Run = {
  id: string; project: string; name: string; status: string;
  started_at: string; ended_at: string | null; metadata: Record<string, unknown>;
  steps: number; cost_usd: number; tokens: number; errors: number; issues: number;
};
export type Finding = { id: number; run_id: string; span_id: string | null; detector: string; severity: "error" | "warning" | "info"; message: string };
export type Replay = { id: number; span_id: string; model: string; output: any; prompt_tokens: number | null;
  completion_tokens: number | null; cost_usd: number | string | null; latency_ms: number; error: string | null; created_at: string };
export type Span = {
  id: string; run_id: string; parent_id: string | null; kind: string; name: string; status: string;
  started_at: string; ended_at: string | null; input: any; output: any; error: string | null;
  model: string | null; prompt_tokens: number | null; completion_tokens: number | null;
  cost_usd: number | string | null; raw_request: any; attributes: any;
};
export type EvalRun = { id: number; project: string; label: string | null; git_sha: string | null; model: string | null;
  config: { top_k?: number; cases?: number }; n: number; passed: number; pass_rate: number; avg_score: number;
  total_cost: number | string; avg_latency_ms: number; created_at: string; prev_pass_rate?: number | null };
export type EvalResult = { id: number; case_id: string; question: string; answer: string; score: number; passed: boolean;
  missing: string[]; forbidden_hit: string[]; latency_ms: number; cost_usd: number | string; trace_run_id: string | null;
  status: "new" | "regressed" | "fixed" | "same" };
export type RunDetail = { run: Run; spans: Span[]; findings: Finding[] };

const BASE = import.meta.env.VITE_API_URL ?? "";
async function get<T>(path: string): Promise<T> {
  const r = await fetch(BASE + path);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}
async function post<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(BASE + path, { method: "POST", headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `${r.status} ${r.statusText}`);
  return data;
}
export const analyzeProject = (project: string) =>
  post<{ runs: number; findings: number }>(`/v1/analyze?project=${encodeURIComponent(project)}`);
export const replaySpan = (id: string, body: { model?: string; messages?: unknown[] }) => post<Replay>(`/v1/spans/${id}/replay`, body);
export const listRuns = (project: string) => get<Run[]>(`/v1/runs?project=${encodeURIComponent(project)}&limit=100`);
export const getRun = (id: string) => get<RunDetail>(`/v1/runs/${id}`);

export const ms = (a: string, b: string | null) => (b ? new Date(b).getTime() - new Date(a).getTime() : 0);
export const fmtDur = (n: number) => (n < 1000 ? `${Math.round(n)} ms` : `${(n / 1000).toFixed(2)} s`);
export const fmtCost = (v: number | string | null) => {
  const n = Number(v ?? 0);
  return n === 0 ? "$0" : n < 0.01 ? `$${n.toFixed(6)}` : `$${n.toFixed(4)}`;
};
export const fmtWhen = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });

export const listEvals = (project: string) => get<EvalRun[]>(`/v1/evals?project=${encodeURIComponent(project)}&limit=30`);
export const getEval = (id: string) => get<{ eval: EvalRun; previous: EvalRun | null; results: EvalResult[] }>(`/v1/evals/${id}`);
export const pct = (v: number) => `${(v * 100).toFixed(1)}%`;
export const fmtDelta = (now: number, prev: number | null | undefined) =>
  prev == null ? "first run" : `${now - prev >= 0 ? "+" : "−"}${Math.abs((now - prev) * 100).toFixed(1)} pts`;
