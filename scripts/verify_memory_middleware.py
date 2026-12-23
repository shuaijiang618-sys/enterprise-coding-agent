#!/usr/bin/env python3
"""验证 MemoryUpdateMiddleware 挂载与写记忆标记（P1）。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.core.middleware.memory_update import (
    SENSITIVE_MARKERS,
    clear_memory_write_flags,
    mark_memory_skip,
    mark_memory_written,
    should_skip_memory_write,
)


def test_server_mounted() -> None:
    """P2 后挂载经装配表，不再在 server 字面量列出中间件类名。"""

    src = (ROOT / "agent/server.py").read_text(encoding="utf-8")
    assert "build_middleware_chain" in src

    from agent.core.middleware.assembly import resolve_entries
    from agent.core.middleware.registry import REGISTRY

    assert "memory_update" in REGISTRY
    assert "context_budget" in REGISTRY
    enabled = [e.name for e in resolve_entries("coding") if e.enabled]
    assert "context_budget" in enabled
    assert "memory_update" in enabled
    assert enabled.index("context_budget") < enabled.index("memory_update")



def test_skip_and_written_flags() -> None:
    clear_memory_write_flags("r-skip")
    clear_memory_write_flags("r-written")
    assert should_skip_memory_write("r-skip") is False
    mark_memory_skip("r-skip")
    assert should_skip_memory_write("r-skip") is True
    mark_memory_written("r-written")
    assert should_skip_memory_write("r-written") is True
    clear_memory_write_flags("r-skip")
    clear_memory_write_flags("r-written")
    assert should_skip_memory_write("r-skip") is False


def test_sensitive_markers_present() -> None:
    src = (ROOT / "agent/core/middleware/memory_update.py").read_text(encoding="utf-8")
    assert "SENSITIVE_MARKERS" in src
    assert "api_key" in SENSITIVE_MARKERS or any("api_key" in m for m in SENSITIVE_MARKERS)
    assert "私钥" in SENSITIVE_MARKERS
    assert "跳过" in src


def test_runtime_wired() -> None:
    src = (ROOT / "agent/core/runtime.py").read_text(encoding="utf-8")
    assert "mark_memory_written" in src
    assert "mark_memory_skip" in src
    assert "clear_memory_write_flags" in src
    assert '"run_id": run_id' in src or "'run_id': run_id" in src or "run_id," in src


def test_recent_dedup_helpers() -> None:
    src = (ROOT / "agent/core/repo_memory_update.py").read_text(encoding="utf-8")
    assert "_normalize_recent_fact" in src
    assert "_fact_from_recent_line" in src
    assert "_normalize_recent_fact(last_fact) == _normalize_recent_fact(fact)" in src


def main() -> int:
    test_server_mounted()
    test_skip_and_written_flags()
    test_sensitive_markers_present()
    test_runtime_wired()
    test_recent_dedup_helpers()
    print("verify_memory_middleware: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
