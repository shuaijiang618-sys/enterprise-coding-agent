"""FastAPI 应用入口模块。

本模块是 LX-AICODING 课程后端的服务入口，负责：
- 加载环境变量和日志配置
- 创建 FastAPI 应用实例
- 配置跨域资源共享（CORS）
- 注册所有 API 路由
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent.core.logging_config import configure_logging
from agent.env_utils import load_environment

# ---------------------------------------------------------------
# 启动前置初始化
# ---------------------------------------------------------------
# 注意：FastAPI/Uvicorn 是本课程版本中唯一的服务化入口。
# 这里显式调用 load_environment() 加载 .env 文件中的配置，
# 并调用 configure_logging() 初始化日志系统。
# 这样做的好处是不依赖 langgraph dev 等开发服务器自带的环境加载机制。
# ---------------------------------------------------------------
load_environment()
configure_logging()

# 延迟导入 API 路由模块
# 使用 # noqa: E402 忽略 flake8 关于导入顺序的警告，
# 因为此处必须等环境变量和日志配置初始化完成后才能导入路由模块。
from agent.api import dashboard_router, router  # noqa: E402
from agent.core.execution.orchestrator import process_claimed_job  # noqa: E402
from agent.core.execution.wiring import get_runtime  # noqa: E402
from agent.core.run_control import get_run_registry  # noqa: E402
from agent.core.settings import EGRESS_FORCE, RUNTIME_MODE, SANDBOX_MODE  # noqa: E402

import logging  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402

_logger = logging.getLogger("agent.app")
_runtime = get_runtime()

# 启动时调和一次（local / external 均做）。
try:
    _stale = _runtime.store.reconcile_stale_runs()
    if RUNTIME_MODE == "local":
        get_run_registry().clear()
    if _stale:
        _logger.info("启动调和 stale runs：count=%s", _stale)
except Exception:  # noqa: BLE001 — 启动调和失败不应阻断服务
    _logger.exception("启动调和 stale runs 失败")


def _start_egress_if_needed() -> None:
    """SANDBOX_MODE=isolated 或 EGRESS_FORCE 时启动统一 egress（plan D10）。"""

    if SANDBOX_MODE != "isolated" and not EGRESS_FORCE:
        return
    if SANDBOX_MODE == "isolated":
        from agent.core.sandbox_health import get_sandbox_health

        if not get_sandbox_health().probe():
            _logger.error(
                "SANDBOX_MODE=isolated 但 Docker 不可用（sandbox_unavailable）；拒绝启动"
            )
            sys.exit(1)
    from agent.core.egress.proxy import start_egress_proxy

    start_egress_proxy()
    _logger.info("egress proxy started (SANDBOX_MODE=%s EGRESS_FORCE=%s)", SANDBOX_MODE, EGRESS_FORCE)


def _start_local_consumer() -> None:
    """local：恰好一条进程内队列消费者（plan D12/D22）。"""

    def _loop() -> None:
        rt = get_runtime()
        while True:
            job = rt.queue.claim(timeout=1.0)
            if job is None:
                continue
            process_claimed_job(job, runtime=rt)

    threading.Thread(target=_loop, name="lx-aicoding-local-consumer", daemon=True).start()
    _logger.info("local job consumer started")


_start_egress_if_needed()

if RUNTIME_MODE == "local":
    _start_local_consumer()
# external：不在 API 进程启 job 消费者；周期收割仅在 Worker。


# ---------------------------------------------------------------
# 创建 FastAPI 应用实例
# ---------------------------------------------------------------
app = FastAPI(
    title="LX-AICODING Course Backend",  # 应用名称
    version="0.1.0",                     # 应用版本号
)

# ---------------------------------------------------------------
# 配置 CORS 中间件
# ---------------------------------------------------------------
# 允许来自以下前端的跨域请求：
#   - 127.0.0.1:3000 / localhost:3000  （常见 React/Next.js 开发端口）
#   - 127.0.0.1:5173 / localhost:5173  （常见 Vite 开发端口）
# 生产环境中应替换为实际的前端域名。
# ---------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:3000",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=True,   # 允许携带凭证（如 Cookie）
    allow_methods=["*"],       # 允许所有 HTTP 方法
    allow_headers=["*"],       # 允许所有请求头
)

# ---------------------------------------------------------------
# 注册路由
# ---------------------------------------------------------------
# router          - 主要 API 路由（核心业务逻辑）
# dashboard_router - 仪表盘相关 API 路由（管理/监控用途）
# ---------------------------------------------------------------
app.include_router(router)
app.include_router(dashboard_router)
