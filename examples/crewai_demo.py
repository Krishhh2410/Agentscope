import agentscope
agentscope.init(project="doc-analyst")
agentscope.instrument_litellm()

from crewai import Agent, Task, Crew, LLM
from crewai.tools import tool

DOCS = {
    "termination": "Clause 7: Either party may terminate with 30 days written notice.",
    "liability": "Clause 9: Liability is capped at fees paid in the last 12 months.",
}

@tool("search_contract")
@agentscope.observe(kind="tool")
def search_contract(topic: str) -> str:
    """Search the contract for a topic like 'termination' or 'liability'."""
    return DOCS.get(topic.lower(), "No clause found.")

llm = LLM(model="groq/openai/gpt-oss-20b", temperature=0)

analyst = Agent(role="Contract Analyst", goal="Answer using the contract only",
                backstory="You read contracts carefully.", tools=[search_contract], llm=llm)
task = Task(description="What is the termination notice period and the liability cap?",
            expected_output="Two short bullet points.", agent=analyst)

with agentscope.run("contract-qa-crew"):
    result = Crew(agents=[analyst], tasks=[task]).kickoff()

print(result)
agentscope.flush()