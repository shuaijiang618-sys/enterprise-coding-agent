from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


def make_checkpointer(db_path: Path | None = None, *, database_url: str | None = None) -> Any:
    """创建 checkpointer：local=SqliteSaver；external=Postgres（CHECKPOINT_DATABASE_URL）。

    Repo Memory / LangGraph Store 不在此迁 PG（plan D10）。
    """

    url = (database_url or "").strip()
    if url:
        try:
            from langgraph.checkpoint.postgres import PostgresSaver  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Postgres checkpointer 不可用；请 pip install "
                "'lx-aicoding-course[external]' 并确保 langgraph Postgres saver 可用"
            ) from exc
        if hasattr(PostgresSaver, "from_conn_string"):
            cm = PostgresSaver.from_conn_string(url)
            saver = cm.__enter__() if hasattr(cm, "__enter__") else cm
            if hasattr(saver, "setup"):
                saver.setup()
            return saver
        saver = PostgresSaver(url)  # type: ignore[call-arg]
        if hasattr(saver, "setup"):
            saver.setup()
        return saver

    if db_path is None:
        raise ValueError("make_checkpointer 需要 db_path 或 database_url")
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
    except ImportError:
        # 教学/契约环境可能未装 langgraph；返回可区分的 stub，不与 Store 混用。
        class _SqliteSaverStub:
            backend = "sqlite_stub"

        return _SqliteSaverStub()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()
    return saver


def make_langgraph_store(db_path: Path) -> Any:
    """创建 DeepAgents StoreBackend 使用的 LangGraph SQLite Store。

    该数据库只负责 `/memories/...` 这类长期记忆文件的底层持久化。
    表结构、文件内容格式和读写协议都由 LangGraph Store 管理，项目代码只负责
    提供数据库路径和复用同一个 store 实例。
    """

    try:
        from langgraph.store.sqlite import SqliteStore
    except ImportError:
        class _SqliteStoreStub:
            backend = "langgraph_store_stub"

        return _SqliteStoreStub()

    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False, isolation_level=None)
    store = SqliteStore(conn)
    store.setup()
    return store
