import { useEffect, useMemo, useState } from "react";
import { getRun, RunDetail, Span, fmtCost, fmtDur, ms } from "./api";

const text = (v: any) => (v == null ? "" : typeof v === "string" ? v : JSON.stringify(v, null, 2));

export default function RunView({ id }: { id: string }) {
  const [data, setData] = useState<RunDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(null);

  useEffect(() => { getRun(id).then(setData).catch((e) => setErr(String(e))); }, [id]);

  const layout = useMemo(() => {
    if (!data) return null;
    const t0 = new Date(data.run.started_at).getTime();
    const ends = data.spans.map((s) => new Date(s.ended_at ?? s.started_at).getTime());
    const total = Math.max(1, ...ends.map((e) => e - t0), ms(data.run.started_at, data.run.ended_at));
    return { t0, total };
  }, [data]);

  if (err) return <main className="page"><p className="notice bad">Couldn't load this run ({err}).</p></main>;
  if (!data || !layout) return <main className="page"><p className="notice">Loading run…</p></main>;

  const { run, spans } = data;
  const selected = spans.find((s) => s.id === sel) ?? null;
  const llmCalls = spans.filter((s) => s.kind === "llm").length;

  return (
    <main className="page">
      <a href="#/" className="back">All runs</a>
      <div className="run-head">
        <h1><span className={`status ${run.status}`} />{run.name}</h1>
        <dl className="stats">
          <div><dt>Duration</dt><dd>{fmtDur(layout.total)}</dd></div>
          <div><dt>LLM calls</dt><dd>{llmCalls}</dd></div>
          <div><dt>Tool calls</dt><dd>{spans.length - llmCalls}</dd></div>
          <div><dt>Tokens</dt><dd>{run.tokens.toLocaleString()}</dd></div>
          <div><dt>Cost</dt><dd>{fmtCost(run.cost_usd)}</dd></div>
        </dl>
        {typeof run.metadata?.error === "string" && <p className="notice bad">{run.metadata.error}</p>}
      </div>

      <div className={`run-body ${selected ? "with-panel" : ""}`}>
        <section className="tape" aria-label="Timeline">
          {spans.length === 0 && <p className="notice">No steps were recorded for this run.</p>}
          {spans.map((s, i) => {
            const start = new Date(s.started_at).getTime() - layout.t0;
            const dur = ms(s.started_at, s.ended_at);
            return (
              <button key={s.id} className={`step ${s.kind} ${s.status} ${sel === s.id ? "on" : ""}`}
                      onClick={() => setSel(sel === s.id ? null : s.id)}>
                <span className="idx">{i + 1}</span>
                <span className="label"><span className="kind">{s.kind}</span>{s.name}</span>
                <span className="track">
                  <span className="bar" style={{ left: `${(start / layout.total) * 100}%`,
                    width: `${Math.max(0.6, (dur / layout.total) * 100)}%` }} />
                </span>
                <span className="dur">{fmtDur(dur)}</span>
              </button>
            );
          })}
        </section>
        {selected && <Detail s={selected} onClose={() => setSel(null)} />}
      </div>
    </main>
  );
}

function Detail({ s, onClose }: { s: Span; onClose: () => void }) {
  const msgs: any[] = Array.isArray(s.input?.messages) ? s.input.messages : [];
  const out = s.output;
  return (
    <aside className="panel">
      <div className="row-between">
        <h2>{s.name}</h2>
        <button className="close" onClick={onClose} aria-label="Close step details">Close</button>
      </div>
      <dl className="stats small">
        <div><dt>Duration</dt><dd>{fmtDur(ms(s.started_at, s.ended_at))}</dd></div>
        {s.kind === "llm" && <>
          <div><dt>Tokens in / out</dt><dd>{s.prompt_tokens ?? "–"} / {s.completion_tokens ?? "–"}</dd></div>
          <div><dt>Cost</dt><dd>{fmtCost(s.cost_usd)}</dd></div>
        </>}
      </dl>
      {s.error && <pre className="block bad">{s.error}</pre>}

      {s.kind === "llm" ? <>
        <h3>Prompt ({msgs.length} messages)</h3>
        {msgs.map((m, i) => (
          <div key={i} className="msg"><span className="role">{m.role}</span><pre className="block">{text(m.content)}</pre></div>
        ))}
        {s.input?._truncated && <pre className="block">{s.input.preview}</pre>}
        <h3>Response</h3>
        <pre className="block">{text(out?.content) || "(no text)"}</pre>
        {out?.tool_calls?.length > 0 && <><h3>Tool calls requested</h3><pre className="block">{text(out.tool_calls)}</pre></>}
        <details><summary>Parameters sent</summary><pre className="block">{text(s.attributes?.optional_params)}</pre></details>
        <details><summary>Raw provider request</summary><pre className="block">{text(s.raw_request) || "(not captured)"}</pre></details>
      </> : <>
        <h3>Input</h3><pre className="block">{text(s.input)}</pre>
        <h3>Output</h3><pre className="block">{text(out)}</pre>
      </>}
    </aside>
  );
}
