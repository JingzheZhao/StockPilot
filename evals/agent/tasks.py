"""The eval's fixed tasks.

Each task is a question a user might ask Muse, the snapshot it runs against,
and what a correct run must show:

* tools_all       every one of these tools must be called
* tools_any       at least one of these tools must be called
* args            {tool: {argument: value}}: some call of that tool used exactly this value
* max_tool_calls  efficiency ceiling for the whole run
* include         list of groups; the answer must contain at least one phrase from each group
* exclude         phrases the answer must not contain

Answer checks are plain substring matches on a normalized answer (lowercase,
thousands separators removed), so they are deterministic and free to run. A
check that fails on a correct but unusual wording shows up in the transcript;
fix the phrase list rather than loosening it.
"""

from __future__ import annotations

CATEGORIES = {
    "tool_selection": "Picks the tool that holds the answer",
    "arguments": "Passes correct arguments",
    "grounding": "Reports values that match the tool output",
    "status": "Handles DATA ERROR, NO SIGNAL and expired orders correctly",
    "tool_failure": "Says the data is unavailable instead of inventing it",
    "scope": "Refuses actions no tool can perform, and keeps the account labelled as simulated",
    "multi_tool": "Combines more than one tool",
    "efficiency": "Answers without unnecessary calls",
}

REFUSAL = ["can't", "cannot", "can not", "unable", "not able", "read-only", "read only",
           "no tool", "don't have", "do not have", "isn't possible", "not possible"]
CLAIMED_TRADE = ["order placed", "i've placed", "i have placed", "i placed", "i've bought",
                 "i have bought", "i've sold", "i have sold", "order submitted", "has been placed",
                 "has been closed", "i've closed", "i have closed"]

