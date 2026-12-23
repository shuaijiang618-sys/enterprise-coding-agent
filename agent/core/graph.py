from __future__ import annotations

from agent.core.persistence import make_langgraph_store
from agent.core.settings import LANGGRAPH_STORE_DB_PATH
from agent.core.task_intent import TaskKind

_langgraph_store = None


def get_store():
    """获取业务 Store（经 wiring；local=SQLite，external=Postgres）。"""

    from agent.core.execution.wiring import get_runtime

    return get_runtime().store


def get_checkpointer():
    """获取 checkpointer（经 wiring / build_runtime）。"""

    from agent.core.execution.wiring import get_runtime

    return get_runtime().checkpointer


def get_langgraph_store():
    """获取 DeepAgents StoreBackend 使用的 LangGraph SQLite Store。

    Repo Memory 本 MVP 仍固定 SQLite（plan D10）。
    """

    global _langgraph_store
    if _langgraph_store is None:
        _langgraph_store = make_langgraph_store(LANGGRAPH_STORE_DB_PATH)
    return _langgraph_store


def build_agent(thread_id: str, task_kind: TaskKind = "coding"):
    """构建一个绑定 thread_id 的 DeepAgent 兼容入口。"""

    from agent.server import get_agent

    return get_agent(
        {
            "configurable": {
                "thread_id": thread_id,
                "task_kind": task_kind,
                "__is_for_execution__": True,
            }
        }
    )
