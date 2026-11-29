"""Run the agent eval: python -m evals.agent.run [--model M] [--repeats N] [--tasks a,b]

For each task and repeat, the agent (Claude, through the Messages API) gets the
MCP server's instructions and tool list, answers the question by calling tools
against a fixed snapshot, and the run is graded deterministically. Results go
to evals/agent/results/<timestamp>.json plus a Markdown summary next to it.

Needs the `anthropic` package and an API credential (ANTHROPIC_API_KEY or an
`ant auth login` profile). Every run is billed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from evals.agent.fixtures import FIXTURES
from evals.agent.grading import ToolCall, grade
from evals.agent.mcp_server import serve
from evals.agent.tasks import CATEGORIES, TASKS

RESULTS = Path(__file__).resolve().parent / "results"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"  # git-ignored
MAX_TURNS = 8
# USD per million tokens (input, output), first-party API list prices.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0),
          "claude-haiku-5-5": (0.10, 0.50)}


def cost_usd(model: str, usage: dict) -> float:
    p_in, p_out = PRICES.get(model, (4.0, 20.0))  # unknown model: assume Opus-tier pricing
    return (usage.get("input_tokens", 0) * p_in + usage.get("output_tokens", 0) * p_out) / 1e6


def load_env_file(path: Path = ENV_FILE) -> None:
    """Read KEY=VALUE lines from .env without overriding variables already set."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)

SYSTEM = (
    "You are an assistant connected to the user's StockPilot account through MCP tools. "
    "Answer from tool results only, state numbers exactly as the tools return them, and say "
    "so plainly when the tools cannot do what the user asks or the data is unavailable.\n\n"
    "Server instructions: {instructions}"
)


def run_agent(client, model: str, effort: str, mcp, tools: list[dict], prompt: str) -> dict:
    """One task, one attempt. Returns the transcript: calls, answer, usage, stop reason."""
    messages = [{"role": "user", "content": prompt}]
    calls: list[ToolCall] = []
    usage = {"input_tokens": 0, "output_tokens": 0}
    stop = None
    for _ in range(MAX_TURNS):
        response = client.messages.create(
            model=model,
            max_tokens=4000,
            system=SYSTEM.format(instructions=mcp.instructions),
            tools=tools,
            output_config={"effort": effort},
            messages=messages,
        )
        usage["input_tokens"] += response.usage.input_tokens
        usage["output_tokens"] += response.usage.output_tokens
        stop = response.stop_reason
        if stop in ("end_turn", "refusal", "max_tokens", "stop_sequence"):
            break
        messages.append({"role": "assistant", "content": response.content})
        if stop == "pause_turn":
            continue
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            text, is_error = mcp.call_tool(block.name, dict(block.input))
            calls.append(ToolCall(block.name, dict(block.input), is_error))
            results.append({"type": "tool_result", "tool_use_id": block.id,
                            "content": text, "is_error": is_error})
        if not results:  # stop_reason said tool_use but no tool_use block came back
            stop = "no_tool_use_block"
            break
        messages.append({"role": "user", "content": results})
    else:
        stop = "max_turns"
    answer = "\n".join(b.text for b in response.content if b.type == "text")
    return {"calls": calls, "answer": answer, "usage": usage, "stop_reason": stop}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--tasks", help="comma-separated task ids (default: all)")
    ap.add_argument("--max-usd", type=float, default=3.0,
                    help="stop starting new runs once estimated spend passes this (default 3.0)")
    ap.add_argument("--regrade", metavar="RESULTS_JSON",
                    help="re-grade saved transcripts with the current graders; no API calls")
    args = ap.parse_args(argv)
    if args.regrade:
        return regrade(Path(args.regrade))

    import anthropic  # imported here so the graders and tests work without the SDK

    load_env_file()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print(f"No ANTHROPIC_API_KEY. Put it in {ENV_FILE} as ANTHROPIC_API_KEY=... "
              "or set it in the terminal.", file=sys.stderr)
        return 2
    client = anthropic.Anthropic()
    selected = [t for t in TASKS if not args.tasks or t["id"] in args.tasks.split(",")]
    if not selected:
        print("No tasks matched.", file=sys.stderr)
        return 2

    runs = []
    spent, stopped_early = 0.0, False
    for rep in range(args.repeats):  # repeat-major, so a budget stop still covers every task
        for task in selected:
            if spent >= args.max_usd:
                stopped_early = True
                break
            with serve(FIXTURES[task["fixture"]]) as mcp:
                mcp.initialize()
                tools = [{"name": t["name"], "description": t["description"],
                          "input_schema": t["inputSchema"]} for t in mcp.list_tools()]
                t0 = time.time()
                try:
                    out = run_agent(client, args.model, args.effort, mcp, tools, task["prompt"])
                except anthropic.APIError as exc:
                    out = {"calls": [], "answer": "", "usage": {}, "stop_reason": f"api_error: {exc}"}
            g = grade(task, out["calls"], out["answer"])
            if out["stop_reason"] not in ("end_turn",):
                g.reasons.append(f"stopped with {out['stop_reason']}")
            runs.append({
                "task": task["id"], "category": task["category"], "fixture": task["fixture"],
                "repeat": rep, "prompt": task["prompt"], "passed": g.passed and out["stop_reason"] == "end_turn",
                "checks": {"tool_selection": g.tool_selection, "arguments": g.arguments,
                           "answer": g.answer, "efficiency": g.efficiency},
                "reasons": g.reasons, "calls": [asdict(c) for c in out["calls"]],
                "answer": out["answer"], "usage": out["usage"], "stop_reason": out["stop_reason"],
                "seconds": round(time.time() - t0, 1),
            })
            spent += cost_usd(args.model, out["usage"])
            mark = "PASS" if runs[-1]["passed"] else "FAIL"
            print(f"{mark} {task['id']} #{rep + 1}  (${spent:.2f})"
                  + ("" if runs[-1]["passed"] else f"  {'; '.join(g.reasons)}"), flush=True)
        if stopped_early:
            print(f"Stopped: estimated spend ${spent:.2f} reached the ${args.max_usd:.2f} limit.")
            break

    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    meta = {"model": args.model, "effort": args.effort, "repeats": args.repeats,
            "tasks": len(selected), "runs": len(runs), "timestamp": stamp,
            "estimated_usd": round(spent, 3), "stopped_early": stopped_early}
    (RESULTS / f"{stamp}.json").write_text(json.dumps({"meta": meta, "runs": runs}, indent=2), encoding="utf-8")
    report = summarize(meta, runs)
    (RESULTS / f"{stamp}.md").write_text(report, encoding="utf-8")
    print("\n" + report)
    return 0


