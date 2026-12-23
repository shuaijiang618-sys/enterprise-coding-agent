#!/usr/bin/env python3
"""模型调用前的上下文预算裁剪中间件（P1）。

只处理送入模型的 messages 副本，不删除 Checkpoint 历史。
"""

from __future__ import annotations

import logging
from copy import copy
from typing import Any, Awaitable, Callable, Literal

from langchain.agents.middleware.types import AgentMiddleware, AgentState, ModelRequest, ModelResponse

from agent.core.settings import (
    CONTEXT_BUDGET_CHARS,
    CONTEXT_KEEP_TURNS,
    ERROR_STACK_MAX_CHARS,
    REPO_MEMORY_INJECT_CHARS,
    TOOL_OUTPUT_MAX_CHARS,
)

logger = logging.getLogger("agent.run.middleware.context_budget")

TRUNCATE_SUFFIX = "\n…[truncated]"
TOOL_OMITTED = "[tool output omitted]"

MessageKind = Literal["error", "tool", "human", "assistant", "system", "other"]


def _message_type(message: Any) -> str:
    raw = getattr(message, "type", None)
    if raw:
        return str(raw).lower()
    name = type(message).__name__.lower()
    if "human" in name or "user" in name:
        return "human"
    if "ai" in name or "assistant" in name:
        return "assistant"
    if "tool" in name:
        return "tool"
    if "system" in name:
        return "system"
    return name


def _get_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content")
                if text:
                    parts.append(str(text))
        return "\n".join(parts)
    return str(content or "")


def _set_text(message: Any, text: str) -> Any:
    cloned = copy(message)
    try:
        cloned.content = text
    except Exception:  # noqa: BLE001
        setattr(cloned, "content", text)
    return cloned


def _classify(message: Any) -> MessageKind:
    mtype = _message_type(message)
    text = _get_text(message)
    if mtype in {"tool", "toolmessage"} or "tool" in mtype:
        if "Traceback" in text or text.count('\nFile "') >= 2 or text.count("\nFile '") >= 2:
            return "error"
        return "tool"
    if mtype in {"human", "user"}:
        return "human"
    if mtype in {"ai", "assistant"}:
        return "assistant"
    if mtype == "system":
        return "system"
    return "other"


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    keep = max(0, limit - len(TRUNCATE_SUFFIX))
    return text[:keep].rstrip() + TRUNCATE_SUFFIX


def _total_chars(messages: list[Any]) -> int:
    return sum(len(_get_text(m)) for m in messages)


def _protected_start(messages: list[Any], keep_turns: int) -> int:
    """从尾部数满 keep_turns 个 human 后的保护区起点下标。"""

    humans = 0
    for i in range(len(messages) - 1, -1, -1):
        if _classify(messages[i]) == "human":
            humans += 1
            if humans >= keep_turns:
                return i
    return 0


