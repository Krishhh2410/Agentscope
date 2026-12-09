import { useEffect, useMemo, useState } from "react";
import { getRun, replaySpan, Finding, Replay, RunDetail, Span, fmtCost, fmtDur, ms } from "./api";

const text = (v: any) => (v == null ? "" : typeof v === "string" ? v : JSON.stringify(v, null, 2));
const rank = { error: 0, warning: 1, info: 2 } as const;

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
    const bySpan: Record<string, Finding[]> = {};
    for (const f of data.findings) if (f.span_id) (bySpan[f.span_id] ??= []).push(f);
    return { t0, total, bySpan };
  }, [data]);

  if (err) return <main className="page"><p className="notice bad">Couldn't load this run ({err}).</p></main>;
  if (!data || !layout) return <main className="page"><p className="notice">Loading run…</p></main>;

  const { run, spans, findings } = data;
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

      {findings.length > 0 && (
        <section className="findings" aria-label="Detected problems">
          <h2>{findings.length} problem{findings.length > 1 ? "s" : ""} detected</h2>
          <ul>
            {findings.map((f) => (
              <li key={f.id} className={f.severity}>
                <span className="sev">{f.severity}</span>
                <span className="msg">{f.message}</span>
                {f.span_id && <button className="link" onClick={() => setSel(f.span_id)}>Show step</button>}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className={`run-body ${selected ? "with-panel" : ""}`}>
        <section className="tape" aria-label="Timeline">
          {spans.length === 0 && <p className="notice">No steps were recorded for this run.</p>}
          {spans.map((s, i) => {
            const start = new Date(s.started_at).getTime() - layout.t0;
            const dur = ms(s.started_at, s.ended_at);
            const fs = layout.bySpan[s.id] ?? [];
            const worst = fs.sort((a, b) => rank[a.severity] - rank[b.severity])[0];
            return (
              <button key={s.id} className={`step ${s.kind} ${s.status} ${sel === s.id ? "on" : ""}`}
                      onClick={() => setSel(sel === s.id ? null : s.id)}>
                <span className="idx">{i + 1}</span>
                <span className="label">
                  {worst && <span className={`flag ${worst.severity}`} title={worst.message}>!</span>}
                  <span className="kind">{s.kind}</span>{s.name}
                </span>
                <span className="track">
                  <span className="bar" style={{ left: `${(start / layout.total) * 100}%`,
                    width: `${Math.max(0.6, (dur / layout.total) * 100)}%` }} />
                </span>
                <span className="dur">{fmtDur(dur)}</span>
              </button>
            );
          })}
        </section>
        {selected && <Detail s={selected} findings={layout.bySpan[selected.id] ?? []} onClose={() => setSel(null)} />}
      </div>
    </main>
  );
}

function Detail({ s, findings, onClose }: { s: Span; findings: Finding[]; onClose: () => void }) {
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
      {findings.map((f) => <p key={f.id} className={`notice ${f.severity === "error" ? "bad" : "warn"}`}>{f.message}</p>)}
      {s.error && <pre className="block bad">{s.error}</pre>}

      {s.kind === "llm" ? <>
        <ReplayBox key={s.id} s={s} msgs={msgs} />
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

function ReplayBox({ s, msgs }: { s: Span; msgs: any[] }) {
  const provider = s.attributes?.provider;
  const original = provider && s.model && !s.model.startsWith(provider + "/") ? `${provider}/${s.model}` : s.model ?? "";
  const last = msgs[msgs.length - 1];
  const [open, setOpen] = useState(false);
  const [model, setModel] = useState(original);
  const [prompt, setPrompt] = useState(text(last?.content));
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<Replay | null>(null);
  const [err, setErr] = useState<string | null>(null);

  if (!msgs.length) return null;
  if (!open) return <button className="btn replay-open" onClick={() => setOpen(true)}>Replay this step</button>;

  const run = () => {
    setBusy(true); setErr(null);
    const messages = [...msgs.slice(0, -1), { ...last, content: prompt }];
    replaySpan(s.id, { model, messages }).then(setRes).catch((e) => setErr(String(e.message ?? e))).finally(() => setBusy(false));
  };

  return (
    <section className="replay">
      <h3>Replay with changes</h3>
      <label>Model<input value={model} onChange={(e) => setModel(e.target.value)} /></label>
      <label>Last message ({last?.role})<textarea rows={5} value={prompt} onChange={(e) => setPrompt(e.target.value)} /></label>
      <button className="btn primary" onClick={run} disabled={busy}>{busy ? "Running…" : "Run replay"}</button>
      {err && <p className="notice bad">{err}</p>}
      {res && (
        <div className="compare">
          <div>
            <h4>Original</h4>
            <p className="meta">{original} · {s.prompt_tokens ?? "–"}/{s.completion_tokens ?? "–"} tok · {fmtCost(s.cost_usd)} · {fmtDur(ms(s.started_at, s.ended_at))}</p>
            <pre className="block">{text(s.output?.content) || text(s.output?.tool_calls) || "(no text)"}</pre>
          </div>
          <div>
            <h4>Replay</h4>
            <p className="meta">{res.model} · {res.prompt_tokens ?? "–"}/{res.completion_tokens ?? "–"} tok · {fmtCost(res.cost_usd)} · {fmtDur(res.latency_ms)}</p>
            {res.error ? <pre className="block bad">{res.error}</pre>
              : <pre className="block">{text(res.output?.content) || text(res.output?.tool_calls) || "(no text)"}</pre>}
          </div>
        </div>
      )}
    </section>
  );
}
