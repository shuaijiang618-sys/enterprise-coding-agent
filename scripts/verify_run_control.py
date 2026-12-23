#!/usr/bin/env python3
"""无模型验证 RunRegistry / Store cancelled / 启动调和（P0 并发与取消）。

手工项（见文档字符串末尾）：
- AC-9：代码审查确认取消路径无 git reset / 关 PR
- AC-11：需联调 AbortController / is_disconnected
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.core.run_control import RunConflictError, RunRegistry
from agent.store.sqlite_store import LocalSqliteStore


def _expect_conflict(fn, code: str) -> None:
    try:
        fn()
    except RunConflictError as exc:
        assert exc.code == code, (exc.code, code)
        return
    raise AssertionError(f"expected RunConflictError({code})")


def test_registry() -> None:
    reg = RunRegistry()

    # AC-1
    reg.try_begin_run("t1", "r1", repo_key="owner/a", is_write=True)
    _expect_conflict(
        lambda: reg.try_begin_run("t1", "r2", repo_key="owner/a", is_write=True),
        "thread_busy",
    )

    # AC-2
    reg.end_run("r1")
    reg.try_begin_run("t1", "r3", repo_key="owner/a", is_write=True)
    reg.end_run("r3")

    # AC-3
    reg.try_begin_run("t2", "r4", repo_key="owner/a", is_write=True)
    reg.try_begin_run("t3", "r5", repo_key="owner/b", is_write=True)
    reg.end_run("r4")
    reg.end_run("r5")

    # AC-4
    reg.try_begin_run("t4", "r6", repo_key="Owner/Repo.git", is_write=True)
    _expect_conflict(
        lambda: reg.try_begin_run("t5", "r7", repo_key="owner/repo", is_write=True),
        "repo_write_busy",
    )

    # AC-5
    reg.try_begin_run("t6", "r8", repo_key="owner/repo", is_write=False)
    reg.try_begin_run("t7", "r9", repo_key="owner/repo", is_write=False)
    reg.end_run("r6")
    reg.end_run("r8")
    reg.try_begin_run("t8", "r10", repo_key="owner/repo", is_write=True)
    reg.end_run("r9")
    reg.end_run("r10")

    # AC-7 / AC-8
    reg.try_begin_run("t9", "r11", repo_key="owner/c", is_write=True)
    assert reg.request_cancel("t9") is True
    assert reg.is_cancelled("r11") is True
    reg.end_run("r11")
    assert reg.request_cancel("t9") is False

    # 升降级
    reg.try_begin_run("t10", "r12", repo_key="owner/d", is_write=False)
    reg.upgrade_to_write("r12", "owner/d")
    _expect_conflict(
        lambda: reg.try_begin_run("t11", "r13", repo_key="owner/d", is_write=True),
        "repo_write_busy",
    )
    reg.downgrade_write("r12")
    reg.try_begin_run("t11", "r13", repo_key="owner/d", is_write=True)
    reg.end_run("r12")
    reg.end_run("r13")


def test_store_cancelled_and_reconcile() -> None:
    d = Path(tempfile.mkdtemp())
    store = LocalSqliteStore(d / "t.sqlite")
    store.upsert_thread(
        thread_id="t1",
        title="t",
        user_prompt="p",
        repo_url="https://gitee.com/a/b.git",
        latest_run_status="running",
    )
    store.record_run(run_id="r1", thread_id="t1", status="running")
    store.mark_run_cancelled(thread_id="t1", run_id="r1", reason="user")
    th = store.get_thread("t1")
    assert th["latest_run_status"] == "cancelled", th

    store.upsert_thread(
        thread_id="t2",
        title="t2",
        user_prompt="p",
        repo_url="https://gitee.com/a/c.git",
        latest_run_status="running",
    )
    store.record_run(run_id="r2", thread_id="t2", status="running")
    n = store.reconcile_stale_runs()
    assert n >= 1
    th2 = store.get_thread("t2")
    assert th2["latest_run_status"] not in {"running", "pushed", "pr_created"}, th2


def test_dashboard_source_contracts() -> None:
    src = (ROOT / "agent/api/dashboard_routes.py").read_text(encoding="utf-8")
    # P2：互斥抢锁改由 accept_and_dispatch → RunControl.try_begin_run；路由仍须 409/取消。
    assert "accept_and_dispatch" in src
    assert "409" in src
    assert "/cancel" in src
    assert "is_disconnected" in src
    assert "request_cancel" in src
    assert "cancelled" in src

    orch_src = (ROOT / "agent/core/execution/orchestrator.py").read_text(encoding="utf-8")
    assert "try_begin_run" in orch_src

    runtime_src = (ROOT / "agent/core/runtime.py").read_text(encoding="utf-8")
    assert "AgentRunCancelled" in runtime_src
    assert "downgrade_write" in runtime_src
    assert "upgrade_to_write" in runtime_src
    assert "已取消" in runtime_src
    assert "cancel_and_delete_task" in runtime_src
    # AC-9：取消路径不应自动回滚远程
    assert "git reset" not in runtime_src.lower() or "reset --hard" not in runtime_src.lower()


def main() -> int:
    test_registry()
    test_store_cancelled_and_reconcile()
    test_dashboard_source_contracts()
    print("verify_run_control: ok")
    print("manual: AC-9 code review for remote rollback; AC-11 disconnect/abort e2e")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
