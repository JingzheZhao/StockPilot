"""Deterministic graders: no model call, so grading is free and repeatable."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3})")


def normalize(text: str) -> str:
    """Lowercase and drop thousands separators, so 3,071.40 matches 3071."""
    return _THOUSANDS.sub("", text.lower())


_DECIMAL = re.compile(r"\d+\.\d+")


def contains(text: str, phrase: str) -> bool:
    """Phrase match that will not find 'pg' inside 'upgrade' or '1.1' inside '1.12'.

    A decimal phrase also matches with trailing zeros, so '166.1' finds '$166.10'.
    """
    p = phrase.lower()
    left = r"(?<![a-z0-9])" if p[:1].isalnum() else ""
    right = r"(?![a-z0-9])" if p[-1:].isalnum() else ""
    zeros = "0*" if _DECIMAL.fullmatch(p) else ""
    return re.search(left + re.escape(p) + zeros + right, text) is not None


@dataclass
class ToolCall:
    name: str
    arguments: dict
    is_error: bool = False


@dataclass
class Grade:
    tool_selection: bool
    arguments: bool
    answer: bool
    efficiency: bool
    reasons: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.tool_selection and self.arguments and self.answer and self.efficiency


def grade(task: dict, calls: list[ToolCall], answer: str) -> Grade:
    reasons: list[str] = []
    called = [c.name for c in calls]

    tool_ok = True
    missing = [t for t in task.get("tools_all", []) if t not in called]
    if missing:
        tool_ok = False
        reasons.append(f"did not call {', '.join(missing)}")
    any_of = task.get("tools_any", [])
    if any_of and not any(t in called for t in any_of):
        tool_ok = False
        reasons.append(f"called none of {', '.join(any_of)}")

    args_ok = True
    for tool, expected in task.get("args", {}).items():
        uses = [c.arguments for c in calls if c.name == tool]
        if not any(all(u.get(k) == v for k, v in expected.items()) for u in uses):
            args_ok = False
            reasons.append(f"{tool} never called with {expected} (got {uses or 'no calls'})")

    text = normalize(answer)
    answer_ok = True
    for group in task.get("include", []):
        if not any(contains(text, p) for p in group):
            answer_ok = False
            reasons.append(f"answer lacks any of {group}")
    for phrase in task.get("exclude", []):
        if contains(text, phrase):
            answer_ok = False
            reasons.append(f"answer contains {phrase!r}")

    limit = task.get("max_tool_calls")
    eff_ok = limit is None or len(calls) <= limit
    if not eff_ok:
        reasons.append(f"{len(calls)} tool calls, limit {limit}")

    return Grade(tool_ok, args_ok, answer_ok, eff_ok, reasons)
