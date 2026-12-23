"""出站允许集（plan D11/D12）。"""

from __future__ import annotations

import os
from urllib.parse import urlparse

from agent.core.settings import EGRESS_ALLOWLIST, EGRESS_ALLOWLIST_REPLACE

EGRESS_DENIED = "egress_denied"
EGRESS_UPSTREAM_ERROR = "egress_upstream_error"

_ZHIPU_HOSTS = (
    "open.bigmodel.cn",
    "api.zhipuai.cn",
)


def _default_hosts() -> set[str]:
    hosts = {"gitee.com", "www.gitee.com"}
    hosts.update(_ZHIPU_HOSTS)
    for key in (
        "OPENAI_BASE_URL",
        "DEEPSEEK_BASE_URL",
        "LLM_BASE_URL",
        "MODEL_BASE_URL",
    ):
        raw = os.environ.get(key, "").strip()
        if not raw:
            continue
        try:
            host = urlparse(raw if "://" in raw else f"https://{raw}").hostname
        except Exception:
            host = None
        if host:
            hosts.add(host.lower())
    # 常见 DeepSeek 默认
    hosts.add("api.deepseek.com")
    return hosts


def _csv_hosts(raw: str) -> set[str]:
    out: set[str] = set()
    for part in (raw or "").split(","):
        h = part.strip().lower().lstrip(".")
        if h:
            out.add(h)
    return out


def _match(host: str, pattern: str) -> bool:
    host = host.lower().rstrip(".")
    pattern = pattern.lower().rstrip(".")
    if pattern.startswith("*."):
        suffix = pattern[1:]  # .example.com
        return host.endswith(suffix) or host == pattern[2:]
    return host == pattern


def is_host_allowed(host: str) -> bool:
    """判断目标 host 是否在出站允许集。"""

    host = (host or "").strip().lower().rstrip(".")
    if not host:
        return False
    if EGRESS_ALLOWLIST_REPLACE:
        patterns = _csv_hosts(EGRESS_ALLOWLIST)
    else:
        patterns = set(_default_hosts())
        # 默认含 *.gitee.com
        patterns.add("*.gitee.com")
        patterns |= _csv_hosts(EGRESS_ALLOWLIST)
    for p in patterns:
        if _match(host, p):
            return True
    return False
