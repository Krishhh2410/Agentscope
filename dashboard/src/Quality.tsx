import { useEffect, useState } from "react";
import { EvalResult, EvalRun, fmtCost, fmtDelta, fmtDur, fmtWhen, getEval, listEvals, pct } from "./api";

const nameOf = (e: EvalRun) => e.label || e.git_sha || `#${e.id}`;

export function QualityList() {
  const [project, setProject] = useState(() => localStorage.getItem("as-eval-project") || "doc-analyst-evals");
  const [evals, setEvals] = useState<EvalRun[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    localStorage.setItem("as-eval-project", project);
    let alive = true;
    const load = () => listEvals(project).then((r) => alive && (setEvals(r), setErr(null))).catch((e) => alive && setErr(String(e)));
    load();
    const t = setInterval(load, 5000);
    return () => { alive = false; clearInterval(t); };
  }, [project]);

  const series = evals ? [...evals].reverse() : [];
  const W = 640, H = 150, pad = 28, bw = Math.min(40, (W - pad * 2) / Math.max(series.length, 1) - 8);

  return (
    <main className="page">
      <div className="row-between">
        <h1>Quality over time</h1>
        <label className="project">Project
          <input value={project} onChange={(e) => setProject(e.target.value.trim())} />
        </label>
      </div>
      <p className="muted">Each bar is one run of the test set. Run <code>python evals/run_eval.py</code> after a code change to add a bar.</p>

      {err && <p className="notice bad">Can't reach the API ({err}).</p>}
      {evals && evals.length === 0 && <p className="notice">No eval runs in “{project}” yet. Run <code>python evals/run_eval.py --mock</code>.</p>}

      {series.length > 0 && (
        <figure className="chart">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Pass rate of each eval run, oldest to newest">
            {[0, 0.5, 1].map((v) => (
              <g key={v}>
                <line x1={pad} x2={W - 8} y1={H - 24 - v * (H - 44)} y2={H - 24 - v * (H - 44)} className="grid" />
                <text x={4} y={H - 20 - v * (H - 44)} className="axis">{v * 100}%</text>
              </g>
            ))}
            {series.map((e, i) => {
              const x = pad + 8 + i * ((W - pad * 2) / series.length);
              const h = e.pass_rate * (H - 44);
              const down = e.prev_pass_rate != null && e.pass_rate < e.prev_pass_rate;
              return (
                <g key={e.id} onClick={() => (location.hash = `#/quality/${e.id}`)} className="bar-g">
                  <title>{`${nameOf(e)}: ${pct(e.pass_rate)}`}</title>
                  <rect x={x} y={H - 24 - h} width={bw} height={Math.max(h, 2)} className={down ? "qbar down" : "qbar"} rx={2} />
                  <text x={x + bw / 2} y={H - 8} textAnchor="middle" className="axis">{nameOf(e).slice(0, 7)}</text>
                </g>
              );
            })}
          </svg>
        </figure>
      )}

      {evals && evals.length > 0 && (
        <div className="table-wrap">
          <table className="runs">
            <thead><tr><th>Version</th><th>When</th><th>Model</th><th className="num">Retrieval top-k</th><th className="num">Pass rate</th><th className="num">Change</th><th className="num">Avg time</th><th className="num">Cost</th></tr></thead>
            <tbody>
              {evals.map((e) => {
                const d = e.prev_pass_rate == null ? 0 : e.pass_rate - e.prev_pass_rate;
                return (
                  <tr key={e.id} tabIndex={0} onClick={() => (location.hash = `#/quality/${e.id}`)}
                      onKeyDown={(k) => k.key === "Enter" && (location.hash = `#/quality/${e.id}`)}>
                    <td>{nameOf(e)}</td><td>{fmtWhen(e.created_at)}</td><td>{e.model}</td>
                    <td className="num">{e.config?.top_k ?? "–"}</td>
                    <td className="num">{e.passed}/{e.n} · {pct(e.pass_rate)}</td>
                    <td className={`num ${d < 0 ? "worse" : d > 0 ? "better" : ""}`}>{fmtDelta(e.pass_rate, e.prev_pass_rate)}</td>
                    <td className="num">{fmtDur(e.avg_latency_ms)}</td><td className="num">{fmtCost(e.total_cost)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}

export function EvalView({ id }: { id: string }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof getEval>> | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { getEval(id).then(setData).catch((e) => setErr(String(e))); }, [id]);

  if (err) return <main className="page"><p className="notice bad">Couldn't load this eval ({err}).</p></main>;
  if (!data) return <main className="page"><p className="notice">Loading…</p></main>;
  const { eval: ev, previous, results } = data;
  const regressed = results.filter((r) => r.status === "regressed");
  const fixed = results.filter((r) => r.status === "fixed");
  const order = { regressed: 0, fixed: 1, new: 2, same: 3 } as const;
  const sorted = [...results].sort((a, b) => order[a.status] - order[b.status] || Number(a.passed) - Number(b.passed));

  return (
    <main className="page">
      <a href="#/quality" className="back">All eval runs</a>
      <div className="run-head">
        <h1>{nameOf(ev)}</h1>
        <dl className="stats">
          <div><dt>Pass rate</dt><dd>{pct(ev.pass_rate)}</dd></div>
          <div><dt>vs previous{previous ? ` (${nameOf(previous)})` : ""}</dt><dd>{fmtDelta(ev.pass_rate, previous?.pass_rate)}</dd></div>
          <div><dt>Passed</dt><dd>{ev.passed}/{ev.n}</dd></div>
          <div><dt>Model</dt><dd>{ev.model}</dd></div>
          <div><dt>Top-k</dt><dd>{ev.config?.top_k ?? "–"}</dd></div>
          <div><dt>Cost</dt><dd>{fmtCost(ev.total_cost)}</dd></div>
        </dl>
      </div>

      {(regressed.length > 0 || fixed.length > 0) && (
        <section className={`findings ${regressed.length ? "" : "good"}`}>
          {regressed.length > 0 && <p><strong>{regressed.length} regressed</strong> since the previous run: {regressed.map((r) => r.case_id).join(", ")}</p>}
          {fixed.length > 0 && <p><strong>{fixed.length} fixed</strong>: {fixed.map((r) => r.case_id).join(", ")}</p>}
        </section>
      )}

      <div className="table-wrap">
        <table className="runs cases">
          <thead><tr><th>Result</th><th>Case</th><th>Question and answer</th><th className="num">Time</th><th></th></tr></thead>
          <tbody>{sorted.map((r) => <CaseRow key={r.id} r={r} />)}</tbody>
        </table>
      </div>
    </main>
  );
}

function CaseRow({ r }: { r: EvalResult }) {
  return (
    <tr className="case">
      <td><span className={`chip ${r.passed ? "pass" : "fail"}`}>{r.passed ? "pass" : "fail"}</span>
        {r.status !== "same" && r.status !== "new" && <span className={`chip ${r.status}`}>{r.status}</span>}</td>
      <td className="wrap">{r.case_id}</td>
      <td className="wrap">
        <div>{r.question}</div>
        <details><summary>Answer</summary><pre className="block">{r.answer}</pre></details>
        {r.missing.length > 0 && <div className="why">Missing: {r.missing.join("; ")}</div>}
        {r.forbidden_hit.length > 0 && <div className="why">Said something wrong: {r.forbidden_hit.join("; ")}</div>}
      </td>
      <td className="num">{fmtDur(r.latency_ms)}</td>
      <td>{r.trace_run_id && <a className="link" href={`#/run/${r.trace_run_id}`}>Trace</a>}</td>
    </tr>
  );
}
