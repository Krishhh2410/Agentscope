"""Non-blocking batched exporter. Golden rule: the SDK must NEVER slow down or crash the agent."""
import atexit, json, logging, os, queue, re, threading, time, urllib.request

log = logging.getLogger("agentscope")

_SECRETS = [
    (re.compile(r"\b(sk|gsk|pk|rk)[-_][A-Za-z0-9_\-]{16,}"), "[REDACTED_KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "[REDACTED_EMAIL]"),
]

def _safe(o):
    for attr in ("model_dump", "dict"):
        fn = getattr(o, attr, None)
        if callable(fn):
            try: return fn()
            except Exception: pass
    return repr(o)

class _NoOp:
    project = "default"
    def emit(self, kind, payload): pass
    def flush(self, timeout=3.0): pass

class Exporter:
    def __init__(self, endpoint, project, api_key=None, batch_size=50,
                 flush_interval=1.0, redact=True, max_queue=10_000):
        self.url = endpoint.rstrip("/") + "/v1/ingest"
        self.project, self.api_key = project, api_key
        self.batch_size, self.flush_interval, self.redact = batch_size, flush_interval, redact
        self.q = queue.Queue(maxsize=max_queue)
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, name="agentscope-exporter", daemon=True)
        self._t.start()
        atexit.register(self.flush)

    def emit(self, kind, payload):
        try: self.q.put_nowait((kind, payload))
        except queue.Full: log.warning("agentscope queue full; dropping %s", kind)

    def _drain(self, max_items):
        items = []
        try:
            while len(items) < max_items: items.append(self.q.get_nowait())
        except queue.Empty: pass
        return items

    def _loop(self):
        while not self._stop.is_set():
            time.sleep(self.flush_interval)
            self._send(self._drain(self.batch_size))

    def _send(self, items):
        if not items: return
        body = {"project": self.project, "runs": [], "spans": []}
        for kind, p in items: body["runs" if kind == "run" else "spans"].append(p)
        try:
            data = json.dumps(body, default=_safe)
            if self.redact:
                for pat, rep in _SECRETS: data = pat.sub(rep, data)
            req = urllib.request.Request(self.url, data=data.encode(), method="POST",
                                         headers={"Content-Type": "application/json",
                                                  **({"X-API-Key": self.api_key} if self.api_key else {})})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception as e:
            log.debug("agentscope export failed: %s", e)

    def flush(self, timeout=3.0):
        deadline = time.time() + timeout
        while not self.q.empty() and time.time() < deadline:
            self._send(self._drain(self.batch_size))

_exporter = _NoOp()

def init(project="default", endpoint=None, api_key=None, **kw):
    """endpoint / api_key fall back to AGENTSCOPE_ENDPOINT / AGENTSCOPE_API_KEY."""
    global _exporter
    endpoint = endpoint or os.getenv("AGENTSCOPE_ENDPOINT") or "http://localhost:8000"
    api_key = api_key or os.getenv("AGENTSCOPE_API_KEY")
    _exporter = Exporter(endpoint, project, api_key, **kw)
    return _exporter

def get_exporter(): return _exporter
def flush(timeout=3.0): _exporter.flush(timeout)
