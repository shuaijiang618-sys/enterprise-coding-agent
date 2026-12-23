"""Redis Stream 事件总线（plan D6）：键 agent:events:{run_id}。"""

from __future__ import annotations

import json
import logging
from typing import Any, Iterator

logger = logging.getLogger(__name__)


def _stream_key(run_id: str) -> str:
    return f"agent:events:{run_id}"


class RedisEventBus:
    """XADD / XREAD 按 run 续推。"""

    def __init__(self, redis_url: str) -> None:
        try:
            import redis
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "REDIS 客户端未安装；请 pip install 'lx-aicoding-course[external]'"
            ) from exc
        self._redis = redis.Redis.from_url(redis_url, decode_responses=True)

    def publish(self, run_id: str, event: dict[str, Any]) -> None:
        try:
            payload = {k: (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) for k, v in event.items()}
            if "event" not in payload and "type" in event:
                payload["event"] = str(event["type"])
            self._redis.xadd(_stream_key(run_id), payload)
        except Exception:
            logger.exception("redis_event_publish_failed run_id=%s", run_id)
            raise

    def subscribe(
        self, run_id: str, last_id: str | None = "0", *, limit: int | None = None
    ) -> Iterator[dict[str, Any]]:
        start = last_id if last_id not in (None, "") else "0"
        count = limit or 100
        rows = self._redis.xread({_stream_key(run_id): start}, count=count, block=1)
        out: list[dict[str, Any]] = []
        if not rows:
            return iter(out)
        for _key, messages in rows:
            for msg_id, fields in messages:
                item = dict(fields)
                item["id"] = msg_id
                out.append(item)
        return iter(out)
