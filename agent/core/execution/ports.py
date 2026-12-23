"""Runtime 端口：任务队列 / 事件总线 / 运行控制（plan D4/D5/D6/D11/D21）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Iterator, Protocol, runtime_checkable


@dataclass(frozen=True)
class JobPayload:
    """队列消息载荷；仅含 id 字段，正文在 Store（D21）。"""

    run_id: str
    thread_id: str
    task_kind: str
    repo_key: str | None
    is_write: bool


@runtime_checkable
class TaskQueue(Protocol):
    def enqueue(self, job: JobPayload) -> None: ...

    def claim(self, timeout: float | None = None) -> JobPayload | None: ...

    def ack(self, job: JobPayload, *, duplicate: bool = False) -> None: ...

    def fail(self, job: JobPayload, reason: str) -> None: ...


@runtime_checkable
class EventBus(Protocol):
    def publish(self, run_id: str, event: dict[str, Any]) -> None: ...

    def subscribe(
        self, run_id: str, last_id: str | None = "0", *, limit: int | None = None
    ) -> Iterable[dict[str, Any]] | Iterator[dict[str, Any]]: ...


@runtime_checkable
class RunControlPort(Protocol):
    def try_begin_run(
        self,
        thread_id: str,
        run_id: str,
        *,
        repo_key: str | None,
        is_write: bool,
    ) -> Any: ...

    def end_run(self, run_id: str) -> None: ...

    def request_cancel(self, thread_id: str) -> bool: ...

    def is_cancelled(self, run_id_or_thread_id: str) -> bool: ...
