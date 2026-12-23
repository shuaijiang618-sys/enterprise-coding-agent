from __future__ import annotations

"""Dashboard 前端接口层。

这个文件只负责把 FastAPI HTTP/SSE 接口适配给 Vue Dashboard 前端，
不直接实现 Agent 推理逻辑，也不直接操作 Gitee 仓库。核心分工如下：

1. 普通 HTTP 接口：
   - `/me`、`/options` 提供页面初始化所需的用户和模型信息。
   - `/threads`、`/threads/{thread_id}` 提供左侧会话列表和历史详情。
   - `DELETE /threads/{thread_id}` 删除会话，并由 runtime 同步清理 Store 与 checkpoint。

2. POST SSE 接口：
   - `/threads/stream-message` 创建新会话并实时运行 Agent。
   - `/threads/{thread_id}/stream-message` 在已有会话中追加一轮用户输入并实时运行 Agent。

3. 数据源边界：
   - 聊天正文历史只从 LangGraph checkpoint 读取。
   - Store 只负责 thread/run/run_events/findings 等业务数据。
   - 实时页面增量来自本文件返回的 StreamingResponse，不再通过前端轮询 Store 拼接正文。
"""

import asyncio
import contextlib
import json
import re
import threading
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from agent.core.checkpoint_history import visible_checkpoint_messages
from agent.core.execution.orchestrator import QueueUnavailableError, accept_and_dispatch
from agent.core.execution.wiring import get_runtime
from agent.core.run_control import RunConflictError, get_run_registry
from agent.core.runtime import (
    cancel_and_delete_task,
    get_task,
    list_tasks,
    run_agent_task,
)
from agent.env_utils import get_env
from agent.tools.gitee_api import parse_gitee_repo_url

dashboard_router = APIRouter(prefix="/dashboard/api")

# 页面首次打开或用户没有填写仓库时使用的默认 Gitee 仓库。
DEFAULT_REPO_URL = "https://gitee.com/msb-goldbin/ai_coding.git"


def _normalize_dashboard_repo_url(repo: str | None, *, fallback: str | None = None) -> str:
    """把前端传入的仓库字段统一整理成后端运行时可解析的 Gitee URL。

    前端为了方便展示和输入，通常使用 `owner/repo` 这种简写；但是运行时、
    仓库映射、仓库记忆和 Gitee API 封装都统一依赖完整 URL。这里在 Dashboard
    API 边界做一次规范化，避免把 `msb-goldbin/efg-test` 直接传给
    `parse_gitee_repo_url` 后触发 500。

    支持格式：
    - `https://gitee.com/owner/repo`
    - `https://gitee.com/owner/repo.git`
    - `owner/repo`
    """

    text = (repo or fallback or DEFAULT_REPO_URL).strip()
    if not text:
        return DEFAULT_REPO_URL

    if text.startswith(("http://", "https://")):
        return text

    shorthand = text.removesuffix(".git").strip().strip("/")
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", shorthand):
        return f"https://gitee.com/{shorthand}.git"

    raise HTTPException(
        status_code=400,
        detail="Gitee 仓库地址格式不正确，请输入完整 Gitee URL 或 owner/repo。",
    )


class DashboardThreadMessageRequest(BaseModel):
    """前端发送一轮用户输入时的请求体。

    `content` 是用户真实输入，必须原样作为 user_message 推给前端。
    `repo` 可以是完整 URL，也可以是 owner/repo 简写。
    其它字段保留给页面模型选择、图片输入和推理强度扩展，当前课程版只使用部分字段。
    """

    content: str
    images: list[dict[str, Any]] | None = None
    repo: str | None = None
    model_id: str | None = None
    effort: str | None = None


def _sse_part(event: str, data: dict[str, Any]) -> str:
    """输出标准命名 SSE 事件。

    新的 POST SSE 主链路采用 `event: xxx` + `data: json`，与
    `finqa_deepagent_observability` 项目保持一致。前端解析器已经兼容命名事件，
    不再需要把 event 包在 data JSON 里面。
    """

    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _timestamp_ms(value: str | None) -> int:
    """把 SQLite 中的 ISO 时间转换成前端使用的毫秒时间戳。"""

    if not value:
        return int(datetime.now().timestamp() * 1000)
    normalized = value.replace("Z", "+00:00")
    return int(datetime.fromisoformat(normalized).timestamp() * 1000)


