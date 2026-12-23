"""进程内任务队列（plan D4/D5 local）。"""

from __future__ import annotations

import queue
import threading
import time
from typing import Set

from agent.core.execution.ports import JobPayload


class InProcessTaskQueue:
    """内存队列 + run_id 执行互斥。"""

    def __init__(self) -> None:
        self._q: queue.Queue[JobPayload] = queue.Queue()
        self._lock = threading.Lock()
        self._claimed: Set[str] = set()
        self._processing: dict[str, JobPayload] = {}

    def enqueue(self, job: JobPayload) -> None:
        self._q.put(job)

    def try_acquire_run(self, run_id: str) -> bool:
        with self._lock:
            if run_id in self._claimed:
                return False
            self._claimed.add(run_id)
            return True

    def release_run(self, run_id: str) -> None:
        with self._lock:
            self._claimed.discard(run_id)

    def claim(self, timeout: float | None = None) -> JobPayload | None:
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        while True:
            remaining = None
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
            try:
                job = self._q.get(timeout=0.05 if remaining is None else min(0.05, remaining))
            except queue.Empty:
                if deadline is not None and time.monotonic() >= deadline:
                    return None
                continue
            if not self.try_acquire_run(job.run_id):
                self.ack(job, duplicate=True)
                continue
            with self._lock:
                self._processing[job.run_id] = job
            return job

    def ack(self, job: JobPayload, *, duplicate: bool = False) -> None:
        with self._lock:
            self._processing.pop(job.run_id, None)
        if not duplicate:
            self.release_run(job.run_id)

    def fail(self, job: JobPayload, reason: str) -> None:
        _ = reason
        self.ack(job, duplicate=False)
