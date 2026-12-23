"""中间件装配声明表（plan D1–D3；生产 overrides 为空）。

Future: tenant > task_kind > default
resolve_entries(task_kind, tenant_id=None)
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ConfigEntry:
    name: str
    enabled: bool
    order: int


@dataclass(frozen=True)
class ConfigOverride:
    name: str
    enabled: bool | None = None
    order: int | None = None


DEFAULT_ENTRIES: list[ConfigEntry] = [
    ConfigEntry("context_injection", True, 10),
    ConfigEntry("message_sanitize", True, 20),
    ConfigEntry("tool_sanitize", True, 30),
    ConfigEntry("context_budget", True, 40),
    ConfigEntry("summarization", True, 50),
    ConfigEntry("model_call_limit", True, 60),
    ConfigEntry("tool_error", True, 70),
    ConfigEntry("memory_update", True, 80),
]

TASK_KIND_OVERRIDES: dict[str, list[ConfigOverride]] = {}
