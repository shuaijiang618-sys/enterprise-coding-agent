"""Redis 分布式 RunControl（plan D11/D13/D15）。"""

from __future__ import annotations

import logging
from typing import Any

from agent.core.run_control import ActiveRun, RunConflictError
from agent.core.settings import WORKER_CLAIM_TTL_SEC, WORKER_HEARTBEAT_SEC

logger = logging.getLogger(__name__)


def _thread_lock(thread_id: str) -> str:
    return f"{RedisRunControl.THREAD_PREFIX}{thread_id}"


def _repo_lock(repo_key: str) -> str:
    return f"{RedisRunControl.REPO_PREFIX}{repo_key}"


def _cancel_key(run_id: str) -> str:
    return f"{RedisRunControl.CANCEL_PREFIX}{run_id}"


class RedisRunControl:
    """跨进程会话锁 / 仓写锁 / 取消旗标。"""

    THREAD_PREFIX = "lock:thread:"
    REPO_PREFIX = "lock:repo-write:"
    CANCEL_PREFIX = "cancel:"

    def __init__(self, redis_url: str, *, ttl_sec: int | None = None) -> None:
        try:
            import redis
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "REDIS 客户端未安装；请 pip install 'lx-aicoding-course[external]'"
            ) from exc
        self._redis = redis.Redis.from_url(redis_url, decode_responses=True)
        self._ttl = int(ttl_sec or WORKER_CLAIM_TTL_SEC)
        self._heartbeat = WORKER_HEARTBEAT_SEC
        self._meta: dict[str, dict[str, Any]] = {}

    def try_begin_run(
        self,
        thread_id: str,
        run_id: str,
        *,
        repo_key: str | None,
        is_write: bool,
    ) -> ActiveRun:
        if not self._redis.set(_thread_lock(thread_id), run_id, nx=True, ex=self._ttl):
            raise RunConflictError(
                "thread_busy",
                "当前会话已有任务正在执行，请等待结束或先停止后再试",
            )
        normalized = (repo_key or "").strip().removesuffix(".git").strip().strip("/").lower() or None
        write = bool(is_write and normalized)
        if write and normalized:
            if not self._redis.set(_repo_lock(normalized), run_id, nx=True, ex=self._ttl):
                self._redis.delete(_thread_lock(thread_id))
                raise RunConflictError(
                    "repo_write_busy",
                    "该仓库正被其他任务写入，请等待其结束后再试",
                )
        self._meta[run_id] = {
            "thread_id": thread_id,
            "repo_key": normalized,
            "is_write": write,
        }
        return ActiveRun(
            run_id=run_id,
            thread_id=thread_id,
            repo_key=normalized,
            is_write=write,
        )

    def renew(self, run_id: str) -> None:
        meta = self._meta.get(run_id)
        if not meta:
            return
        self._redis.expire(_thread_lock(meta["thread_id"]), self._ttl)
        if meta.get("is_write") and meta.get("repo_key"):
            self._redis.expire(_repo_lock(meta["repo_key"]), self._ttl)
        _ = self._heartbeat

    def end_run(self, run_id: str) -> None:
        meta = self._meta.pop(run_id, None)
        if meta is None:
            # best-effort: scan not available; caller should pass known ids
            return
        self._redis.delete(_thread_lock(meta["thread_id"]))
        if meta.get("is_write") and meta.get("repo_key"):
            owner = self._redis.get(_repo_lock(meta["repo_key"]))
            if owner == run_id:
                self._redis.delete(_repo_lock(meta["repo_key"]))
        self._redis.delete(_cancel_key(run_id))

    def request_cancel(self, thread_id: str) -> bool:
        # find run_id from thread lock value
        run_id = self._redis.get(_thread_lock(thread_id))
        if not run_id:
            return False
        self._redis.set(_cancel_key(str(run_id)), "1", ex=self._ttl * 4)
        return True

    def is_cancelled(self, run_id_or_thread_id: str) -> bool:
        if self._redis.get(_cancel_key(run_id_or_thread_id)):
            return True
        run_id = self._redis.get(_thread_lock(run_id_or_thread_id))
        if run_id and self._redis.get(_cancel_key(str(run_id))):
            return True
        return False
