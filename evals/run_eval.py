"""Run the test set, score every answer, compare with the last run, and (optionally) fail on regression.

  python evals/run_eval.py                       # run, print, send results to the dashboard
  python evals/run_eval.py --top-k 0             # break the retriever on purpose -> watch quality drop
  python evals/run_eval.py --mock                # no API key needed
  python evals/run_eval.py --no-server --baseline evals/baseline.json     # CI gate
  python evals/run_eval.py --no-server --save-baseline                    # accept the current score as the new bar
"""
import argparse, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import agentscope
from agent import answer

ABSTAIN = re.compile(r"not (specified|mentioned|stated|provided|addressed|defined|included|contained|available)|"
                     r"(does|do|did) not (specify|mention|state|say|include|contain|provide|address|define)|"
                     r"(doesn't|don't|didn't) (specify|mention|state|say|include|contain|provide|address|define)|"
                     r"no (mention|information|details?|reference)|cannot (find|determine)|can't (find|determine)|unable to (find|determine)|"
                     r"i don't know|i do not know", re.I)

def norm(t): return re.sub(r"\s+", " ", t.lower().replace(",", "").replace("*", ""))

def score(case, ans):
    a = norm(ans)
    forbidden = [f for f in case.get("forbid", []) if norm(f) in a]
    if case.get("abstain"):
        ok = bool(ABSTAIN.search(a))
        missing = [] if ok else ["(should say the contract does not specify this)"]
    else:
        missing = [e for e in case["expect"] if not any(norm(alt) in a for alt in e.split("|"))]
        ok = not missing
    s = 0.0 if forbidden else (1.0 if ok else (1 - len(missing) / len(case["expect"]) if not case.get("abstain") else 0.0))
    return round(s, 3), (ok and not forbidden), missing, forbidden

def git_sha():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:
        return None

def post(url, body, key):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **({"X-API-Key": key} if key else {})})
    return json.load(urllib.request.urlopen(req, timeout=15))

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="groq/openai/gpt-oss-20b")
    p.add_argument("--top-k", type=int, default=2)
    p.add_argument("--mock", action="store_true", help="offline agent, no API key")
    p.add_argument("--label", default=None)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--project", default="doc-analyst-evals")
    p.add_argument("--server", default=os.getenv("AGENTSCOPE_ENDPOINT", "http://localhost:8000"))
    p.add_argument("--api-key", default=os.getenv("AGENTSCOPE_API_KEY"))
    p.add_argument("--no-server", action="store_true")
    p.add_argument("--baseline", default=None, help="fail if pass rate falls below this baseline.json")
    p.add_argument("--max-drop", type=float, default=0.05)
    p.add_argument("--save-baseline", action="store_true")
    a = p.parse_args()

    cases = json.loads((HERE / "dataset.json").read_text(encoding="utf-8"))
    if a.limit: cases = cases[:a.limit]
    sha = git_sha()
    label = a.label or sha or "manual"
    if not a.no_server:
        agentscope.init(project=a.project, endpoint=a.server, api_key=a.api_key)
        if not a.mock: agentscope.instrument_litellm()  # every eval question becomes a full trace

    results = []
    print(f"\nEval '{label}'  model={'mock' if a.mock else a.model}  top_k={a.top_k}  cases={len(cases)}\n")
    for c in cases:
        t0, trace_id, out, err = time.perf_counter(), None, {"answer": "", "cost": 0.0, "tokens": 0}, None
        with agentscope.run(f"eval:{label}:{c['id']}", case=c["id"]) as r:
            trace_id = r.id
            try:
                out = answer(c["question"], model=a.model, top_k=a.top_k, mock=a.mock)
            except Exception as e:
                err = repr(e)[:300]
        ms = int((time.perf_counter() - t0) * 1000)
        s, ok, missing, forb = score(c, out["answer"] if not err else "")
        results.append({"case_id": c["id"], "question": c["question"], "answer": out["answer"] if not err else f"[error] {err}",
                        "score": s, "passed": ok, "missing": missing, "forbidden_hit": forb,
                        "latency_ms": ms, "cost_usd": out["cost"], "trace_run_id": trace_id})
        print(f"  {'PASS' if ok else 'FAIL'}  {c['id']:<20} {ms:>6} ms" + (f"   missing: {missing}" if missing else "") + (f"   forbidden: {forb}" if forb else ""))

    n, passed = len(results), sum(r["passed"] for r in results)
    rate = passed / n if n else 0
    print(f"\nPass rate: {passed}/{n} = {rate:.1%}   cost: ${sum(r['cost_usd'] for r in results):.6f}")

    if not a.no_server:
        agentscope.flush()
        try:
            res = post(a.server + "/v1/evals", {"project": a.project, "label": label, "git_sha": sha, "model": "mock" if a.mock else a.model,
                       "config": {"top_k": a.top_k, "cases": n}, "results": results}, a.api_key)
            print(f"Sent to dashboard (eval #{res['id']}): {a.server.replace(':8000', ':5173')}/#/quality/{res['id']}  (on a deployed server: {a.server}/#/quality/{res['id']})")
        except Exception as e:
            print(f"(couldn't reach the server: {e})")

    base = Path(a.baseline) if a.baseline else None
    if a.save_baseline:
        (HERE / "baseline.json").write_text(json.dumps({"pass_rate": rate, "model": a.model, "top_k": a.top_k, "git_sha": sha,
                                            "cases": {r["case_id"]: r["passed"] for r in results}}, indent=2), encoding="utf-8")
        print("Saved evals/baseline.json. Commit it to make this the new quality bar.")
    if base and base.exists():
        b = json.loads(base.read_text(encoding="utf-8"))
        regressed = [k for k, v in b["cases"].items() if v and not next((r["passed"] for r in results if r["case_id"] == k), True)]
        print(f"Baseline: {b['pass_rate']:.1%}  ->  now {rate:.1%}")
        if regressed: print("Regressed cases:", ", ".join(regressed))
        if rate < b["pass_rate"] - a.max_drop:
            print(f"\nQUALITY GATE FAILED: pass rate dropped more than {a.max_drop:.0%}.")
            sys.exit(1)
        print("Quality gate passed.")
    elif base:
        print(f"(no baseline at {base}; run with --save-baseline first)")

if __name__ == "__main__":
    main()
