"""Worker 入口：claim → 取消检查 → run_agent_task → ack；周期收割。"""

from __future__ import annotations

import logging
import time

from agent.core.execution.orchestrator import process_claimed_job
from agent.core.execution.wiring import get_runtime
from agent.core.settings import WORKER_HEARTBEAT_SEC
from agent.env_utils import load_environment

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("agent.worker")


def _reconcile_loop(runtime, stop_flag: dict) -> None:
    while not stop_flag.get("stop"):
        try:
            n = runtime.store.reconcile_stale_runs()
            if n:
                logger.info("worker_reconcile count=%s", n)
        except Exception:
            logger.exception("worker_reconcile_failed")
        time.sleep(max(5, WORKER_HEARTBEAT_SEC))


def main() -> None:
    load_environment()
    runtime = get_runtime()
    logger.info("worker_started mode=%s", runtime.mode)
    stop_flag = {"stop": False}
    import threading

    threading.Thread(target=_reconcile_loop, args=(runtime, stop_flag), daemon=True).start()

    while True:
        job = runtime.queue.claim(timeout=1.0)
        if job is None:
            continue
        logger.info("claimed run_id=%s thread_id=%s", job.run_id, job.thread_id)
        if hasattr(runtime.run_control, "renew"):
            runtime.run_control.renew(job.run_id)
        process_claimed_job(job, runtime=runtime)


if __name__ == "__main__":
    main()