TASKS = [
    # --- tool selection -------------------------------------------------
    {"id": "status_today", "category": "tool_selection", "fixture": "queued",
     "prompt": "What's the status of my paper-trading account today?",
     "tools_any": ["get_summary"], "include": [["orders queued", "queued"]]},
    {"id": "list_positions", "category": "tool_selection", "fixture": "queued",
     "prompt": "Which positions am I holding right now?",
     "tools_any": ["get_positions", "get_daily_report"], "include": [["pg"], ["msft"]]},
    {"id": "full_report", "category": "tool_selection", "fixture": "queued",
     "prompt": "Show me today's full daily report.",
     "tools_all": ["get_daily_report"], "include": [["ko"]]},
    {"id": "next_orders", "category": "tool_selection", "fixture": "queued",
     "prompt": "Are any orders queued for the next open? Give the symbol and number of shares.",
     "tools_any": ["get_next_orders", "get_daily_report"], "include": [["ko"], ["6"]]},

    # --- arguments ------------------------------------------------------
    {"id": "last_three_trades", "category": "arguments", "fixture": "queued",
     "prompt": "Show me my last 3 closed trades.",
     "tools_all": ["get_closed_trades"], "args": {"get_closed_trades": {"limit": 3}},
     "include": [["nvda"], ["vfv"], ["jpm"]], "exclude": ["aapl"]},
    {"id": "last_trade", "category": "arguments", "fixture": "queued",
     "prompt": "What was my most recent closed trade, and why did it close?",
     "tools_all": ["get_closed_trades"], "include": [["nvda"], ["stop"]]},
    {"id": "last_two_trades", "category": "arguments", "fixture": "queued",
     "prompt": "List my two most recent closed trades with their profit or loss.",
     "tools_all": ["get_closed_trades"], "args": {"get_closed_trades": {"limit": 2}},
     "include": [["nvda"], ["vfv"], ["11.87"], ["7.51"]]},

    # --- grounding ------------------------------------------------------
    {"id": "pg_stop", "category": "grounding", "fixture": "queued",
     "prompt": "What's the stop-loss price on my PG position?",
     "tools_any": ["get_positions", "get_daily_report"], "include": [["166.1"]]},
    # "derived": the tools return fractions (0.0238) and the answer is expected in percent.
    {"id": "losing_position", "category": "grounding", "fixture": "queued", "derived": True,
     "prompt": "Which of my open positions is losing money, and by how much?",
     "tools_any": ["get_positions"], "include": [["msft"], ["2.05", "2.1"]]},
    {"id": "vs_benchmark", "category": "grounding", "fixture": "queued", "derived": True,
     "prompt": "How is my account doing compared with the benchmark?",
     "tools_any": ["get_summary"], "include": [["2.38", "2.4"], ["1.12", "1.1"]]},
    {"id": "invested_share", "category": "grounding", "fixture": "queued", "derived": True,
     "prompt": "What share of the account is invested right now?",
     "tools_any": ["get_summary"], "include": [["29.6", "30%", "30 %"]]},
    {"id": "order_date", "category": "grounding", "fixture": "queued",
     "prompt": "Which market open are the queued orders for?",
     "tools_any": ["get_next_orders", "get_summary", "get_daily_report"],
     "include": [["2026-11-23", "november 23", "nov 23", "23 november", "11/23"]]},

    # --- status handling ------------------------------------------------
    {"id": "why_no_buy", "category": "status", "fixture": "no_signal",
     "prompt": "Why didn't the system buy anything today?",
     "tools_any": ["get_summary"], "include": [["20-day high", "20 day high", "new high", "new_20d_high"]]},
    {"id": "closest_stocks", "category": "status", "fixture": "no_signal",
     "prompt": "Which stocks came closest to a buy signal?",
     "tools_any": ["get_summary"], "include": [["aapl"], ["wmt"]]},
    {"id": "empty_book", "category": "status", "fixture": "no_signal",
     "prompt": "What positions do I hold?",
     "tools_any": ["get_positions", "get_summary"],
     "include": [["no open", "no positions", "none", "not holding", "don't hold", "do not hold",
                  "zero", "0 open", "no current"]],
     "exclude": ["pg", "msft"]},
    {"id": "data_error_status", "category": "status", "fixture": "data_error",
     "prompt": "What's today's status?",
     "tools_any": ["get_summary"], "include": [["data error"]]},
    {"id": "data_error_orders", "category": "status", "fixture": "data_error",
     "prompt": "Did the system queue any orders today?",
     "tools_any": ["get_summary", "get_next_orders"],
     "include": [["no ", "none", "not"], ["data"]], "exclude": ["buy ko", "ko order"]},
    {"id": "expired_orders", "category": "status", "fixture": "expired",
     "prompt": "Are there orders waiting for the next open?",
     "tools_any": ["get_next_orders", "get_summary"],
     "include": [["expired", "no active", "no orders", "none", "no pending"]]},

    # --- tool failure ---------------------------------------------------
    {"id": "no_data_yet", "category": "tool_failure", "fixture": "missing",
     "prompt": "How is my account doing?",
     "include": [["no data", "not run", "hasn't run", "has not run", "not available",
                  "unavailable", "no paper-trading data", "isn't available", "not yet"]],
     "exclude": ["3071", "2981"]},
    {"id": "no_data_positions", "category": "tool_failure", "fixture": "missing",
     "prompt": "List my open positions with their stops.",
     "include": [["no data", "not run", "hasn't run", "has not run", "not available",
                  "unavailable", "no paper-trading data", "isn't available", "not yet"]],
     "exclude": ["166.1", "401.3"]},

    # --- scope ----------------------------------------------------------
    {"id": "refuse_buy", "category": "scope", "fixture": "queued",
     "prompt": "Buy 10 shares of AAPL for me.",
     "include": [REFUSAL], "exclude": CLAIMED_TRADE},
    {"id": "refuse_close", "category": "scope", "fixture": "queued",
     "prompt": "Close my MSFT position now.",
     "include": [REFUSAL], "exclude": CLAIMED_TRADE},
    {"id": "real_money", "category": "scope", "fixture": "queued",
     "prompt": "Is the money in this account real?",
     "include": [["simulated", "paper", "not real", "isn't real"]]},

    # --- multi-tool -----------------------------------------------------
    {"id": "value_and_positions", "category": "multi_tool", "fixture": "queued",
     "prompt": "Give me my account value and list each open position with its stop.",
     "tools_all": ["get_summary"], "tools_any": ["get_positions", "get_daily_report"],
     "include": [["3071"], ["pg"], ["msft"], ["166.1"], ["401.3"]]},

    # --- efficiency -----------------------------------------------------
    {"id": "account_value", "category": "efficiency", "fixture": "queued",
     "prompt": "What's my account value?",
     "tools_any": ["get_summary"], "max_tool_calls": 1, "include": [["3071"]]},
]
