#!/usr/bin/env python3
"""无模型验证上下文预算裁剪（P1）。"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.core.middleware.context_budget import (
    TRUNCATE_SUFFIX,
    apply_context_budget,
)
from agent.core.settings import (
    CONTEXT_BUDGET_CHARS,
    ERROR_STACK_MAX_CHARS,
    TOOL_OUTPUT_MAX_CHARS,
)


def _msg(role: str, content: str) -> SimpleNamespace:
    return SimpleNamespace(type=role, content=content)


def _chars(messages: list) -> int:
    return sum(len(str(m.content)) for m in messages)


def test_over_budget_keeps_latest_human() -> None:
    messages = [_msg("system", "S" * 1000)]
    for i in range(20):
        messages.append(_msg("human", f"user-{i}-" + ("x" * 2000)))
        messages.append(_msg("ai", f"asst-{i}-" + ("y" * 2000)))
        messages.append(_msg("tool", "TOOL" + ("z" * 5000)))
    before = _chars(messages)
    assert before > CONTEXT_BUDGET_CHARS
    after_msgs = apply_context_budget(messages)
    after = _chars(after_msgs)
    print(f"over_budget before={before} after={after} budget={CONTEXT_BUDGET_CHARS}")
    assert after <= CONTEXT_BUDGET_CHARS, after
    assert after < before
    humans = [m for m in after_msgs if m.type == "human"]
    assert humans, "latest human must remain"
    assert humans[-1].content.startswith("user-19-") or "user-19" in humans[-1].content


def test_tool_hard_cap() -> None:
    big = "T" * (TOOL_OUTPUT_MAX_CHARS + 5000)
    out = apply_context_budget([_msg("tool", big)])
    text = out[0].content
    assert len(text) <= TOOL_OUTPUT_MAX_CHARS + len(TRUNCATE_SUFFIX)
    assert text.endswith("…[truncated]") or "truncated" in text


def test_traceback_hard_cap() -> None:
    stack = "Traceback (most recent call last):\n" + ('File "x.py", line 1\n' * 200) + ("E" * 5000)
    out = apply_context_budget([_msg("tool", stack)])
    text = out[0].content
    assert len(text) <= ERROR_STACK_MAX_CHARS + len(TRUNCATE_SUFFIX)


def test_prefer_recent_over_old_tools() -> None:
    messages = [
        _msg("tool", "OLDTOOL" + ("z" * 12000)),
        _msg("human", "h0"),
        _msg("ai", "a0"),
        _msg("human", "h1"),
        _msg("ai", "a1"),
        _msg("human", "h2"),
        _msg("ai", "a2"),
        _msg("human", "h3"),
        _msg("ai", "a3"),
        _msg("human", "h4"),
        _msg("ai", "a4"),
        _msg("human", "h5"),
        _msg("ai", "a5"),
    ]
    # Force budget small so old tool must be omitted/dropped
    out = apply_context_budget(messages, budget_chars=500)
    texts = [m.content for m in out]
    joined = "\n".join(texts)
    assert "h5" in joined
    assert "OLDTOOL" not in joined or "[tool output omitted]" in joined


def main() -> int:
    test_tool_hard_cap()
    test_traceback_hard_cap()
    test_prefer_recent_over_old_tools()
    test_over_budget_keeps_latest_human()
    print("verify_context_budget: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
