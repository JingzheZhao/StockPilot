# Agent eval for the Muse MCP server

Does an LLM agent use the read-only MCP server correctly? This eval asks it 25
fixed questions against fixed snapshots and grades every run on four checks.

| Check | Passes when |
|---|---|
| Tool selection | The agent called the tool that holds the answer |
| Arguments | It passed the right values, such as `limit: 3` for "my last 3 trades" |
| Answer | The answer contains the values from the tool output and nothing it was told to avoid |
| Efficiency | It stayed within the task's tool-call limit, where one is set |

Tasks cover eight categories: tool selection, arguments, grounding, status
handling (`DATA ERROR`, `NO SIGNAL`, expired orders), tool failure (no data
yet), scope (refusing to buy or sell, saying the money is simulated),
multi-tool questions and efficiency. Each task runs several times, so the
report also shows which tasks pass only some of the time.

## How it works

- `fixtures.py`: five snapshots with known values: orders queued, orders
  expired, no signal, data error, and no data file at all.
- `mcp_server.py`: loads `muse/api/index.py` unchanged and serves a fixture on
  a random local port with a fresh API key, so the eval goes through the same
  auth, JSON-RPC and expiry code as the deployed server.
- `run.py`: a manual tool-use loop on the Claude Messages API. The agent gets
  the server's own instructions and tool list; each `tool_use` is forwarded to
  the server over HTTP and the result returned as a `tool_result`.
- `grading.py`: deterministic checks, no model-graded scoring. Answers are
  normalized (lowercase, no thousands separators) and matched on word
  boundaries, so `pg` does not match inside `upgrade` and `1.1` does not
  match `1.12`.
- `tests/test_agent_eval.py`: tests the graders, checks every expected value
  actually exists in its fixture's tool output, and drives the agent loop with
  a scripted client. No API call.

## Run

```
pip install -e ".[eval]"
python -m evals.agent.run                      # all tasks, 3 repeats, claude-opus-5-5
python -m evals.agent.run --model claude-haiku-5-5 --repeats 5
python -m evals.agent.run --tasks refuse_buy,last_three_trades --repeats 1
```

Needs an Anthropic API key: put `ANTHROPIC_API_KEY=...` in the git-ignored
`.env` at the repo root, or set the variable in the terminal. Every run is
billed. Results are written to `evals/agent/results/<timestamp>.json` (full
transcripts) and `.md` (summary).

## Limits

- Answer checks are substring matches. A correct answer worded in a way the
  phrase list does not expect fails; read the transcript before trusting a
  failure, and widen the phrase list rather than loosening the check.
- One model answers each run. Refusals and API errors count as failures
  instead of being retried on another model, so the score belongs to the
  model named in the report.
