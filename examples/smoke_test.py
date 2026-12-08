"""No API key needed: uses LiteLLM's mock_response. Run after `docker compose up`."""
import litellm, agentscope

agentscope.init(project="demo")
agentscope.instrument_litellm()

@agentscope.observe(kind="tool")
def search_docs(query: str):
    return ["Clause 7: termination with 30 days notice"]

with agentscope.run("contract-qa", user="krish"):
    ctx = search_docs("termination clause")
    r = litellm.completion(model="groq/llama-3.1-8b-instant",
                           messages=[{"role": "user", "content": f"Context: {ctx}\nWhat is the notice period?"}],
                           mock_response="30 days.")
    print(r.choices[0].message.content)

agentscope.flush()
print("Open http://localhost:8000/v1/runs?project=demo")
