"""Failure detectors. Each one is a pure function: (run, spans, ctx) -> list of findings.
They are idempotent, so a run can be re-analyzed any time (e.g. when late spans arrive)."""
import json, re, statistics
from collections import Counter, defaultdict

STOP = set("the a an and or of to in on for with is are was were be by at as it this that from your you i we our "
           "their there here not no yes can may will would should could has have had do does did so if then than "
           "any all each per final answer thought".split())

def F(detector, severity, message, span_id=None):
    return {"detector": detector, "severity": severity, "message": message, "span_id": span_id}

def _key(v): return json.dumps(v, sort_keys=True, default=str)
def _text(v): return v if isinstance(v, str) else _key(v)
def _dur(s):
    return (s["ended_at"] - s["started_at"]).total_seconds() if s["ended_at"] and s["started_at"] else 0.0
def _words(t): return [w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2 and w not in STOP]
def _nums(t): return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}
def _out(s): return s["output"] if isinstance(s["output"], dict) else {}

def repeated_tool_calls(run, spans, ctx):
    tools = [s for s in spans if s["kind"] == "tool"]
    groups = defaultdict(list)
    for s in tools:
        groups[(s["name"], _key(s["input"]))].append(s)
    found = [F("repeated_tool_call", "warning",
               f"{name} was called {len(ss)} times with the same input. The agent re-did work it already had.",
               ss[1]["id"]) for (name, _), ss in groups.items() if len(ss) >= 2]
    flagged = {f["message"].split(" ")[0] for f in found}
    for name, n in Counter(s["name"] for s in tools).items():
        if n >= 4 and name not in flagged:
            found.append(F("tool_overuse", "info", f"{name} was called {n} times in one run."))
    return found

def llm_loop(run, spans, ctx):
    seen, first = Counter(), {}
    for s in spans:
        o = _out(s)
        if s["kind"] != "llm" or not (o.get("content") or o.get("tool_calls")):
            continue
        k = _key({"c": o.get("content"), "t": [ (tc.get("function") or {}) for tc in o.get("tool_calls") or [] ]})
        seen[k] += 1
        first.setdefault(k, s["id"])
    return [F("loop", "error", f"The model gave the same response {n} times. The agent is likely stuck in a loop.",
              first[k]) for k, n in seen.items() if n >= 3]

def step_errors(run, spans, ctx):
    found = [F("step_error", "error", f"{s['kind'].upper()} step {s['name']} failed: {(s['error'] or '')[:220]}",
               s["id"]) for s in spans if s["status"] == "error"]
    if run["status"] == "error" and not found:
        err = str((run["metadata"] or {}).get("error", ""))[:220]
        found.append(F("run_error", "error", f"The run crashed before any step was recorded: {err}"))
    return found

def cost_spike(run, spans, ctx):
    hist = [c for c in ctx["history_costs"] if c > 0]
    cost = sum(float(s["cost_usd"] or 0) for s in spans)
    if len(hist) >= 5 and cost > 3 * statistics.median(hist):
        m = statistics.median(hist)
        return [F("cost_spike", "warning",
                  f"This run cost ${cost:.6f}, {cost / m:.1f}x the usual ${m:.6f} for {run['name']}.")]
    return []

def heavy_steps(run, spans, ctx):
    found = []
    for s in spans:
        if s["kind"] != "llm":
            continue
        if (s["prompt_tokens"] or 0) > 8000:
            found.append(F("large_prompt", "info", f"Prompt of {s['prompt_tokens']:,} tokens. Context may be bloated.", s["id"]))
        if _dur(s) > 15:
            found.append(F("slow_step", "info", f"LLM call took {_dur(s):.1f} s.", s["id"]))
    return found

def ungrounded_answer(run, spans, ctx):
    """Heuristic grounding check: is the final answer supported by what the agent actually retrieved?"""
    llms = [s for s in spans if s["kind"] == "llm" and _out(s).get("content")]
    tool_txt = " ".join(_text(s["output"]) for s in spans if s["kind"] == "tool" and s["status"] == "ok")
    if not llms or not tool_txt.strip():
        return []
    final = llms[-1]
    msgs = (final["input"] or {}).get("messages") or []
    source = tool_txt + " " + " ".join(_text(m.get("content")) for m in msgs if isinstance(m, dict) and m.get("role") in ("user", "tool"))
    src_words, src_nums = set(_words(source)), _nums(source)
    answer = final["output"]["content"]
    missing_nums = sorted(_nums(answer) - src_nums)
    claims = [c for c in re.split(r"(?<=[.!?])\s+|\n+", answer) if len(_words(c)) >= 4]
    weak = [c for c in claims if sum(w in src_words for w in _words(c)) / len(_words(c)) < 0.5]
    if missing_nums or (claims and len(weak) / len(claims) > 0.5):
        why = f"numbers not found in any retrieved source: {', '.join(missing_nums)}" if missing_nums \
            else f"{len(weak)} of {len(claims)} statements have little overlap with retrieved text"
        return [F("ungrounded_answer", "warning", f"Final answer may not be supported by the retrieved context ({why}).", final["id"])]
    return []

DETECTORS = [step_errors, llm_loop, repeated_tool_calls, ungrounded_answer, cost_spike, heavy_steps]

def run_detectors(run, spans, ctx):
    findings = []
    for d in DETECTORS:
        try:
            findings += d(run, spans, ctx)
        except Exception as e:  # a buggy detector must never break ingest
            findings.append(F("detector_crash", "info", f"{d.__name__} failed: {e!r}"))
    return findings