def _status_for_frontend(status: str | None) -> str:
    """把课程后端状态映射成 open-swe 前端 AgentStatus。"""

    if status in {"running", "pushed", "pr_created"}:
        return "running"
    if status in {"completed", "awaiting_approval"}:
        return "finished"
    if status == "cancelled":
        return "cancelled"
    if status == "failed":
        return "error"
    return "idle"


def _repo_full_name(thread: dict[str, Any]) -> str:
    """把 Store 中拆开的 owner/repo 还原成前端显示的仓库全名。"""

    owner = thread.get("repo_owner") or ""
    repo = thread.get("repo_name") or ""
    if owner and repo:
        return f"{owner}/{repo}"
    return thread.get("repo_url") or ""


def _pr_payload(thread: dict[str, Any]) -> dict[str, Any] | None:
    """把 Store 中的 PR 字段转换成前端期望的 PR 对象。

    当前项目只支持 Gitee，PR URL 通常形如：
    `https://gitee.com/owner/repo/pulls/123`。
    """

    pr_url = thread.get("pr_url")
    if not pr_url:
        return None
    number = 0
    try:
        number = int(str(pr_url).rstrip("/").split("/")[-1])
    except ValueError:
        number = 0
    return {
        "number": number,
        "title": thread.get("title") or "LX-AICODING Pull Request",
        "state": "open",
        "headRef": thread.get("branch_name") or "",
        "baseRef": "master",
        "url": pr_url,
    }


def _user_visible_text(text: str) -> str:
    """返回用户可见文本。

    前端历史正文只来自 checkpoint 中的 user/assistant 消息。
    这里不再判断中文、英文，也不再过滤 DeepAgents 产生的英文摘要或过程文本。
    Store、run_events 是否参与正文展示，由 `_message_payload` 的数据来源控制，
    不再靠文本内容做二次过滤。
    """

    return text.strip()


def _user_visible_stream_text(text: str) -> str:
    """返回流式正文。

    POST SSE 中的 assistant token/chunk 会直接给前端展示。
    空白文本仍然由调用方丢弃，避免产生空消息。
    """

    return text


def _message_payload(thread: dict[str, Any]) -> list[dict[str, Any]]:
    """生成前端可展示的消息列表。

    历史正文只从 LangGraph checkpoint 读取。Store 仍然可以写入业务数据、
    run_events、review findings 等内容，但不再参与聊天正文拼接，避免 checkpoint
    和 Store 双数据源导致页面重复、覆盖或乱序。

    当前轮实时过程由 POST SSE 直接推送增量事件；刷新页面后再由 checkpoint 恢复稳定历史。
    """

    created_at = thread.get("created_at") or datetime.now().isoformat()
    messages: list[dict[str, Any]] = []
    thread_id = str(thread["thread_id"])
    for index, message in enumerate(visible_checkpoint_messages(thread_id)):
        content = str(message.get("content") or "").strip()
        if not content:
            continue
        content = _user_visible_text(content)
        if not content:
            continue
        author = message.get("author") if message.get("author") in {"user", "agent", "system", "tool"} else "agent"
        messages.append(
            {
                "id": message.get("message_id") or f"{thread_id}-history-fallback-{index}",
                "author": author,
                "timestamp": message.get("created_at") or created_at,
                "chunks": [{"kind": "text", "text": content}],
            }
        )
    return messages


def _thread_payload(thread: dict[str, Any]) -> dict[str, Any]:
    """组装前端完整 Thread DTO。

    这个 payload 会用于：
    - 左侧会话列表；
    - 打开某个历史会话；
    - 页面刷新后的稳定历史恢复。

    其中 `messages` 只来自 `_message_payload()`，也就是 checkpoint 历史；
    不会从 Store 的 run_events 或其它兜底表里拼接聊天正文。
    """

    repo_full_name = _repo_full_name(thread)
    return {
        "id": thread["thread_id"],
        "title": thread.get("title") or "LX-AICODING Task",
        "repo": repo_full_name,
        "repoFullName": repo_full_name,
        "branch": thread.get("branch_name") or "master",
        "model": get_env("MAIN_MODEL", "deepseek-v4-pro"),
        "effort": None,
        "source": "dashboard",
        "status": _status_for_frontend(thread.get("latest_run_status")),
        "createdAt": _timestamp_ms(thread.get("created_at")),
        "updatedAt": _timestamp_ms(thread.get("updated_at")),
        "messages": _message_payload(thread),
        "pr": _pr_payload(thread),
        "latestPlan": None,
        "diffStats": None,
        "changedFiles": [],
    }


