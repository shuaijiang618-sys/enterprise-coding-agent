"""观测载荷脱敏与摘要（plan D9/D10）。"""

from __future__ import annotations

import json
import re
from typing import Any

from agent.core.settings import LANGFUSE_SUMMARY_MAX_CHARS
from agent.env_utils import get_env

_TRUNCATE_SUFFIX = "\n…[truncated]"

# Bearer / sk- / api_key= / token= 赋值片段
_SENSITIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)Bearer\s+\S+"),
    re.compile(r"sk-[A-Za-z0-9\-_]{8,}"),
    re.compile(r"(?i)(api[_-]?key\s*=\s*)([^\s&;\"']+)"),
    re.compile(r"(?i)(token\s*=\s*)([^\s&;\"']+)"),
)


def _mask_token(text: str) -> str:
    """与 `agent.tools.gitee_api.mask_token` 同语义；优先调用原函数，失败则本地等价实现。"""

    try:
        from agent.tools.gitee_api import mask_token as _orig

        return _orig(text)
    except Exception:
        masked = text
        for token_name in ("GITEE_TOKEN", "SCM_GITEE_TOKEN"):
            token = get_env(token_name).strip()
            if token:
                masked = masked.replace(token, "***")
        return masked


def summarize_for_trace(value: Any) -> str:
    """将任意值转为可写入观测侧的脱敏摘要字符串。"""

    try:
        if isinstance(value, str):
            text = value
        else:
            try:
                text = json.dumps(value, ensure_ascii=False, default=str)
            except Exception:
                text = str(value)

        text = _mask_token(text)
        for pattern in _SENSITIVE_PATTERNS:
            if pattern.groups >= 2:
                text = pattern.sub(r"\1***", text)
            else:
                text = pattern.sub("***", text)

        max_chars = LANGFUSE_SUMMARY_MAX_CHARS
        if len(text) > max_chars:
            keep = max(0, max_chars)
            text = text[:keep] + _TRUNCATE_SUFFIX
        return text
    except Exception:
        return "[redacted]"
