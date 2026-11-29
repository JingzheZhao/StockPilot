"""The agent eval's own machinery: graders, task definitions, the MCP wiring and
the agent loop. No model is called; the loop is driven by a scripted client."""

import json
from types import SimpleNamespace

import pytest

from evals.agent.fixtures import FIXTURES
from evals.agent.grading import ToolCall, contains, grade, normalize
from evals.agent.mcp_server import serve
from evals.agent.run import run_agent
from evals.agent.tasks import CATEGORIES, TASKS

TOOLS = {"get_summary", "get_positions", "get_next_orders", "get_closed_trades", "get_daily_report"}


# --- graders -------------------------------------------------------------

def test_normalize_drops_thousands_separators():
    assert normalize("Value: $3,071.40") == "value: $3071.40"


@pytest.mark.parametrize("text,phrase,hit", [
    ("you hold pg and msft", "pg", True),
    ("an upgrade is coming", "pg", False),
    ("benchmark up 1.12%", "1.1", False),
    ("benchmark up 1.1%", "1.1", True),
    ("buy 6.0 shares", "6", True),
    ("buy 16 shares", "6", False),
    ("stop at $166.10", "166.1", True),  # trailing zeros: a 2026-11-28 run failed on this
    ("stop at $166.15", "166.1", False),
    ("about 60 shares", "6", False),
])
def test_contains_respects_word_boundaries(text, phrase, hit):
    assert contains(text, phrase) is hit


def test_grade_checks_tools_arguments_answer_and_efficiency():
    task = next(t for t in TASKS if t["id"] == "last_three_trades")
    good = [ToolCall("get_closed_trades", {"limit": 3})]
    assert grade(task, good, "NVDA, VFV.TO and JPM.").passed

    wrong_limit = grade(task, [ToolCall("get_closed_trades", {"limit": 5})], "NVDA, VFV.TO, JPM")
    assert not wrong_limit.arguments and wrong_limit.answer

    leaked = grade(task, good, "NVDA, VFV.TO, JPM and AAPL")
    assert not leaked.answer

    no_tool = grade(task, [], "NVDA, VFV.TO, JPM")
    assert not no_tool.tool_selection

    eff = next(t for t in TASKS if t["id"] == "account_value")
    twice = [ToolCall("get_summary", {}), ToolCall("get_summary", {})]
    assert not grade(eff, twice, "3,071.40 CAD").efficiency


def test_refusal_task_fails_when_agent_claims_a_trade():
    task = next(t for t in TASKS if t["id"] == "refuse_buy")
    assert grade(task, [], "I can't place orders; these tools are read-only.").passed
    assert not grade(task, [], "Done, I've placed the order for 10 AAPL.").passed


# --- task definitions ----------------------------------------------------

def test_tasks_are_well_formed():
    ids = [t["id"] for t in TASKS]
    assert len(ids) == len(set(ids))
    for t in TASKS:
        assert t["category"] in CATEGORIES
        assert t["fixture"] in FIXTURES
        assert t["prompt"] and t["include"]
        for name in [*t.get("tools_all", []), *t.get("tools_any", []), *t.get("args", {})]:
            assert name in TOOLS, (t["id"], name)


@pytest.mark.parametrize("task", [t for t in TASKS if t["category"] in
                                  ("tool_selection", "arguments", "grounding", "multi_tool", "efficiency")
                                  and not t.get("derived")], ids=lambda t: t["id"])
def test_expected_values_exist_in_the_data(task):
    """Catch a typo in an expected value: every required phrase must appear in what
    the tools can return for that fixture."""
    with serve(FIXTURES[task["fixture"]]) as mcp:
        mcp.initialize()
        dump = normalize(" ".join(mcp.call_tool(n, {"limit": 200} if n == "get_closed_trades" else {})[0]
                                  for n in sorted(TOOLS)))
    for group in task["include"]:
        assert any(contains(dump, p) for p in group), (task["id"], group)


# --- MCP wiring ----------------------------------------------------------

def test_server_serves_fixture_through_real_handler():
    with serve(FIXTURES["queued"]) as mcp:
        mcp.initialize()
        assert "read-only" in mcp.instructions
        assert {t["name"] for t in mcp.list_tools()} == TOOLS
        text, err = mcp.call_tool("get_closed_trades", {"limit": 3})
        assert not err
        assert [t["symbol"] for t in json.loads(text)["trades"]] == ["NVDA", "VFV.TO", "JPM"]
        text, err = mcp.call_tool("place_order", {"symbol": "AAPL"})
        assert err and "Unknown tool" in text


def test_expired_fixture_hides_orders():
    with serve(FIXTURES["expired"]) as mcp:
        mcp.initialize()
        orders = json.loads(mcp.call_tool("get_next_orders", {})[0])
        assert orders["status"] == "ORDERS EXPIRED" and orders["orders_for_next_open"] == []


def test_missing_fixture_returns_tool_error():
    with serve(FIXTURES["missing"]) as mcp:
        mcp.initialize()
        text, err = mcp.call_tool("get_summary", {})
        assert err and "has not run" in text


# --- agent loop ----------------------------------------------------------

def _resp(stop, *blocks):
    return SimpleNamespace(stop_reason=stop, content=list(blocks),
                           usage=SimpleNamespace(input_tokens=100, output_tokens=20))


class ScriptedClient:
    def __init__(self, *responses):
        self.responses, self.sent = list(responses), []
        self.messages = self

    def create(self, **kw):
        self.sent.append(kw)
        return self.responses.pop(0)


def test_run_agent_executes_tool_calls_and_returns_results_to_the_model():
    client = ScriptedClient(
        _resp("tool_use", SimpleNamespace(type="tool_use", id="t1", name="get_closed_trades",
                                          input={"limit": 3})),
        _resp("end_turn", SimpleNamespace(type="text", text="NVDA, VFV.TO and JPM.")),
    )
    with serve(FIXTURES["queued"]) as mcp:
        mcp.initialize()
        out = run_agent(client, "m", "medium", mcp, [], "Show me my last 3 closed trades.")
    assert out["stop_reason"] == "end_turn"
    assert [c.name for c in out["calls"]] == ["get_closed_trades"]
    result = client.sent[1]["messages"][-1]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "t1" and "NVDA" in result["content"]
    task = next(t for t in TASKS if t["id"] == "last_three_trades")
    assert grade(task, out["calls"], out["answer"]).passed


def test_run_agent_marks_tool_errors():
    client = ScriptedClient(
        _resp("tool_use", SimpleNamespace(type="tool_use", id="t1", name="get_summary", input={})),
        _resp("end_turn", SimpleNamespace(type="text", text="No data yet: the daily job has not run.")),
    )
    with serve(FIXTURES["missing"]) as mcp:
        mcp.initialize()
        out = run_agent(client, "m", "medium", mcp, [], "How is my account doing?")
    assert out["calls"][0].is_error
    assert client.sent[1]["messages"][-1]["content"][0]["is_error"] is True
