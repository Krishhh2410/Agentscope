import agentscope
agentscope.init(project="doc-analyst")
agentscope.instrument_litellm()

from my_project.crew import build_crew   # <- your existing CrewAI RAG crew

with agentscope.run("analyze-document", doc="contract.pdf"):
    result = build_crew().kickoff(inputs={"question": "Summarise the liability clauses"})
agentscope.flush()
