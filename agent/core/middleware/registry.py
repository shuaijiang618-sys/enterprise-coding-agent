"""中间件名 → 工厂（plan §3.3；禁止从 server 模块导入常量）。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent.core.settings import MODEL_CALL_RECURSION_LIMIT


def _context_injection(ctx: Any) -> Any:
    from agent.core.middleware.context_injection import ContextInjectionMiddleware

    return ContextInjectionMiddleware()


def _message_sanitize(ctx: Any) -> Any:
    from agent.core.middleware.message_sanitize import MessageSanitizeMiddleware

    return MessageSanitizeMiddleware()


def _tool_sanitize(ctx: Any) -> Any:
    from agent.core.middleware.tool_sanitize import SanitizeToolInputsMiddleware

    return SanitizeToolInputsMiddleware(backend=ctx.backend)


def _context_budget(ctx: Any) -> Any:
    from agent.core.middleware.context_budget import ContextBudgetMiddleware

    return ContextBudgetMiddleware()


def _summarization(ctx: Any) -> Any:
    from deepagents.middleware.summarization import create_summarization_tool_middleware

    return create_summarization_tool_middleware(ctx.main_model, ctx.agent_backend)


def _model_call_limit(ctx: Any) -> Any:
    from langchain.agents.middleware import ModelCallLimitMiddleware

    return ModelCallLimitMiddleware(
        run_limit=MODEL_CALL_RECURSION_LIMIT,
        exit_behavior="end",
    )


def _tool_error(ctx: Any) -> Any:
    from agent.core.middleware.tool_error import ToolErrorMiddleware

    return ToolErrorMiddleware(backend=ctx.backend)


def _memory_update(ctx: Any) -> Any:
    from agent.core.middleware.memory_update import MemoryUpdateMiddleware

    return MemoryUpdateMiddleware()


REGISTRY: dict[str, Callable[[Any], Any]] = {
    "context_injection": _context_injection,
    "message_sanitize": _message_sanitize,
    "tool_sanitize": _tool_sanitize,
    "context_budget": _context_budget,
    "summarization": _summarization,
    "model_call_limit": _model_call_limit,
    "tool_error": _tool_error,
    "memory_update": _memory_update,
}


def get_factory(name: str) -> Callable[[Any], Any]:
    """按稳定名取工厂；未知名抛 KeyError。"""

    return REGISTRY[name]
