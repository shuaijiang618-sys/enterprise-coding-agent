"""Agent middleware 包导出入口。

默认装配顺序由 registry_config / assembly 声明（P2），等价于：
1. ContextInjectionMiddleware
2. MessageSanitizeMiddleware
3. SanitizeToolInputsMiddleware
4. ContextBudgetMiddleware
5. summarization tool middleware
6. ModelCallLimitMiddleware
7. ToolErrorMiddleware
8. MemoryUpdateMiddleware

使用惰性导出，避免仅导入时强依赖重型后端。
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "ContextInjectionMiddleware",
    "MessageSanitizeMiddleware",
    "SanitizeToolInputsMiddleware",
    "ContextBudgetMiddleware",
    "ToolErrorMiddleware",
    "MemoryUpdateMiddleware",
    "build_middleware_chain",
    "resolve_entries",
    "MiddlewareAssemblyError",
]


def __getattr__(name: str) -> Any:
    if name == "ContextInjectionMiddleware":
        from agent.core.middleware.context_injection import ContextInjectionMiddleware

        return ContextInjectionMiddleware
    if name == "MessageSanitizeMiddleware":
        from agent.core.middleware.message_sanitize import MessageSanitizeMiddleware

        return MessageSanitizeMiddleware
    if name == "SanitizeToolInputsMiddleware":
        from agent.core.middleware.tool_sanitize import SanitizeToolInputsMiddleware

        return SanitizeToolInputsMiddleware
    if name == "ContextBudgetMiddleware":
        from agent.core.middleware.context_budget import ContextBudgetMiddleware

        return ContextBudgetMiddleware
    if name == "ToolErrorMiddleware":
        from agent.core.middleware.tool_error import ToolErrorMiddleware

        return ToolErrorMiddleware
    if name == "MemoryUpdateMiddleware":
        from agent.core.middleware.memory_update import MemoryUpdateMiddleware

        return MemoryUpdateMiddleware
    if name == "build_middleware_chain":
        from agent.core.middleware.assembly import build_middleware_chain

        return build_middleware_chain
    if name == "resolve_entries":
        from agent.core.middleware.assembly import resolve_entries

        return resolve_entries
    if name == "MiddlewareAssemblyError":
        from agent.core.middleware.assembly import MiddlewareAssemblyError

        return MiddlewareAssemblyError
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
