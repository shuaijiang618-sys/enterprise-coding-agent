"""Langfuse 最小观测 facade（plan §3.3；D4–D6/D11/D12/D16/D19）。"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from dataclasses import asdict, is_dataclass
from typing import Any

from agent.core.observability.redact import summarize_for_trace
from agent.core.settings import (
    LANGFUSE_HOST,
    LANGFUSE_PUBLIC_KEY,
    LANGFUSE_SECRET_KEY,
    observability_ready,
)

logger = logging.getLogger("agent.run.observability.langfuse")

# 每轮运行上下文：run_id -> {trace_id, thread_id, task_kind, root, intent_recorded}
_run_ctx: ContextVar[dict[str, dict[str, Any]] | None] = ContextVar(
    "langfuse_run_ctx", default=None
)

_client: Any = None
_client_failed = False


def is_enabled() -> bool:
    return bool(observability_ready())


def _get_ctx_map() -> dict[str, dict[str, Any]]:
    current = _run_ctx.get()
    if current is None:
        current = {}
        _run_ctx.set(current)
    return current


def _seed_trace_id(run_id: str) -> str:
    from langfuse import Langfuse

    return Langfuse.create_trace_id(seed=str(run_id))


def _build_client() -> Any:
    """惰性创建 Langfuse client；必须带全局 mask（D16）。"""

    global _client, _client_failed
    if _client is not None:
        return _client
    if _client_failed:
        return None

    import inspect

    from langfuse import Langfuse

    kwargs: dict[str, Any] = {
        "public_key": LANGFUSE_PUBLIC_KEY,
        "secret_key": LANGFUSE_SECRET_KEY,
    }
    if LANGFUSE_HOST:
        kwargs["host"] = LANGFUSE_HOST

    sig = inspect.signature(Langfuse.__init__)
    params = sig.parameters
    if "mask" in params:
        kwargs["mask"] = summarize_for_trace
    elif "mask_function" in params:
        kwargs["mask_function"] = summarize_for_trace
    else:
        # plan：无 mask API 则任务失败，不得静默跳过脱敏
        raise RuntimeError(
            "当前 langfuse SDK 的 Langfuse() 无 mask/mask_function 参数，"
            "无法满足 plan D16；请升级 SDK 或先改 Plan"
        )

    _client = Langfuse(**kwargs)
    return _client


def _get_client_safe() -> Any | None:
    try:
        return _build_client()
    except Exception:
        logger.exception("Langfuse client 初始化失败")
        global _client_failed
        _client_failed = True
        return None


def begin_run_trace(
    run_id: str,
    *,
    thread_id: str,
    task_kind: str | None = None,
) -> None:
    if not run_id or not is_enabled():
        return
    try:
        trace_id = _seed_trace_id(run_id)
        client = _get_client_safe()
        root = None
        if client is not None:
            # start_as_current_observation / start_observation 视 SDK 而定
            start = getattr(client, "start_observation", None) or getattr(
                client, "trace", None
            )
            meta = {
                "run_id": run_id,
                "thread_id": thread_id,
                "task_kind": task_kind,
            }
            if start is not None:
                try:
                    root = start(
                        name="agent-run",
                        as_type="span",
                        metadata=meta,
                        trace_context={"trace_id": trace_id},
                    )
                except TypeError:
                    root = start(name="agent-run", metadata=meta)
                    update = getattr(root, "update", None)
                    if callable(update):
                        update(metadata=meta)
        _get_ctx_map()[run_id] = {
            "trace_id": trace_id,
            "thread_id": thread_id,
            "task_kind": task_kind,
            "root": root,
            "intent_recorded": False,
        }
    except Exception:
        logger.exception("begin_run_trace 失败：run_id=%s", run_id)
        ctx = _get_ctx_map()
        ctx.pop(run_id, None)


def record_intent_observation(run_id: str, decision: Any) -> None:
    if not run_id or not is_enabled():
        return
    try:
        ctx_map = _get_ctx_map()
        state = ctx_map.get(run_id)
        if state is None:
            # 未 begin 时仍尽量用 seed，保证 metadata.run_id
            state = {
                "trace_id": _seed_trace_id(run_id),
                "thread_id": None,
                "task_kind": None,
                "root": None,
                "intent_recorded": False,
            }
            ctx_map[run_id] = state
        if state.get("intent_recorded"):
            return

        payload: dict[str, Any]
        if is_dataclass(decision) and not isinstance(decision, type):
            payload = asdict(decision)
        elif hasattr(decision, "__dict__"):
            payload = {
                k: getattr(decision, k)
                for k in (
                    "final_kind",
                    "model_kind",
                    "confidence",
                    "gated",
                    "guard_changed",
                    "source",
                    "reason",
                )
                if hasattr(decision, k)
            }
        else:
            payload = {"decision": str(decision)}

        if "reason" in payload and payload["reason"] is not None:
            payload["reason"] = summarize_for_trace(payload["reason"])

        meta = {
            "run_id": run_id,
            "thread_id": state.get("thread_id"),
            "final_kind": payload.get("final_kind"),
            "model_kind": payload.get("model_kind"),
            "confidence": payload.get("confidence"),
            "gated": payload.get("gated"),
            "guard_changed": payload.get("guard_changed"),
            "source": payload.get("source"),
        }

        client = _get_client_safe()
        if client is not None:
            start = getattr(client, "start_observation", None)
            if start is not None:
                try:
                    span = start(
                        name="intent",
                        as_type="span",
                        metadata=meta,
                        output=payload,
                        trace_context={"trace_id": state["trace_id"]},
                    )
                    end = getattr(span, "end", None)
                    if callable(end):
                        end()
                except TypeError:
                    span = start(name="intent", metadata=meta)
                    update = getattr(span, "update", None)
                    if callable(update):
                        update(output=payload, metadata=meta)
                    end = getattr(span, "end", None)
                    if callable(end):
                        end()

        state["intent_recorded"] = True
        # 供契约测试读取（无真实 SDK 时）
        state["last_intent"] = meta
    except Exception:
        logger.exception("record_intent_observation 失败：run_id=%s", run_id)


def get_langchain_callbacks(run_id: str) -> list[Any]:
    if not run_id or not is_enabled():
        return []
    try:
        from langfuse.langchain import CallbackHandler

        ctx_map = _get_ctx_map()
        state = ctx_map.get(run_id)
        trace_id = state["trace_id"] if state else _seed_trace_id(run_id)
        return [CallbackHandler(trace_context={"trace_id": trace_id})]
    except Exception:
        logger.exception("get_langchain_callbacks 失败：run_id=%s", run_id)
        return []


def end_run_trace(run_id: str, *, status: str) -> None:
    if not run_id:
        return
    if not is_enabled() and run_id not in (_run_ctx.get() or {}):
        return
    try:
        ctx_map = _get_ctx_map()
        state = ctx_map.pop(run_id, None)
        if state is None:
            return
        root = state.get("root")
        if root is not None:
            update = getattr(root, "update", None)
            if callable(update):
                try:
                    update(
                        metadata={
                            "run_id": run_id,
                            "status": status,
                        },
                        output=summarize_for_trace({"status": status}),
                    )
                except Exception:
                    logger.exception("end_run_trace update 失败：run_id=%s", run_id)
            end = getattr(root, "end", None)
            if callable(end):
                try:
                    end()
                except Exception:
                    logger.exception("end_run_trace end 失败：run_id=%s", run_id)
        flush_traces()
    except Exception:
        logger.exception("end_run_trace 失败：run_id=%s", run_id)


def flush_traces() -> None:
    if not is_enabled() and _client is None:
        return
    try:
        client = _client or (_get_client_safe() if is_enabled() else None)
        if client is None:
            return
        flush = getattr(client, "flush", None)
        if callable(flush):
            flush()
    except Exception:
        logger.exception("flush_traces 失败")


def _reset_for_tests() -> None:
    """仅供契约测试重置模块状态。"""

    global _client, _client_failed
    _client = None
    _client_failed = False
    _run_ctx.set(None)
