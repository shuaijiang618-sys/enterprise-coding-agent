"""进程内任务运行控制：会话互斥、仓库写互斥、协作式取消。

local 模式下 RunRegistry 即 RunControlPort 实现（plan D11/D19）。
external 模式由 RedisRunControl 承担跨进程锁；本模块语义保持与 P0 一致。
Business Store 只负责展示态与崩溃调和，不当分布式锁。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Literal


ConflictCode = Literal["thread_busy", "repo_write_busy"]


class RunConflictError(Exception):
    """启动新运行时的互斥冲突。"""

    def __init__(self, code: ConflictCode, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class AgentRunCancelled(Exception):
    """协作式取消；由 streaming/runtime 抛出并转为 cancelled 终态。"""


@dataclass
class ActiveRun:
    run_id: str
    thread_id: str
    repo_key: str | None
    is_write: bool
    cancel_event: threading.Event = field(default_factory=threading.Event)


class RunRegistry:
    """进程内 active run 登记表。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_thread: dict[str, ActiveRun] = {}
        self._by_run: dict[str, ActiveRun] = {}
        self._repo_write_owner: dict[str, str] = {}  # repo_key -> run_id

    def try_begin_run(
        self,
        thread_id: str,
        run_id: str,
        *,
        repo_key: str | None,
        is_write: bool,
    ) -> ActiveRun:
        """尝试登记一轮运行；冲突时抛 RunConflictError。"""

        with self._lock:
            if thread_id in self._by_thread:
                raise RunConflictError(
                    "thread_busy",
                    "当前会话已有任务正在执行，请等待结束或先停止后再试",
                )

            normalized_repo = _normalize_repo_key(repo_key) if repo_key else None
            if is_write and normalized_repo:
                owner = self._repo_write_owner.get(normalized_repo)
                if owner is not None:
                    raise RunConflictError(
                        "repo_write_busy",
                        "该仓库正被其他任务写入，请等待其结束后再试",
                    )

            active = ActiveRun(
                run_id=run_id,
                thread_id=thread_id,
                repo_key=normalized_repo,
                is_write=bool(is_write and normalized_repo),
            )
            self._by_thread[thread_id] = active
            self._by_run[run_id] = active
            if active.is_write and active.repo_key:
                self._repo_write_owner[active.repo_key] = run_id
            return active

    def upgrade_to_write(self, run_id: str, repo_key: str) -> None:
        """将已登记的只读/非写运行升级为占仓库写槽。"""

        with self._lock:
            active = self._by_run.get(run_id)
            if active is None:
                raise RunConflictError("thread_busy", "当前运行已结束，无法升级为写任务")

            key = _normalize_repo_key(repo_key)
            owner = self._repo_write_owner.get(key)
            if owner is not None and owner != run_id:
                raise RunConflictError(
                    "repo_write_busy",
                    "该仓库正被其他任务写入，请等待其结束后再试",
                )

            if active.is_write and active.repo_key and active.repo_key != key:
                # 释放旧写槽（极少见：同 run 换仓）
                if self._repo_write_owner.get(active.repo_key) == run_id:
                    del self._repo_write_owner[active.repo_key]

            active.repo_key = key
            active.is_write = True
            self._repo_write_owner[key] = run_id

    def downgrade_write(self, run_id: str) -> None:
        """释放写槽，保留会话槽（例如 coding 入口改为 planning）。"""

        with self._lock:
            active = self._by_run.get(run_id)
            if active is None:
                return
            if active.is_write and active.repo_key:
                if self._repo_write_owner.get(active.repo_key) == run_id:
                    del self._repo_write_owner[active.repo_key]
            active.is_write = False

    def request_cancel(self, thread_id: str) -> bool:
        """对会话当前 active run 置取消旗标；无 active 返回 False。"""

        with self._lock:
            active = self._by_thread.get(thread_id)
            if active is None:
                return False
            active.cancel_event.set()
            return True

    def is_cancelled(self, run_id_or_thread_id: str) -> bool:
        """按 run_id 或 thread_id 查询是否已请求取消。"""

        with self._lock:
            active = self._by_run.get(run_id_or_thread_id) or self._by_thread.get(run_id_or_thread_id)
            if active is None:
                return False
            return active.cancel_event.is_set()

    def end_run(self, run_id: str) -> None:
        """移除登记并释放会话槽与写槽。"""

        with self._lock:
            active = self._by_run.pop(run_id, None)
            if active is None:
                return
            current = self._by_thread.get(active.thread_id)
            if current is not None and current.run_id == run_id:
                del self._by_thread[active.thread_id]
            if active.is_write and active.repo_key:
                if self._repo_write_owner.get(active.repo_key) == run_id:
                    del self._repo_write_owner[active.repo_key]

    def get_active(self, thread_id: str) -> ActiveRun | None:
        with self._lock:
            return self._by_thread.get(thread_id)

    def clear(self) -> None:
        """测试或进程启动调和时清空全部登记。"""

        with self._lock:
            self._by_thread.clear()
            self._by_run.clear()
            self._repo_write_owner.clear()


def _normalize_repo_key(repo_key: str) -> str:
    text = (repo_key or "").strip().removesuffix(".git").strip().strip("/")
    return text.lower()


_REGISTRY: RunRegistry | None = None
_REGISTRY_LOCK = threading.Lock()


def get_run_registry() -> RunRegistry:
    """进程内单例 Registry。"""

    global _REGISTRY
    with _REGISTRY_LOCK:
        if _REGISTRY is None:
            _REGISTRY = RunRegistry()
        return _REGISTRY
