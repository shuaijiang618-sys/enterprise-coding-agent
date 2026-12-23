#!/usr/bin/env python3
"""Langfuse 最小 trace 契约测试（无真实账号，plan §6 / L8）。"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.core.observability import (
    begin_run_trace,
    end_run_trace,
    flush_traces,
    get_langchain_callbacks,
    is_enabled,
    record_intent_observation,
    summarize_for_trace,
)
from agent.core.observability import langfuse_facade as facade


@dataclass(frozen=True)
class _FakeDecision:
    final_kind: str = "qa"
    model_kind: str | None = "coding"
    confidence: float | None = 0.4
    threshold: float = 0.7
    gated: bool = True
    guard_changed: bool = True
    source: str = "low_confidence"
    reason: str = "ambiguous"


class _FakeSpan:
    def __init__(self, records: list[Any], name: str) -> None:
        self._records = records
        self._name = name

    def update(self, **kwargs: Any) -> None:
        self._records.append(("update", self._name, kwargs))

    def end(self) -> None:
        self._records.append(("end", self._name))


class _FakeClient:
    def __init__(self, records: list[Any]) -> None:
        self.records = records

    def start_observation(self, **kwargs: Any) -> _FakeSpan:
        name = str(kwargs.get("name") or "")
        self.records.append(("start", name, kwargs))
        return _FakeSpan(self.records, name)

    def flush(self) -> None:
        self.records.append(("flush",))


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def test_disabled_noop() -> None:
    facade._reset_for_tests()
    _assert(is_enabled() is False, "默认应关闭")
    _assert(get_langchain_callbacks("r1") == [], "关闭时 callbacks 应为空")
    begin_run_trace("r1", thread_id="t1", task_kind="qa")
    record_intent_observation("r1", _FakeDecision())
    end_run_trace("r1", status="completed")
    flush_traces()
    print("PASS disabled noop")


def test_enabled_recorder() -> None:
    facade._reset_for_tests()
    records: list[Any] = []
    client = _FakeClient(records)

    facade.is_enabled = lambda: True  # type: ignore[assignment]
    facade._seed_trace_id = lambda run_id: "a" * 32  # type: ignore[assignment]
    facade._get_client_safe = lambda: client  # type: ignore[assignment]

    try:
        begin_run_trace("run-enabled", thread_id="thr-1", task_kind="qa")
        record_intent_observation("run-enabled", _FakeDecision())
        intent_starts = [
            r for r in records if r[0] == "start" and r[1] == "intent"
        ]
        _assert(len(intent_starts) == 1, "应有一条 intent span")
        meta = intent_starts[0][2].get("metadata") or {}
        _assert(meta.get("run_id") == "run-enabled", "metadata.run_id")
        _assert(meta.get("gated") is True, "gated")
        _assert(meta.get("guard_changed") is True, "guard_changed")
        _assert(meta.get("final_kind") == "qa", "final_kind")
        end_run_trace("run-enabled", status="completed")
        print("PASS enabled recorder")
    finally:
        facade._reset_for_tests()
        # 恢复被替换的符号（重新加载模块级原函数）
        import importlib

        importlib.reload(facade)


def test_redact_secret() -> None:
    out = summarize_for_trace("Authorization Bearer abc sk-live-secret xyz")
    _assert("sk-live-secret" not in out, f"明文 sk 不应出现: {out!r}")
    print("PASS redact")


def test_intent_once() -> None:
    facade._reset_for_tests()
    records: list[Any] = []
    client = _FakeClient(records)
    facade.is_enabled = lambda: True  # type: ignore[assignment]
    facade._seed_trace_id = lambda run_id: "b" * 32  # type: ignore[assignment]
    facade._get_client_safe = lambda: client  # type: ignore[assignment]
    try:
        begin_run_trace("run-once", thread_id="t", task_kind="qa")
        d = _FakeDecision()
        record_intent_observation("run-once", d)
        record_intent_observation("run-once", d)
        intent_starts = [r for r in records if r[0] == "start" and r[1] == "intent"]
        _assert(len(intent_starts) == 1, f"意图应只记一次，实际 {len(intent_starts)}")
        print("PASS intent once")
    finally:
        facade._reset_for_tests()
        import importlib

        importlib.reload(facade)


def test_errors_swallowed() -> None:
    facade._reset_for_tests()

    def boom_client() -> None:
        raise RuntimeError("export failed")

    facade.is_enabled = lambda: True  # type: ignore[assignment]
    facade._seed_trace_id = lambda run_id: "c" * 32  # type: ignore[assignment]
    facade._get_client_safe = boom_client  # type: ignore[assignment]
    try:
        begin_run_trace("run-err", thread_id="t")
        record_intent_observation("run-err", _FakeDecision())
        cbs = get_langchain_callbacks("run-err")
        _assert(isinstance(cbs, list), "callbacks 应仍返回 list")
        end_run_trace("run-err", status="error")
        flush_traces()
        print("PASS errors swallowed")
    finally:
        facade._reset_for_tests()
        import importlib

        importlib.reload(facade)


def main() -> int:
    try:
        test_disabled_noop()
        test_redact_secret()
        test_enabled_recorder()
        test_intent_once()
        test_errors_swallowed()
    except Exception as exc:
        print(f"FAIL: {exc}")
        return 1
    print("ALL PASS verify_langfuse_trace")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