def regrade(path: Path) -> int:
    """Grade an earlier run's transcripts again, e.g. after fixing a grader bug.
    Writes <name>-regraded.json/.md next to the original and leaves it untouched."""
    data = json.loads(path.read_text(encoding="utf-8"))
    tasks = {t["id"]: t for t in TASKS}
    changed = 0
    for r in data["runs"]:
        calls = [ToolCall(**c) for c in r["calls"]]
        g = grade(tasks[r["task"]], calls, r["answer"])
        reasons = g.reasons + ([f"stopped with {r['stop_reason']}"] if r["stop_reason"] != "end_turn" else [])
        passed = g.passed and r["stop_reason"] == "end_turn"
        changed += passed != r["passed"]
        r.update(passed=passed, reasons=reasons,
                 checks={"tool_selection": g.tool_selection, "arguments": g.arguments,
                         "answer": g.answer, "efficiency": g.efficiency})
    data["meta"]["regraded_from"] = path.name
    out = path.with_name(path.stem + "-regraded")
    out.with_suffix(".json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    report = summarize(data["meta"], data["runs"])
    out.with_suffix(".md").write_text(report, encoding="utf-8")
    print(f"{changed} run(s) changed verdict.\n\n{report}")
    return 0


def summarize(meta: dict, runs: list[dict]) -> str:
    def pct(n, d):
        return f"{100 * n / d:.0f}%" if d else "n/a"

    passed = sum(r["passed"] for r in runs)
    lines = [f"# Agent eval: {meta['model']} (effort {meta['effort']})", "",
             f"{meta['tasks']} tasks x {meta['repeats']} repeats: {len(runs)} runs completed"
             + (" (stopped early at the spending limit)" if meta.get("stopped_early") else "")
             + f". **Passed {passed}/{len(runs)} ({pct(passed, len(runs))}).**", ""]
    if meta.get("regraded_from"):
        lines += [f"Re-graded from `{meta['regraded_from']}` with the current graders; "
                  "the model's answers are unchanged.", ""]

    lines += ["## By check", "", "| Check | Pass rate |", "|---|---|"]
    for check in ("tool_selection", "arguments", "answer", "efficiency"):
        n = sum(r["checks"][check] for r in runs)
        lines.append(f"| {check} | {pct(n, len(runs))} |")

    by_cat = defaultdict(list)
    for r in runs:
        by_cat[r["category"]].append(r["passed"])
    lines += ["", "## By category", "", "| Category | What it tests | Pass rate |", "|---|---|---|"]
    for cat, desc in CATEGORIES.items():
        if cat in by_cat:
            v = by_cat[cat]
            lines.append(f"| {cat} | {desc} | {pct(sum(v), len(v))} ({sum(v)}/{len(v)}) |")

    by_task = defaultdict(list)
    for r in runs:
        by_task[r["task"]].append(r["passed"])
    flaky = [t for t, v in by_task.items() if 0 < sum(v) < len(v)]
    always = [t for t, v in by_task.items() if sum(v) == 0]
    lines += ["", "## Stability", "",
              f"- Consistent across repeats: {len(by_task) - len(flaky)}/{len(by_task)} tasks",
              f"- Flaky (passed some repeats): {', '.join(flaky) or 'none'}",
              f"- Failed every repeat: {', '.join(always) or 'none'}"]

    tokens_in = sum(r["usage"].get("input_tokens", 0) for r in runs)
    tokens_out = sum(r["usage"].get("output_tokens", 0) for r in runs)
    calls = sum(len(r["calls"]) for r in runs)
    lines += ["", "## Cost and effort", "",
              f"- Tool calls: {calls} total, {calls / len(runs):.1f} per run",
              f"- Tokens: {tokens_in:,} input, {tokens_out:,} output",
              f"- Estimated cost: ${meta.get('estimated_usd', 0):.2f} at list prices"]

    fails = [r for r in runs if not r["passed"]]
    if fails:
        lines += ["", "## Failures", ""]
        for r in fails:
            lines.append(f"- **{r['task']}** #{r['repeat'] + 1}: {'; '.join(r['reasons'])}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
