"""A deliberately broken agent: loops, repeats a tool, hits a tool error and hallucinates.
No API key needed (LiteLLM mock responses). Every problem should show up as a finding."""
import litellm, agentscope

agentscope.init(project="doc-analyst")
agentscope.instrument_litellm()
MODEL = "groq/openai/gpt-oss-20b"

@agentscope.observe(kind="tool")
def search_contract(topic: str) -> str:
    return "Clause 7: Either party may terminate with 30 days written notice."

@agentscope.observe(kind="tool")
def fetch_invoice(invoice_id: str) -> str:
    raise TimeoutError("invoice service timed out after 10s")

with agentscope.run("broken-agent-demo"):
    for _ in range(4):  # stuck: same search, same reply, again and again
        search_contract("termination")
        litellm.completion(model=MODEL, messages=[{"role": "user", "content": "What is the notice period?"}],
                           mock_response="I should search the contract again to be sure.")
    try:
        fetch_invoice("INV-42")
    except TimeoutError:
        pass
    litellm.completion(model=MODEL,
                       messages=[{"role": "user", "content": "Context: Clause 7: 30 days notice. What is the notice period and the penalty?"}],
                       mock_response="The notice period is 90 days and the early-termination penalty is $5,000.")

agentscope.flush()
print("Done. Open the dashboard and click the newest run: broken-agent-demo")
