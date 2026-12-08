"""LiteLLM hook. CrewAI routes every LLM call through LiteLLM, so this captures CrewAI for free.
Key feature: captures `optional_params` + the RAW provider payload -> bugs like CrewAI+Groq
`cache_breakpoint` (a param the provider rejects) are visible in one click."""
import threading, time
from ..tracer import current_run, current_span_id, record_span

_pending, _seen, _lock = {}, set(), threading.Lock()

def _ts(t):
    return t.timestamp() if hasattr(t, "timestamp") else (t or time.time())

def _record(kwargs, resp, start, end, exc=None):
    cid = kwargs.get("litellm_call_id")
    with _lock:
        if cid in _seen: return          # sync+async handlers can both fire
        if cid: _seen.add(cid)
        ctx = _pending.pop(cid, None)
    run, parent = (ctx or (current_run(), current_span_id()))[:2]
    usage = getattr(resp, "usage", None)
    out, cost = None, kwargs.get("response_cost")
    if resp is not None:
        try:
            msg = resp.choices[0].message
            out = {"content": msg.content,
                   "tool_calls": [tc.model_dump() for tc in (msg.tool_calls or [])],
                   "finish_reason": resp.choices[0].finish_reason}
        except Exception: out = resp
        if cost is None:
            try:
                import litellm; cost = litellm.completion_cost(completion_response=resp)
            except Exception: cost = None
    extra = kwargs.get("additional_args") or {}
    record_span("llm", kwargs.get("model", "llm"), _ts(start), _ts(end),
                run_id=run.id if run else None, parent_id=parent,
                status="error" if exc else "ok",
                input={"messages": kwargs.get("messages")}, output=out,
                error=repr(exc) if exc else None,
                model=kwargs.get("model"),
                prompt_tokens=getattr(usage, "prompt_tokens", None),
                completion_tokens=getattr(usage, "completion_tokens", None),
                cost_usd=cost,
                raw_request=extra.get("complete_input_dict"),
                attributes={"optional_params": kwargs.get("optional_params"),
                            "provider": (kwargs.get("litellm_params") or {}).get("custom_llm_provider")})

def instrument_litellm():
    import litellm
    from litellm.integrations.custom_logger import CustomLogger

    class AgentScopeLogger(CustomLogger):
        def log_pre_api_call(self, model, messages, kwargs):
            cid = kwargs.get("litellm_call_id")
            if cid:
                with _lock: _pending[cid] = (current_run(), current_span_id())
        def log_success_event(self, kwargs, response_obj, start_time, end_time): _record(kwargs, response_obj, start_time, end_time)
        def log_failure_event(self, kwargs, response_obj, start_time, end_time): _record(kwargs, None, start_time, end_time, kwargs.get("exception") or "LLM call failed")
        async def async_log_success_event(self, kwargs, response_obj, start_time, end_time): _record(kwargs, response_obj, start_time, end_time)
        async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time): _record(kwargs, None, start_time, end_time, kwargs.get("exception") or "LLM call failed")

    logger = AgentScopeLogger()

    def _ensure():
        if litellm.callbacks is None:
            litellm.callbacks = []
        if not any(type(cb).__name__ == "AgentScopeLogger" for cb in litellm.callbacks):
            litellm.callbacks.append(logger)

    _ensure()
    # CrewAI resets litellm.callbacks before each call -> re-attach just before every call
    if not getattr(litellm, "_agentscope_patched", False):
        orig_c, orig_ac = litellm.completion, litellm.acompletion

        def completion(*a, **k):
            _ensure()
            return orig_c(*a, **k)

        async def acompletion(*a, **k):
            _ensure()
            return await orig_ac(*a, **k)

        litellm.completion, litellm.acompletion = completion, acompletion
        litellm._agentscope_patched = True