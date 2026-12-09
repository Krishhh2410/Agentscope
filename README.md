# AgentScope — a flight recorder for AI agents

Self-hosted tracing + failure detection + replay for LLM agents. Two lines to instrument CrewAI (or anything using LiteLLM).

## Quickstart
```bash
docker compose up -d                 # Postgres + Redis + API on :8000
pip install -e "sdk[litellm]"
python examples/smoke_test.py        # no API key needed
curl "localhost:8000/v1/runs?project=demo"
```

## Instrument your agent
```python
import agentscope
agentscope.init(project="doc-analyst")
agentscope.instrument_litellm()

with agentscope.run("analyze-document"):
    crew.kickoff()
```
Wrap custom tools with `@agentscope.observe(kind="tool")`.

## What's captured per LLM call
prompt, response, tool calls requested, tokens, cost, latency, errors, `optional_params`, and the **raw provider payload**
(this is what exposes bugs like CrewAI sending `cache_breakpoint` to Groq).

## Design principles
- SDK never blocks or crashes your agent (background batched exporter, bounded queue, swallowed errors)
- Secrets/emails redacted before leaving the process
- Large payloads truncated at 32 KB/field


## Screenshots

### Runs, with problems flagged automatically
![Runs](docs/runs.png)

### Failure detection on a deliberately broken agent
![Problems](docs/problems.png)

### Replay a step with a different model or prompt
![Replay](docs/replay.png)

### Quality tracking: score every code change
![Quality](docs/quality.png)
![Quality detail](docs/quality-detail.png)