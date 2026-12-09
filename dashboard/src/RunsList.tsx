import { useEffect, useState } from "react";
import { analyzeProject, listRuns, Run, fmtCost, fmtDur, fmtWhen, ms } from "./api";

export default function RunsList() {
  const [project, setProject] = useState(() => localStorage.getItem("as-project") || "doc-analyst");
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [tick, setTick] = useState(0);
  const recheck = () => {
    setChecking(true);
    analyzeProject(project).then(() => setTick((t) => t + 1)).catch((e) => setErr(String(e))).finally(() => setChecking(false));
  };

  useEffect(() => {
    localStorage.setItem("as-project", project);
    let alive = true;
    const load = () => listRuns(project)
      .then((r) => { if (alive) { setRuns(r); setErr(null); } })
      .catch((e) => alive && setErr(String(e)));
    load();
    const t = setInterval(load, 5000); // live: new runs appear without refresh
    return () => { alive = false; clearInterval(t); };
  }, [project, tick]);

  return (
    <main className="page">
      <div className="row-between">
        <h1>Runs</h1>
        <div className="controls">
          <button className="btn" onClick={recheck} disabled={checking}>{checking ? "Checking…" : "Re-check all runs"}</button>
          <label className="project">Project
            <input value={project} onChange={(e) => setProject(e.target.value.trim())} />
          </label>
        </div>
      </div>

      {err && <p className="notice bad">Can't reach the API ({err}). Start it with <code>docker compose up -d</code>.</p>}
      {runs && runs.length === 0 && (
        <p className="notice">No runs in “{project}” yet. Wrap your agent in <code>agentscope.run(...)</code> and run it.</p>
      )}

      {runs && runs.length > 0 && (
        <div className="table-wrap">
          <table className="runs">
            <thead><tr><th>Run</th><th>Started</th><th>Duration</th><th>Issues</th><th className="num">Steps</th><th className="num">Tokens</th><th className="num">Cost</th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id} onClick={() => (location.hash = `#/run/${r.id}`)} tabIndex={0}
                    onKeyDown={(e) => e.key === "Enter" && (location.hash = `#/run/${r.id}`)}>
                  <td><span className={`status ${r.status}`} />{r.name}
                    {r.errors > 0 && <span className="err-count">{r.errors} failed</span>}</td>
                  <td>{fmtWhen(r.started_at)}</td>
                  <td>{r.status === "running" ? "running…" : fmtDur(ms(r.started_at, r.ended_at))}</td>
                  <td>{r.issues > 0 ? <span className="issues">{r.issues} found</span> : <span className="clean">None</span>}</td>
                  <td className="num">{r.steps}</td>
                  <td className="num">{r.tokens.toLocaleString()}</td>
                  <td className="num">{fmtCost(r.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}
