"""受理编排：锁 → Store → 入队/短路径（plan D2/D3/D16/D21/D23/D24）。"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

from agent.core.execution.ports import JobPayload
from agent.core.execution.wiring import RuntimeBundle, get_runtime
from agent.core.run_control import RunConflictError
from agent.core.task_intent import classify_task_kind, is_read_only_task

logger = logging.getLogger(__name__)


class QueueUnavailableError(Exception):
    """入队失败；映射 HTTP 503 code=queue_unavailable。"""

    code = "queue_unavailable"

    def __init__(self, message: str = "任务队列不可用") -> None:
        self.message = message
        super().__init__(message)


@dataclass
class AcceptResult:
    run_id: str
    thread_id: str
    short_path: bool
    task_kind: str
    repo_url: str
    prompt: str


def accept_and_dispatch(
    *,
    thread_id: str,
    repo_url: str,
    prompt: str,
    runtime: RuntimeBundle | None = None,
) -> AcceptResult:
    """长任务：try_begin → queued → enqueue；sync/inspect：short_path=True 不入队。"""

    rt = runtime or get_runtime()
    run_id = str(uuid.uuid4())
    task_kind = classify_task_kind(prompt)
    is_write = not is_read_only_task(task_kind)
    short_path = task_kind in {"sync", "inspect"}

    try:
        from agent.tools.gitee_api import parse_gitee_repo_url

        repo = parse_gitee_repo_url(repo_url)
        repo_key = f"{repo.owner}/{repo.repo}".lower()
    except Exception:
        repo_key = None

    try:
        rt.run_control.try_begin_run(
            thread_id,
            run_id,
            repo_key=repo_key,
            is_write=is_write and not short_path or is_write,
        )
    except RunConflictError:
        raise

    from agent.core.runtime import initialize_task_record

    initialize_task_record(repo_url=repo_url, prompt=prompt, thread_id=thread_id)

    if short_path:
        rt.store.record_run(run_id=run_id, thread_id=thread_id, status="running")
        rt.store.update_thread_status(thread_id, "running")
        return AcceptResult(
            run_id=run_id,
            thread_id=thread_id,
            short_path=True,
            task_kind=task_kind,
            repo_url=repo_url,
            prompt=prompt,
        )

    rt.store.record_run(run_id=run_id, thread_id=thread_id, status="queued")
    rt.store.update_thread_status(thread_id, "queued")

    job = JobPayload(
        run_id=run_id,
        thread_id=thread_id,
        task_kind=task_kind,
        repo_key=repo_key,
        is_write=is_write,
    )
    try:
        rt.queue.enqueue(job)
    except Exception as exc:
        if hasattr(rt.store, "mark_enqueue_failed"):
            rt.store.mark_enqueue_failed(run_id=run_id, thread_id=thread_id)
        else:
            rt.store.record_run(
                run_id=run_id,
                thread_id=thread_id,
                status="failed",
                finished=True,
                finished_reason="enqueue_failed",
                error="enqueue_failed",
            )
            rt.store.update_thread_status(thread_id, "failed")
        rt.run_control.end_run(run_id)
        raise QueueUnavailableError(str(exc) or "enqueue failed") from exc

    return AcceptResult(
        run_id=run_id,
        thread_id=thread_id,
        short_path=False,
        task_kind=task_kind,
        repo_url=repo_url,
        prompt=prompt,
    )


def process_claimed_job(job: JobPayload, *, runtime: RuntimeBundle | None = None) -> None:
    """Worker/local consumer：取消则不调 Agent；否则 run_agent_task。"""

    rt = runtime or get_runtime()
    run_id = job.run_id
    thread_id = job.thread_id

    if rt.run_control.is_cancelled(run_id) or rt.run_control.is_cancelled(thread_id):
        if hasattr(rt.store, "mark_run_cancelled"):
            rt.store.mark_run_cancelled(thread_id=thread_id, run_id=run_id, reason="cancel_before_start")
        else:
            rt.store.record_run(
                run_id=run_id,
                thread_id=thread_id,
                status="cancelled",
                finished=True,
                finished_reason="cancel_before_start",
            )
            rt.store.update_thread_status(thread_id, "cancelled")
        rt.run_control.end_run(run_id)
        rt.queue.ack(job)
        return

    thread = rt.store.get_thread(thread_id) or {}
    repo_url = str(thread.get("repo_url") or "")
    prompt = str(thread.get("user_prompt") or "")
    rt.store.record_run(run_id=run_id, thread_id=thread_id, status="running")
    rt.store.update_thread_status(thread_id, "running")

    bus = rt.event_bus

    def event_sink(event: str, data: dict[str, Any]) -> None:
        payload = dict(data)
        payload["event"] = event
        try:
            bus.publish(run_id, payload)
        except Exception:
            logger.exception("event_bus_publish_failed run_id=%s event=%s", run_id, event)

    from agent.core.runtime import run_agent_task

    try:
        run_agent_task(
            repo_url=repo_url,
            prompt=prompt,
            thread_id=thread_id,
            run_id=run_id,
            event_sink=event_sink,
        )
        bus.publish(run_id, {"event": "done"})
    except Exception as exc:
        logger.exception("process_claimed_job_failed run_id=%s", run_id)
        try:
            bus.publish(run_id, {"event": "error", "message": str(exc)})
            bus.publish(run_id, {"event": "done"})
        except Exception:
            logger.exception("event_bus_terminal_publish_failed run_id=%s", run_id)
    finally:
        rt.run_control.end_run(run_id)
        rt.queue.ack(job)
