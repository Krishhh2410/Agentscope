export type Run = {
  id: string; project: string; name: string; status: string;
  started_at: string; ended_at: string | null; metadata: Record<string, unknown>;
  steps: number; cost_usd: number; tokens: number; errors: number;
};
export type Span = {
  id: string; run_id: string; parent_id: string | null; kind: string; name: string; status: string;
  started_at: string; ended_at: string | null; input: any; output: any; error: string | null;
  model: string | null; prompt_tokens: number | null; completion_tokens: number | null;
  cost_usd: number | string | null; raw_request: any; attributes: any;
};
export type RunDetail = { run: Run; spans: Span[]; findings: any[] };

const BASE = import.meta.env.VITE_API_URL ?? "";
async function get<T>(path: string): Promise<T> {
  const r = await fetch(BASE + path);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}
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