def _thread_meta_payload(thread: dict[str, Any]) -> dict[str, Any]:
    """返回不含 messages 的会话元信息。

    实时流只能更新状态、分支、PR 等元信息，不能把历史 messages 重新推给前端，
    否则会覆盖前端当前轮已经追加的用户输入和流式正文。
    """

    payload = _thread_payload(thread)
    payload.pop("messages", None)
    return payload


@dashboard_router.get("/me")
def dashboard_me() -> dict[str, Any]:
    """返回 Dashboard 当前用户信息。

    课程版没有真实登录系统，这里返回一个固定的本地用户，让前端可以复用
    open-swe/FinQA 风格的用户初始化流程。
    """

    return {
        "login": "lx-aicoding",
        "email": None,
        "avatar_url": None,
        "is_admin": True,
        "slack_oauth_enabled": False,
    }


@dashboard_router.get("/options")
def dashboard_options() -> dict[str, Any]:
    """返回前端模型下拉框和默认模型配置。

    模型名称来自 `.env` 中的 `MAIN_MODEL`，通常是 `deepseek-v4-pro`。
    前端只展示这些选项，真正创建模型对象仍由 `agent.core.model` 负责。
    """

    model = get_env("MAIN_MODEL", "deepseek-v4-pro")
    return {
        "models": [
            {
                "id": model,
                "label": model,
                "efforts": ["default"],
                "default_effort": "default",
                "supports_images": False,
            }
        ],
        "default_agent_model": model,
        "default_agent_reasoning_effort": "default",
        "default_agent_subagent_model": model,
        "default_agent_subagent_reasoning_effort": "default",
    }


@dashboard_router.get("/threads")
def dashboard_threads(limit: int = 50) -> list[dict[str, Any]]:
    """读取最近会话列表。

    Vue 左侧列表会调用这个接口。返回中包含每个 thread 的稳定历史消息，
    但这些消息仍然来自 checkpoint，而不是 Store 的过程事件。
    """

    return [_thread_payload(thread) for thread in list_tasks(limit=limit)]


@dashboard_router.get("/threads/{thread_id}")
def dashboard_thread_detail(thread_id: str) -> dict[str, Any]:
    """读取单个会话详情。

    用户点击左侧某个历史会话时调用。不存在时返回 404。
    """

    task = get_task(thread_id)
    if task is None:
        raise HTTPException(status_code=404, detail="thread not found")
    return _thread_payload(task)


def _repo_key_for_lock(repo_url: str) -> str:
    repo = parse_gitee_repo_url(repo_url)
    return f"{repo.owner}/{repo.repo}".lower()


