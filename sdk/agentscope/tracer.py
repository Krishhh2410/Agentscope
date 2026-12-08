import contextlib, contextvars, functools, inspect, json, time, uuid
from .exporter import get_exporter, _safe

MAX_FIELD = 32_000  # chars per input/output field
_run_var = contextvars.ContextVar("agentscope_run", default=None)
_span_var = contextvars.ContextVar("agentscope_span", default=None)
_fallback_run = [None]  # CrewAI spawns threads that lose contextvars; fall back to latest active run

def _clip(obj):
    try: s = json.dumps(obj, default=_safe)
    except Exception: s = repr(obj)
    if len(s) <= MAX_FIELD: return json.loads(s) if s[:1] in "[{\"" or s[:1].isdigit() else obj
    return {"_truncated": True, "chars": len(s), "preview": s[:MAX_FIELD]}

class Run:
    def __init__(self, name, metadata):
        self.id, self.name, self.metadata = str(uuid.uuid4()), name, metadata
        self.started_at, self.ended_at, self.status = time.time(), None, "running"
    def to_dict(self):
        return {"id": self.id, "name": self.name, "status": self.status, "metadata": self.metadata,
                "started_at": self.started_at, "ended_at": self.ended_at}

def current_run(): return _run_var.get() or _fallback_run[0]
def current_span_id(): return _span_var.get()

@contextlib.contextmanager
def run(name, **metadata):
    r = Run(name, metadata)
    tok, prev = _run_var.set(r), _fallback_run[0]
    _fallback_run[0] = r
    get_exporter().emit("run", r.to_dict())
    try:
        yield r
        r.status = "ok"
    except BaseException as e:
        r.status, r.metadata["error"] = "error", repr(e)
        raise
    finally:
        r.ended_at = time.time()
        _run_var.reset(tok); _fallback_run[0] = prev
        get_exporter().emit("run", r.to_dict())

def record_span(kind, name, started_at, ended_at, *, run_id=None, parent_id=None, span_id=None,
                status="ok", input=None, output=None, error=None, **fields):
    if run_id is None:
        r = current_run()
        if r is None:  # call outside any run -> its own one-step run
            r = Run(name, {"implicit": True}); r.status, r.ended_at = status, ended_at
            r.started_at = started_at
            get_exporter().emit("run", r.to_dict())
        run_id = r.id
    span = {"id": span_id or str(uuid.uuid4()), "run_id": run_id,
            "parent_id": parent_id if parent_id is not None else current_span_id(),
            "kind": kind, "name": name, "status": status, "started_at": started_at,
            "ended_at": ended_at, "input": _clip(input), "output": _clip(output),
            "error": error, **fields}
    get_exporter().emit("span", span)
    return span["id"]

def observe(kind="tool", name=None):
    """Decorate tools / agent steps:  @agentscope.observe(kind="tool")"""
    def deco(fn):
        label = name or fn.__name__
        def _start():
            sid = str(uuid.uuid4()); return sid, _span_var.set(sid), current_span_id(), time.time()
        def _finish(sid, parent, t0, args, kwargs, out, err):
            record_span(kind, label, t0, time.time(), span_id=sid, parent_id=parent,
                        status="error" if err else "ok",
                        input={"args": args, "kwargs": kwargs}, output=out,
                        error=repr(err) if err else None)
        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def aw(*a, **k):
                parent = current_span_id(); sid, tok, _, t0 = _start(); out = err = None
                try: out = await fn(*a, **k); return out
                except Exception as e: err = e; raise
                finally: _span_var.reset(tok); _finish(sid, parent, t0, a, k, out, err)
            return aw
        @functools.wraps(fn)
        def w(*a, **k):
            parent = current_span_id(); sid, tok, _, t0 = _start(); out = err = None
            try: out = fn(*a, **k); return out
            except Exception as e: err = e; raise
            finally: _span_var.reset(tok); _finish(sid, parent, t0, a, k, out, err)
        return w
    return deco
