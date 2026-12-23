"""Egress 客户端：是否强制代理与 proxy URL（plan D10/D13）。"""

from __future__ import annotations

from agent.core.settings import (
    EGRESS_FORCE,
    EGRESS_PROXY_HOST,
    EGRESS_PROXY_PORT,
    SANDBOX_MODE,
)


def egress_required() -> bool:
    return SANDBOX_MODE == "isolated" or bool(EGRESS_FORCE)


def proxy_url() -> str | None:
    if not egress_required():
        return None
    return f"http://{EGRESS_PROXY_HOST}:{EGRESS_PROXY_PORT}"
