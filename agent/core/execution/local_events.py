"""进程内事件总线（plan D6 local）。"""

from __future__ import annotations

import threading
from typing import Any, Iterator


class InProcessEventBus:
    """按 run_id 扇出；事件带递增 id 字符串。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._seq: dict[str, int] = {}

    def publish(self, run_id: str, event: dict[str, Any]) -> None:
        with self._lock:
            seq = self._seq.get(run_id, 0) + 1
            self._seq[run_id] = seq
            payload = dict(event)
            payload.setdefault("id", str(seq))
            self._events.setdefault(run_id, []).append(payload)

    def subscribe(
        self, run_id: str, last_id: str | None = "0", *, limit: int | None = None
    ) -> Iterator[dict[str, Any]]:
        try:
            after = int(last_id or "0")
        except ValueError:
            after = 0
        with self._lock:
            items = list(self._events.get(run_id, []))
        out: list[dict[str, Any]] = []
        for item in items:
            try:
                eid = int(item.get("id", "0"))
            except ValueError:
                eid = 0
            if eid > after:
                out.append(item)
        if limit is not None:
            out = out[:limit]
        return iter(out)
