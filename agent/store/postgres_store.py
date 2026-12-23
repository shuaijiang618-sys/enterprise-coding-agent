"""PostgreSQL Business Store（plan D8/D9/D23）；与 LocalSqliteStore 关键方法面对齐。"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class PostgresStore:
    """外置业务 Store；连接 STORE_DATABASE_URL。"""

    def __init__(self, database_url: str) -> None:
        if not database_url or not str(database_url).strip():
            raise ValueError("STORE_DATABASE_URL 不能为空")
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "psycopg 未安装；请 pip install 'lx-aicoding-course[external]'"
            ) from exc
        self.database_url = database_url.strip()
        self._lock = threading.RLock()
        self._psycopg = psycopg
        self._dict_row = dict_row
        self._conn = psycopg.connect(self.database_url, row_factory=dict_row)
        self._conn.autocommit = False
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS threads (
                      thread_id TEXT PRIMARY KEY,
                      title TEXT,
                      user_prompt TEXT,
                      repo_url TEXT,
                      repo_owner TEXT,
                      repo_name TEXT,
                      branch_name TEXT,
                      pr_url TEXT,
                      latest_run_status TEXT NOT NULL,
                      created_at TEXT NOT NULL,
                      updated_at TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS runs (
                      run_id TEXT PRIMARY KEY,
                      thread_id TEXT NOT NULL,
                      status TEXT NOT NULL,
                      started_at TEXT,
                      finished_at TEXT,
                      error TEXT,
                      cancel_requested_at TEXT,
                      finished_reason TEXT
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS run_events (
                      id TEXT PRIMARY KEY,
                      thread_id TEXT NOT NULL,
                      kind TEXT NOT NULL,
                      title TEXT NOT NULL,
                      status TEXT NOT NULL,
                      detail TEXT,
                      created_at TEXT NOT NULL,
                      updated_at TEXT NOT NULL
                    )
                    """
                )
            self._conn.commit()

    def upsert_thread(
        self,
        *,
        thread_id: str,
        title: str,
        repo_url: str | None = None,
        repo_owner: str | None = None,
        repo_name: str | None = None,
        branch_name: str | None = None,
        pr_url: str | None = None,
        user_prompt: str | None = None,
        latest_run_status: str = "pending",
    ) -> None:
        with self._lock:
            now = utc_now()
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO threads (
                      thread_id, title, user_prompt, repo_url, repo_owner, repo_name,
                      branch_name, pr_url, latest_run_status, created_at, updated_at
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (thread_id) DO UPDATE SET
                      user_prompt=COALESCE(EXCLUDED.user_prompt, threads.user_prompt),
                      repo_url=COALESCE(EXCLUDED.repo_url, threads.repo_url),
                      repo_owner=COALESCE(EXCLUDED.repo_owner, threads.repo_owner),
                      repo_name=COALESCE(EXCLUDED.repo_name, threads.repo_name),
                      branch_name=COALESCE(EXCLUDED.branch_name, threads.branch_name),
                      pr_url=COALESCE(EXCLUDED.pr_url, threads.pr_url),
                      latest_run_status=EXCLUDED.latest_run_status,
                      updated_at=EXCLUDED.updated_at
                    """,
                    (
                        thread_id,
                        title,
                        user_prompt,
                        repo_url,
                        repo_owner,
                        repo_name,
                        branch_name,
                        pr_url,
                        latest_run_status,
                        now,
                        now,
                    ),
                )
            self._conn.commit()

    def get_thread(self, thread_id: str) -> dict[str, Any] | None:
        with self._lock:
            with self._conn.cursor() as cur:
                cur.execute("SELECT * FROM threads WHERE thread_id = %s", (thread_id,))
                row = cur.fetchone()
                return dict(row) if row else None

    def update_thread_status(
        self,
        thread_id: str,
        status: str,
        *,
        pr_url: str | None = None,
        branch_name: str | None = None,
    ) -> None:
        with self._lock:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE threads
                    SET latest_run_status = %s,
                        pr_url = COALESCE(%s, pr_url),
                        branch_name = COALESCE(%s, branch_name),
                        updated_at = %s
                    WHERE thread_id = %s
                    """,
                    (status, pr_url, branch_name, utc_now(), thread_id),
                )
            self._conn.commit()

    def record_run(
        self,
        *,
        run_id: str,
        thread_id: str,
        status: str,
        error: str | None = None,
        finished: bool = False,
        cancel_requested_at: str | None = None,
        finished_reason: str | None = None,
    ) -> None:
        with self._lock:
            now = utc_now()
            finished_at = now if finished or status in {"completed", "failed", "cancelled"} else None
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO runs (
                      run_id, thread_id, status, started_at, finished_at, error,
                      cancel_requested_at, finished_reason
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (run_id) DO UPDATE SET
                      status=EXCLUDED.status,
                      finished_at=COALESCE(EXCLUDED.finished_at, runs.finished_at),
                      error=EXCLUDED.error,
                      cancel_requested_at=COALESCE(EXCLUDED.cancel_requested_at, runs.cancel_requested_at),
                      finished_reason=COALESCE(EXCLUDED.finished_reason, runs.finished_reason)
                    """,
                    (
                        run_id,
                        thread_id,
                        status,
                        now,
                        finished_at,
                        error,
                        cancel_requested_at,
                        finished_reason,
                    ),
                )
            self._conn.commit()

    def mark_enqueue_failed(self, *, run_id: str, thread_id: str) -> None:
        self.record_run(
            run_id=run_id,
            thread_id=thread_id,
            status="failed",
            finished=True,
            finished_reason="enqueue_failed",
            error="enqueue_failed",
        )
        self.update_thread_status(thread_id, "failed")

    def reconcile_stale_runs(self) -> int:
        from agent.core.settings import JOB_UNCLAIMED_TIMEOUT_SEC

        active = ("running", "pushed", "pr_created", "queued")
        with self._lock:
            now = utc_now()
            now_dt = datetime.now(UTC)
            with self._conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT thread_id, latest_run_status, updated_at FROM threads
                    WHERE latest_run_status IN ({",".join(["%s"] * len(active))})
                    """,
                    active,
                )
                rows = cur.fetchall()
            count = 0
            for row in rows:
                thread_id = row["thread_id"]
                status = row["latest_run_status"]
                reason = "lease_expired"
                if status == "queued":
                    reason = "unclaimed_timeout"
                    try:
                        started = datetime.fromisoformat(str(row["updated_at"] or now))
                        if started.tzinfo is None:
                            started = started.replace(tzinfo=UTC)
                        if (now_dt - started).total_seconds() < JOB_UNCLAIMED_TIMEOUT_SEC:
                            continue
                    except ValueError:
                        pass
                with self._conn.cursor() as cur:
                    cur.execute(
                        "UPDATE threads SET latest_run_status=%s, updated_at=%s WHERE thread_id=%s",
                        ("failed", now, thread_id),
                    )
                    if status == "queued":
                        cur.execute(
                            """
                            UPDATE runs SET status=%s, finished_at=COALESCE(finished_at,%s),
                              finished_reason=COALESCE(finished_reason,%s), error=COALESCE(error,%s)
                            WHERE thread_id=%s AND status=%s
                            """,
                            ("failed", now, reason, reason, thread_id, "queued"),
                        )
                    else:
                        cur.execute(
                            """
                            UPDATE runs SET status=%s, finished_at=COALESCE(finished_at,%s),
                              finished_reason=COALESCE(finished_reason,%s), error=COALESCE(error,%s)
                            WHERE thread_id=%s AND status IN (%s,%s,%s)
                            """,
                            (
                                "failed",
                                now,
                                reason,
                                reason,
                                thread_id,
                                "running",
                                "pushed",
                                "pr_created",
                            ),
                        )
                count += 1
            self._conn.commit()
            return count

    def get_latest_run(self, thread_id: str) -> dict[str, Any] | None:
        with self._lock:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM runs WHERE thread_id=%s
                    ORDER BY started_at DESC NULLS LAST LIMIT 1
                    """,
                    (thread_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def add_run_event(
        self,
        *,
        event_id: str,
        thread_id: str,
        kind: str,
        title: str,
        status: str,
        detail: str | None = None,
    ) -> None:
        with self._lock:
            now = utc_now()
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO run_events (id, thread_id, kind, title, status, detail, created_at, updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (id) DO UPDATE SET
                      kind=EXCLUDED.kind, title=EXCLUDED.title, status=EXCLUDED.status,
                      detail=EXCLUDED.detail, updated_at=EXCLUDED.updated_at
                    """,
                    (event_id, thread_id, kind, title, status, detail, now, now),
                )
            self._conn.commit()

    def list_run_events(self, thread_id: str) -> list[dict[str, Any]]:
        with self._lock:
            with self._conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM run_events WHERE thread_id=%s ORDER BY created_at ASC",
                    (thread_id,),
                )
                return [dict(r) for r in cur.fetchall()]


def database_name_from_url(url: str) -> str:
    """从 URL 解析 database 名，供 wiring D9 校验。"""

    parsed = urlparse(url)
    name = (parsed.path or "").lstrip("/")
    return name.split("?")[0]