def apply_context_budget(
    messages: list[Any],
    *,
    budget_chars: int | None = None,
    keep_turns: int | None = None,
    tool_max: int | None = None,
    error_max: int | None = None,
    repo_memory_max: int | None = None,
) -> list[Any]:
    """对消息列表做硬截断与分层预算裁剪，返回新列表。"""

    budget = CONTEXT_BUDGET_CHARS if budget_chars is None else int(budget_chars)
    turns = CONTEXT_KEEP_TURNS if keep_turns is None else int(keep_turns)
    tool_limit = TOOL_OUTPUT_MAX_CHARS if tool_max is None else int(tool_max)
    error_limit = ERROR_STACK_MAX_CHARS if error_max is None else int(error_max)
    memory_limit = REPO_MEMORY_INJECT_CHARS if repo_memory_max is None else int(repo_memory_max)

    result = [copy(m) for m in messages]
    truncated_tools = 0
    dropped_messages = 0

    # 步骤 2：硬截断工具/错误
    for i, message in enumerate(result):
        kind = _classify(message)
        text = _get_text(message)
        if kind == "error" and len(text) > error_limit:
            result[i] = _set_text(message, _truncate(text, error_limit))
            truncated_tools += 1
        elif kind == "tool" and len(text) > tool_limit:
            result[i] = _set_text(message, _truncate(text, tool_limit))
            truncated_tools += 1

    before = _total_chars(result)
    triggered = before > budget

    if not triggered:
        logger.info(
            "context_budget: before_chars=%s after_chars=%s truncated_tools=%s "
            "dropped_messages=0 triggered=false",
            before,
            before,
            truncated_tools,
        )
        return result

    # 步骤 5a：保护区外工具/错误改为占位
    start = _protected_start(result, turns)
    for i in range(0, start):
        kind = _classify(result[i])
        if kind in {"tool", "error"}:
            result[i] = _set_text(result[i], TOOL_OMITTED)
            truncated_tools += 1

    # 步骤 5b：丢弃保护区外的旧 human/ai/tool（保留 system）
    if _total_chars(result) > budget and start > 0:
        kept: list[Any] = []
        for i, message in enumerate(result):
            if i < start and _classify(message) in {"human", "assistant", "tool", "error", "other"}:
                dropped_messages += 1
                continue
            kept.append(message)
        result = kept
        start = _protected_start(result, turns)

    # 若近 K 轮内仍超预算：从最旧工具开始省略（保证最终 ≤ budget，AC-1）
    if _total_chars(result) > budget:
        for i, message in enumerate(result):
            if _total_chars(result) <= budget:
                break
            if _classify(message) in {"tool", "error"} and _get_text(message) != TOOL_OMITTED:
                result[i] = _set_text(message, TOOL_OMITTED)
                truncated_tools += 1

    # 步骤 5c：assistant 截断到 2000（先旧后新，保留最后一条 assistant 尽量完整）
    if _total_chars(result) > budget:
        last_ai = max((i for i, m in enumerate(result) if _classify(m) == "assistant"), default=-1)
        for i, message in enumerate(result):
            if _total_chars(result) <= budget:
                break
            if _classify(message) == "assistant" and i != last_ai:
                text = _get_text(message)
                if len(text) > 2000:
                    result[i] = _set_text(message, _truncate(text, 2000))
        if _total_chars(result) > budget and last_ai >= 0:
            text = _get_text(result[last_ai])
            if len(text) > 2000:
                result[last_ai] = _set_text(result[last_ai], _truncate(text, 2000))

    # 步骤 5d：system 截断到记忆注入上限
    if _total_chars(result) > budget:
        for i, message in enumerate(result):
            if _classify(message) == "system":
                text = _get_text(message)
                if len(text) > memory_limit:
                    result[i] = _set_text(message, _truncate(text, memory_limit))

    # 步骤 5e：截断最新 human 到剩余预算（永不删除该消息对象）
    if _total_chars(result) > budget:
        latest_human_idx = None
        for i in range(len(result) - 1, -1, -1):
            if _classify(result[i]) == "human":
                latest_human_idx = i
                break
        if latest_human_idx is not None:
            others = _total_chars(result) - len(_get_text(result[latest_human_idx]))
            remain = max(0, budget - others)
            text = _get_text(result[latest_human_idx])
            if len(text) > remain:
                result[latest_human_idx] = _set_text(
                    result[latest_human_idx],
                    _truncate(text, remain) if remain > len(TRUNCATE_SUFFIX) else TRUNCATE_SUFFIX.strip(),
                )

    # 最后兜底：若仍超（多条短消息累计），从最旧非最新-human/非 system 删除
    while _total_chars(result) > budget and len(result) > 1:
        latest_human_idx = next(
            (i for i in range(len(result) - 1, -1, -1) if _classify(result[i]) == "human"),
            None,
        )
        drop_at = None
        for i, message in enumerate(result):
            if i == latest_human_idx:
                continue
            if _classify(message) == "system":
                continue
            drop_at = i
            break
        if drop_at is None:
            break
        del result[drop_at]
        dropped_messages += 1

    after = _total_chars(result)
    logger.info(
        "context_budget: before_chars=%s after_chars=%s truncated_tools=%s "
        "dropped_messages=%s triggered=true",
        before,
        after,
        truncated_tools,
        dropped_messages,
    )
    return result


class ContextBudgetMiddleware(AgentMiddleware):
    """模型调用前按字符预算裁剪上下文。"""

    state_schema = AgentState

    def _trim_request(self, request: ModelRequest[Any]) -> ModelRequest[Any]:
        trimmed = apply_context_budget(list(request.messages))
        return request.override(messages=trimmed)

    def wrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], ModelResponse[Any]],
    ) -> ModelResponse[Any]:
        return handler(self._trim_request(request))

    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        return await handler(self._trim_request(request))
