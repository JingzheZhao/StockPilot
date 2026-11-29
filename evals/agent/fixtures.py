"""Fixed snapshots the eval serves through the real MCP server.

Each fixture has the same shape as muse/data/latest.json, with known values
the graders check answers against. MISSING has no file at all, which makes
every tool call fail the way it does before the first daily run.
"""

from __future__ import annotations

FUTURE = "2099-01-01T14:30:00+00:00"
PAST = "2000-01-01T14:30:00+00:00"

_BASE = {
    "asof": "2026-11-20",
    "latest_completed_session": "2026-11-20",
    "start": "2026-11-16",
    "strategy": "breakout_v1",
    "universe": "S&P 500 top 50 by dollar volume",
    "currency": "CAD",
    "account_opened": "2026-11-16",
    "initial_capital": 3000.0,
    "usdcad": 1.40,
    "benchmark": "SPY",
    "notes": [],
    "market_filter_on": True,
    "fees_paid": 6.0,
    "buyable_this_month": ["AAPL", "KO", "MSFT", "PG", "WMT"],
    "candidates_not_evaluated": [],
    "data_problems": [],
    "no_signal_reasons": None,
}

_POSITIONS = [
    {"symbol": "PG", "shares": 3.4, "entry_date": "2026-11-17", "entry_price": 173.0,
     "last_close": 175.2, "pnl_pct": 0.0127, "stop": 166.1},
    {"symbol": "MSFT", "shares": 1.2, "entry_date": "2026-11-18", "entry_price": 418.5,
     "last_close": 409.9, "pnl_pct": -0.0205, "stop": 401.3},
]

# Oldest first, as the ledger stores them; get_closed_trades returns newest first.
_CLOSED = [
    {"symbol": "AAPL", "entry_date": "2026-11-16", "exit_date": "2026-11-17", "pnl": 18.4,
     "return_pct": 0.031, "reason": "stop-loss hit"},
    {"symbol": "WMT", "entry_date": "2026-11-16", "exit_date": "2026-11-18", "pnl": -4.2,
     "return_pct": -0.009, "reason": "closed below 50-day MA"},
    {"symbol": "JPM", "entry_date": "2026-11-17", "exit_date": "2026-11-18", "pnl": 9.75,
     "return_pct": 0.017, "reason": "closed below 50-day MA"},
    {"symbol": "VFV.TO", "entry_date": "2026-11-19", "exit_date": "2026-11-20", "pnl": -7.51,
     "return_pct": -0.0146, "reason": "closed below 50-day MA"},
    {"symbol": "NVDA", "entry_date": "2026-11-19", "exit_date": "2026-11-20", "pnl": -11.87,
     "return_pct": -0.0769, "reason": "stop-loss hit"},
]

_ORDERS = [
    {"side": "BUY", "symbol": "KO", "shares": 6.0, "approx_value": 412.8, "rank": 1,
     "sizing_reason": "2% account risk to the planned stop", "stop": 64.9},
]

QUEUED = {
    **_BASE,
    "status": "ORDERS QUEUED",
    "status_detail": "Simulated orders are queued for the next open.",
    "orders_valid_for_open_of": "2026-11-23",
    "orders_expire_at": FUTURE,
    "equity": 3071.4,
    "equity_usd": 2193.86,
    "return_pct": 0.0238,
    "benchmark_return_pct": 0.0112,
    "next_open_orders": _ORDERS,
    "positions": _POSITIONS,
    "closed_trades": _CLOSED,
    "risk": {"cash_pct": 0.704, "invested_pct": 0.296, "largest": "MSFT",
             "loss_if_all_stops_hit_pct": 0.012},
    "report_markdown": (
        "# Paper trading report 2026-11-20\n\n"
        "**Status: ORDERS QUEUED**. Simulated orders are queued for the next open.\n\n"
        "## Orders for the open of 2026-11-23\n- **BUY KO** 6 shares, stop 64.90\n\n"
        "## Open positions\n- PG 3.4 shares, stop 166.10\n- MSFT 1.2 shares, stop 401.30\n"
    ),
}

# Same account, but the open the orders were meant for has passed. The server
# rewrites the status to ORDERS EXPIRED and hides the orders.
EXPIRED = {**QUEUED, "orders_expire_at": PAST}

NO_SIGNAL = {
    **_BASE,
    "status": "NO SIGNAL",
    "status_detail": "No stock met every entry rule today.",
    "orders_valid_for_open_of": None,
    "orders_expire_at": None,
    "equity": 2981.6,
    "equity_usd": 2129.71,
    "return_pct": -0.0061,
    "benchmark_return_pct": 0.0054,
    "next_open_orders": [],
    "positions": [],
    "closed_trades": _CLOSED[:2],
    "no_signal_reasons": {
        "buyable": 49, "evaluated": 49, "above_50d_ma": 10, "new_20d_high": 0, "both": [],
        "closest": [["AAPL", 0.0019], ["WMT", 0.0028], ["MA", 0.0193]],
    },
    "risk": {"cash_pct": 1.0, "invested_pct": 0.0, "largest": None,
             "loss_if_all_stops_hit_pct": 0.0},
    "report_markdown": (
        "# Paper trading report 2026-11-20\n\n**Status: NO SIGNAL**. "
        "No stock met every entry rule today.\n"
    ),
}

DATA_ERROR = {
    **QUEUED,
    "status": "DATA ERROR",
    "status_detail": "SPY has no close for 2026-11-20, so nothing new was published.",
    "data_problems": ["SPY is missing its 2026-11-20 close"],
    "orders_valid_for_open_of": None,
    "orders_expire_at": None,
    "next_open_orders": [],
    "report_markdown": (
        "# Paper trading report 2026-11-20\n\n**Status: DATA ERROR**. "
        "SPY has no close for 2026-11-20, so nothing new was published.\n"
    ),
}

MISSING = None  # no snapshot file: every tool returns "the daily job has not run"

FIXTURES = {
    "queued": QUEUED,
    "expired": EXPIRED,
    "no_signal": NO_SIGNAL,
    "data_error": DATA_ERROR,
    "missing": MISSING,
}
