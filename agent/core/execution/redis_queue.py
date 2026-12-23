"""Redis 可靠任务队列（plan D4/D5；BRPOPLPUSH）。"""

from __future__ import annotations

import json
import logging
from typing import Any

from agent.core.execution.ports import JobPayload
from agent.core.settings import WORKER_CLAIM_TTL_SEC

logger = logging.getLogger(__name__)

JOBS_KEY = "agent:jobs"
PROCESSING_KEY = "agent:jobs:processing"


def _claim_key(run_id: str) -> str:
    return f"claim:{run_id}"


def _job_to_json(job: JobPayload) -> str:
    return json.dumps(
        {
            "run_id": job.run_id,
            "thread_id": job.thread_id,
            "task_kind": job.task_kind,
            "repo_key": job.repo_key,
            "is_write": job.is_write,
        },
        ensure_ascii=False,
    )


def _job_from_json(raw: str | bytes) -> JobPayload:
    data = json.loads(raw)
    return JobPayload(
        run_id=str(data["run_id"]),
        thread_id=str(data["thread_id"]),
        task_kind=str(data["task_kind"]),
        repo_key=data.get("repo_key"),
        is_write=bool(data.get("is_write")),
    )


class RedisTaskQueue:
    """Redis List 主队列 + processing；领取原语 BRPOPLPUSH。"""

    def __init__(self, redis_url: str, *, claim_ttl_sec: int | None = None) -> None:
        try:
            import redis
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "REDIS 客户端未安装；请 pip install 'lx-aicoding-course[external]'"
            ) from exc
        self._redis = redis.Redis.from_url(redis_url, decode_responses=True)
        self._claim_ttl = int(claim_ttl_sec or WORKER_CLAIM_TTL_SEC)

    def enqueue(self, job: JobPayload) -> None:
        self._redis.lpush(JOBS_KEY, _job_to_json(job))

    def try_acquire_run(self, run_id: str) -> bool:
        ok = self._redis.set(_claim_key(run_id), "1", nx=True, ex=self._claim_ttl)
        return bool(ok)

    def renew_claim(self, run_id: str) -> None:
        self._redis.expire(_claim_key(run_id), self._claim_ttl)

    def claim(self, timeout: float | None = None) -> JobPayload | None:
        # BRPOPLPUSH：主队列 -> processing
        wait = 1 if timeout is None else max(1, int(timeout))
        raw = self._redis.brpoplpush(JOBS_KEY, PROCESSING_KEY, timeout=wait)
        if raw is None:
            return None
        job = _job_from_json(raw)
        if not self.try_acquire_run(job.run_id):
            self.ack(job, duplicate=True)
            return self.claim(timeout=0)
        return job

    def ack(self, job: JobPayload, *, duplicate: bool = False) -> None:
        payload = _job_to_json(job)
        self._redis.lrem(PROCESSING_KEY, 1, payload)
        if not duplicate:
            self._redis.delete(_claim_key(job.run_id))

    def fail(self, job: JobPayload, reason: str) -> None:
        logger.warning("redis_queue_fail run_id=%s reason=%s", job.run_id, reason)
        self.ack(job, duplicate=False)