def _post_streaming_response(
    *,
    thread_id: str,
    repo_url: str,
    content: str,
    request: Request | None = None,
) -> StreamingResponse:
    """受理编排 + EventBus SSE（plan D2/D7/D16）；长任务不在路由内直跑 Agent。"""

    registry = get_run_registry()
    rt = get_runtime()
    try:
        accepted = accept_and_dispatch(
            thread_id=thread_id,
            repo_url=repo_url,
            prompt=content,
            runtime=rt,
        )
    except RunConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except QueueUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "queue_unavailable", "message": exc.message},
        ) from exc

    run_id = accepted.run_id
    initial_task = get_task(thread_id)
    if initial_task is None:
        registry.end_run(run_id)
        raise HTTPException(status_code=500, detail="task was not persisted")

    if accepted.short_path:
        def _short_worker() -> None:
            bus = rt.event_bus

            def event_sink(event: str, data: dict[str, Any]) -> None:
                payload = dict(data)
                if event == "text_delta":
                    payload["content"] = _user_visible_stream_text(str(payload.get("content") or ""))
                    if not str(payload.get("content") or "").strip():
                        return
                payload["event"] = event
                try:
                    bus.publish(run_id, payload)
                except Exception:
                    pass

            try:
                run_agent_task(
                    repo_url=repo_url,
                    prompt=content,
                    thread_id=thread_id,
                    run_id=run_id,
                    event_sink=event_sink,
                )
                bus.publish(run_id, {"event": "done"})
            except Exception as exc:
                bus.publish(run_id, {"event": "error", "message": str(exc)})
                bus.publish(run_id, {"event": "done"})
            finally:
                registry.end_run(run_id)

        threading.Thread(
            target=_short_worker,
            name=f"lx-aicoding-short-{thread_id}",
            daemon=True,
        ).start()

    async def event_iter():
        cancel_watcher_stop = asyncio.Event()
        last_id = "0"

        async def watch_disconnect() -> None:
            if request is None:
                return
            from agent.server import destroy_backend_for_thread

            while not cancel_watcher_stop.is_set():
                if await request.is_disconnected():
                    rt.run_control.request_cancel(thread_id)
                    destroy_backend_for_thread(thread_id)
                    return
                await asyncio.sleep(0.25)

        yield _sse_part("thread_snapshot", _thread_meta_payload(initial_task))
        yield _sse_part(
            "user_message",
            {
                "thread_id": thread_id,
                "message_id": f"{thread_id}-user-{uuid.uuid4()}",
                "author": "user",
                "content": content,
            },
        )
        startup_message_id = f"{thread_id}-assistant-startup-{uuid.uuid4()}"
        yield _sse_part(
            "message_start",
            {
                "thread_id": thread_id,
                "message_id": startup_message_id,
                "author": "agent",
            },
        )
        yield _sse_part(
            "text_delta",
            {
                "thread_id": thread_id,
                "message_id": startup_message_id,
                "content": "正在理解需求并准备仓库上下文...\n\n",
                "mode": "append",
            },
        )

        watcher = asyncio.create_task(watch_disconnect())
        try:
            while True:
                if request is not None and await request.is_disconnected():
                    rt.run_control.request_cancel(thread_id)
                batch = list(rt.event_bus.subscribe(run_id, last_id=last_id, limit=50))
                if not batch:
                    await asyncio.sleep(0.15)
                    continue
                for item in batch:
                    eid = str(item.get("id") or last_id)
                    last_id = eid
                    event = str(item.get("event") or item.get("type") or "message")
                    data = {k: v for k, v in item.items() if k not in {"event", "type"}}
                    data.setdefault("thread_id", thread_id)
                    if event == "text_delta":
                        data["content"] = _user_visible_stream_text(str(data.get("content") or data.get("text") or ""))
                        if not str(data.get("content") or "").strip():
                            continue
                    yield _sse_part(event, data)
                    if event == "done":
                        latest = get_task(thread_id) or initial_task
                        yield _sse_part("thread_done", _thread_meta_payload(latest))
                        return
        finally:
            cancel_watcher_stop.set()
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher

    return StreamingResponse(
        event_iter(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@dashboard_router.post("/threads/stream-message")
async def dashboard_stream_new_message(
    body: DashboardThreadMessageRequest,
    request: Request,
) -> StreamingResponse:
    """创建新会话并通过 POST SSE 返回实时运行过程。"""

    repo_url = _normalize_dashboard_repo_url(body.repo)
    thread_id = str(uuid.uuid4())
    return _post_streaming_response(
        thread_id=thread_id,
        repo_url=repo_url,
        content=body.content,
        request=request,
    )


@dashboard_router.post("/threads/{thread_id}/stream-message")
async def dashboard_stream_existing_message(
    thread_id: str,
    body: DashboardThreadMessageRequest,
    request: Request,
) -> StreamingResponse:
    """在已有会话中追加一轮用户输入，并通过 POST SSE 返回实时运行过程。

    如果请求体没有带 repo，则复用当前 thread 在 Store 中保存的 repo_url。
    """

    task = get_task(thread_id)
    repo_url = _normalize_dashboard_repo_url(body.repo, fallback=(task or {}).get("repo_url"))
    return _post_streaming_response(
        thread_id=thread_id,
        repo_url=repo_url,
        content=body.content,
        request=request,
    )


@dashboard_router.post("/threads/{thread_id}/cancel")
def dashboard_cancel_thread(thread_id: str) -> dict[str, Any]:
    """取消当前会话的执行中任务。"""

    from agent.server import destroy_backend_for_thread

    registry = get_run_registry()
    active = registry.get_active(thread_id)
    if active is None:
        return {"thread_id": thread_id, "ok": True, "status": "idle", "message": "当前没有执行中的任务"}
    registry.request_cancel(thread_id)
    # 隔离 Backend：立即 kill+remove，使取消可达隔离执行（plan D19 / AC-10）
    destroy_backend_for_thread(thread_id)
    return {"thread_id": thread_id, "ok": True, "status": "cancelling"}


@dashboard_router.delete("/threads/{thread_id}", status_code=204)
def dashboard_delete_thread(thread_id: str) -> None:
    """删除 Dashboard 会话。

    删除前先取消执行中任务，再清理业务 Store 和 LangGraph checkpoint。
    """

    deleted = cancel_and_delete_task(thread_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="thread not found")
    return None


