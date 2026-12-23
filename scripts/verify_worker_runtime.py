#!/usr/bin/env python3
"""P2 Worker/外置状态契约（plan §6 / AC-11）；纯替身，不强制 Redis/PG/deepagents。"""

from __future__ import annotations

import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("RUNTIME_MODE", "local")


def main() -> None:
    from agent.core.execution.local_events import InProcessEventBus
    from agent.core.execution.local_queue import InProcessTaskQueue
    from agent.core.execution.ports import JobPayload
    from agent.core.execution.wiring import RuntimeBundle, build_runtime
    from agent.core.run_control import RunRegistry
    from agent.core.settings import STORE_DB_PATH
    from agent.store import LocalSqliteStore

    # --- 2) 互斥 claim ---
    q2 = InProcessTaskQueue()
    job = JobPayload("vr1", "vt1", "coding", "o/r", True)
    q2.enqueue(job)
    c1 = q2.claim(timeout=0.5)
    assert c1 is not None and c1.run_id == "vr1"
    assert q2.try_acquire_run("vr1") is False

    # --- 3) 共享 Store 读 ---
    store = LocalSqliteStore(STORE_DB_PATH)
    store.upsert_thread(thread_id="share-1", title="t", latest_run_status="running")
    store.record_run(run_id="share-run", thread_id="share-1", status="running")
    store2 = LocalSqliteStore(STORE_DB_PATH)
    latest = store2.get_latest_run("share-1")
    assert latest is not None and latest["status"] == "running"

    # --- 4) EventBus 跨订阅 ---
    bus2 = InProcessEventBus()
    bus2.publish("run-x", {"event": "text_delta", "text": "hi"})
    got = list(bus2.subscribe("run-x", last_id="0"))
    assert len(got) >= 1

    # --- 6/7) local build_runtime；store ≠ checkpointer ---
    import agent.core.execution.wiring as wiring

    wiring._RUNTIME = None
    rt_local = build_runtime(force_reload=True)
    assert rt_local.mode == "local"
    assert rt_local.store is not None and rt_local.checkpointer is not None
    assert rt_local.store is not rt_local.checkpointer

    # --- 1/5/8/9) 编排：用 stub 替换 runtime 导入 ---
    import agent.core.execution.orchestrator as orch

    agent_calls: list[str] = []

    def fake_init(**kwargs):
        tid = kwargs.get("thread_id") or "t"
        store.upsert_thread(
            thread_id=tid,
            title=str(kwargs.get("prompt") or "")[:80],
            repo_url=kwargs.get("repo_url"),
            user_prompt=kwargs.get("prompt"),
            latest_run_status="queued",
        )
        return tid

    def fake_run_agent_task(**kwargs):
        agent_calls.append(kwargs.get("run_id") or "x")

    stub_runtime = types.ModuleType("agent.core.runtime")
    stub_runtime.initialize_task_record = fake_init
    stub_runtime.run_agent_task = fake_run_agent_task
    sys.modules["agent.core.runtime"] = stub_runtime

    # reload orchestrator bindings that import at call-time — call-time import will get stub
    enq: list[str] = []

    class TrackingQ(InProcessTaskQueue):
        def enqueue(self, job: JobPayload) -> None:
            enq.append(job.run_id)
            super().enqueue(job)

    def force_kind(kind: str):
        def _inner(prompt: str) -> str:
            return kind

        return _inner

    # 8) sync 不入队
    orch.classify_task_kind = force_kind("sync")  # type: ignore
    rt_s = RuntimeBundle(
        mode="local",
        queue=TrackingQ(),
        event_bus=InProcessEventBus(),
        run_control=RunRegistry(),
        store=store,
        checkpointer=object(),
    )
    from agent.core.execution.orchestrator import accept_and_dispatch

    res = accept_and_dispatch(
        thread_id="sync-1",
        repo_url="https://gitee.com/msb-goldbin/ai_coding.git",
        prompt="同步仓库",
        runtime=rt_s,
    )
    assert res.short_path is True
    assert enq == []

    # 1) coding 入队（分离：accept 只 enqueue，不跑 agent）
    orch.classify_task_kind = force_kind("coding")  # type: ignore
    enq.clear()
    agent_calls.clear()
    rt_c = RuntimeBundle(
        mode="local",
        queue=TrackingQ(),
        event_bus=InProcessEventBus(),
        run_control=RunRegistry(),
        store=store,
        checkpointer=object(),
    )
    res2 = accept_and_dispatch(
        thread_id="code-1",
        repo_url="https://gitee.com/msb-goldbin/ai_coding.git",
        prompt="实现 hello world 并写测试",
        runtime=rt_c,
    )
    assert res2.short_path is False
    assert enq == [res2.run_id]
    assert agent_calls == []

    # 9) enqueue 失败
    class BoomQ(InProcessTaskQueue):
        def enqueue(self, job: JobPayload) -> None:
            raise RuntimeError("redis down")

    from agent.core.execution.orchestrator import QueueUnavailableError

    rt_b = RuntimeBundle(
        mode="local",
        queue=BoomQ(),
        event_bus=InProcessEventBus(),
        run_control=RunRegistry(),
        store=store,
        checkpointer=object(),
    )
    try:
        accept_and_dispatch(
            thread_id="fail-1",
            repo_url="https://gitee.com/msb-goldbin/ai_coding.git",
            prompt="写一个排序算法",
            runtime=rt_b,
        )
        raise AssertionError("expected QueueUnavailableError")
    except QueueUnavailableError:
        pass
    failed = store.get_latest_run("fail-1")
    assert failed is not None
    assert failed.get("finished_reason") == "enqueue_failed" or failed.get("status") == "failed"

    # 5) 取消后不调用 Agent
    agent_calls.clear()
    reg = RunRegistry()
    reg.try_begin_run("c-thread", "c-run", repo_key=None, is_write=False)
    reg.request_cancel("c-thread")
    q3 = InProcessTaskQueue()
    job_c = JobPayload("c-run", "c-thread", "coding", None, False)
    q3.enqueue(job_c)
    claimed = q3.claim(timeout=0.5)
    assert claimed is not None
    rt_cancel = RuntimeBundle(
        mode="local",
        queue=q3,
        event_bus=InProcessEventBus(),
        run_control=reg,
        store=store,
        checkpointer=object(),
    )
    from agent.core.execution.orchestrator import process_claimed_job

    process_claimed_job(claimed, runtime=rt_cancel)
    assert agent_calls == []

    print("verify_worker_runtime: ok")


if __name__ == "__main__":
    main()
