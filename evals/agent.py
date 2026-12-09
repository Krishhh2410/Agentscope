"""The agent under test. Swap `answer()` for your real CrewAI crew when you want to track *that*.
Everything the eval runner needs is: answer(question, ...) -> {"answer": str, "cost": float, "tokens": int}"""
import math, re
from pathlib import Path
import agentscope

CLAUSES = [c.strip() for c in (Path(__file__).parent / "contract.txt").read_text(encoding="utf-8").splitlines() if c.strip()]
STOP = set("the a an and or of to in on for with is are was were be by at as it this that from how what which who when "
           "does do did can many much long if i my me after before then than their there".split())

def _stem(w):
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    return w[:5]
def _words(t): return {_stem(w) for w in re.findall(r"[a-z0-9%.]+", t.lower()) if w not in STOP and len(w) > 1}

_DF = {}
for _c in CLAUSES:
    for _w in _words(_c): _DF[_w] = _DF.get(_w, 0) + 1
def _idf(w): return math.log(1 + len(CLAUSES) / _DF[w]) if w in _DF else 0.0

@agentscope.observe(kind="tool", name="retrieve")
def retrieve(question: str, top_k: int):
    """Stemmed, IDF-weighted keyword retrieval. Returns [(score, clause)], best first, weak runners-up dropped."""
    q = _words(question)
    scored = sorted(((sum(_idf(w) for w in q & _words(c)), c) for c in CLAUSES), reverse=True)[:top_k]
    return [(s, c) for s, c in scored if s > 0 and s >= 0.5 * scored[0][0]]

def answer(question: str, *, model: str = "groq/openai/gpt-oss-20b", top_k: int = 2, mock: bool = False) -> dict:
    hits = retrieve(question, top_k)
    if mock:  # offline stand-in: quote the best clause, abstain when evidence is thin
        if not hits or hits[0][0] < 2.0:
            return {"answer": "The contract does not specify this.", "cost": 0.0, "tokens": 0}
        return {"answer": " ".join(c for _, c in hits), "cost": 0.0, "tokens": 0}

    import litellm
    context = "\n".join(c for _, c in hits) or "(no excerpts found)"
    resp = litellm.completion(
        model=model, temperature=0,
        messages=[
            {"role": "system", "content": "Answer ONLY from the contract excerpts below. Be concise. "
                                          "If the excerpts do not contain the answer, say the contract does not specify it.\n\n" + context},
            {"role": "user", "content": question},
        ])
    usage = resp.usage
    try:
        a, b = litellm.cost_per_token(model=model, prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens)
        cost = a + b
    except Exception:
        cost = 0.0
    return {"answer": resp.choices[0].message.content or "", "cost": cost, "tokens": usage.total_tokens}
