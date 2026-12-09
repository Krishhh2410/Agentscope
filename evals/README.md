# Quality tracking

`dataset.json` is the test set (13 questions with the facts a correct answer must contain, wrong facts it must not, and
"abstain" cases where the right answer is "the contract doesn't say"). `agent.py` is the agent under test.
Swap `answer()` for your CrewAI crew to track that instead.

```bash
python evals/run_eval.py                 # score the agent, send results to the dashboard (Quality tab)
python evals/run_eval.py --top-k 0       # break retrieval on purpose and watch the score fall
python evals/run_eval.py --mock          # offline, no API key
python evals/run_eval.py --no-server --save-baseline   # accept this score as the bar (commit baseline.json)
```
CI (`.github/workflows/eval.yml`) re-runs the set on every pull request and fails if the pass rate drops
more than 5 points below `baseline.json`. Add `GROQ_API_KEY` under Settings > Secrets and variables > Actions.
Every question is traced, so any failed case links to its full step-by-step trace.
