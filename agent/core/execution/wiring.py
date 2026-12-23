"""按 RUNTIME_MODE 装配 Queue/EventBus/RunControl/Store/Checkpointer（plan D1/D19/D25）。"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from agent.core.execution.local_events import InProcessEventBus
from agent.core.execution.local_queue import InProcessTaskQueue
from agent.core.persistence import make_checkpointer
from agent.core.run_control import RunRegistry, get_run_registry
from agent.core.settings import (
    CHECKPOINT_DATABASE_URL,
    CHECKPOINT_DB_PATH,
    REDIS_URL,
    RUNTIME_MODE,
    STORE_DATABASE_URL,
    STORE_DB_PATH,
)
from agent.store import LocalSqliteStore


@dataclass
class RuntimeBundle:
    mode: str
    queue: Any
    event_bus: Any
    run_control: Any
    store: Any
    checkpointer: Any


_RUNTIME: RuntimeBundle | None = None
_RUNTIME_LOCK = threading.Lock()


def _db_name(url: str) -> str:
    path = urlparse(url).path or ""
    return path.lstrip("/").split("?")[0]


def build_runtime(*, force_reload: bool = False) -> RuntimeBundle:
    """装配运行时；local 默认；external 校验 URL/分库/依赖。"""

    global _RUNTIME
    with _RUNTIME_LOCK:
        if _RUNTIME is not None and not force_reload:
            return _RUNTIME

        mode = RUNTIME_MODE
        if mode == "external":
            if not REDIS_URL or not STORE_DATABASE_URL or not CHECKPOINT_DATABASE_URL:
                raise RuntimeError(
                    "RUNTIME_MODE=external 需要 REDIS_URL、STORE_DATABASE_URL、CHECKPOINT_DATABASE_URL"
                )
            if _db_name(STORE_DATABASE_URL) == _db_name(CHECKPOINT_DATABASE_URL):
                raise RuntimeError(
                    "STORE_DATABASE_URL 与 CHECKPOINT_DATABASE_URL 的 database 名必须不同（plan D9）"
                )
            try:
                from agent.core.execution.redis_events import RedisEventBus
                from agent.core.execution.redis_queue import RedisTaskQueue
                from agent.core.execution.redis_run_control import RedisRunControl
                from agent.store.postgres_store import PostgresStore
            except ImportError as exc:
                raise RuntimeError(
                    "external 依赖缺失；请 pip install 'lx-aicoding-course[external]'"
                ) from exc

            bundle = RuntimeBundle(
                mode=mode,
                queue=RedisTaskQueue(REDIS_URL),
                event_bus=RedisEventBus(REDIS_URL),
                run_control=RedisRunControl(REDIS_URL),
                store=PostgresStore(STORE_DATABASE_URL),
                checkpointer=make_checkpointer(database_url=CHECKPOINT_DATABASE_URL),
            )
        else:
            bundle = RuntimeBundle(
                mode="local",
                queue=InProcessTaskQueue(),
                event_bus=InProcessEventBus(),
                run_control=get_run_registry(),
                store=LocalSqliteStore(STORE_DB_PATH),
                checkpointer=make_checkpointer(CHECKPOINT_DB_PATH),
            )

        _RUNTIME = bundle
        return bundle


def get_runtime() -> RuntimeBundle:
    return build_runtime()
