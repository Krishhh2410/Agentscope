"""AgentScope SDK.

    import agentscope
    agentscope.init(project="doc-analyst")   # line 1
    agentscope.instrument_litellm()           # line 2  (covers CrewAI, which uses LiteLLM)

    with agentscope.run("analyze-contract"):
        crew.kickoff()
"""
from .exporter import init, flush
from .tracer import run, observe, record_span, current_run
from .integrations.litellm import instrument_litellm

__all__ = ["init", "flush", "run", "observe", "record_span", "current_run", "instrument_litellm"]
