"""Backend 工厂（plan D1/D2/D3/D16/D25）：唯一装配入口。"""

from __future__ import annotations

import logging
from typing import Any

from agent.core import settings as _settings
from agent.core.sandbox_health import (
    SANDBOX_CIRCUIT_OPEN,
    SANDBOX_UNAVAILABLE,
    get_sandbox_health,
)
from agent.core.task_intent import is_read_only_task

logger = logging.getLogger("agent.backends.factory")


class SandboxUnavailableError(RuntimeError):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def build_backend(
    *,
    task_kind: str = "qa",
    run_id: str,
    repo_key: str | None = None,
    needs_execute: bool = True,
) -> Any:
    """按 SANDBOX_MODE 返回 Backend；isolated 失败不回退 LocalShell。"""

    # 每次调用读取 settings，避免 import 时绑定导致测试/热切换失效
    mode = _settings.SANDBOX_MODE
    read_only = bool(is_read_only_task(task_kind))  # type: ignore[arg-type]

    # 短路径：sync/inspect 且本轮不需要 execute → 本机（D16）
    if task_kind in {"sync", "inspect"} and not needs_execute:
        from agent.backends.local_shell import LocalShellBackend

        return LocalShellBackend()

    if mode == "local":
        from agent.backends.local_shell import LocalShellBackend

        return LocalShellBackend()

    # isolated
    health = get_sandbox_health()
    if health.is_circuit_open():
        # 尝试 rebuild（冷却后）
        if not health.rebuild():
            raise SandboxUnavailableError(SANDBOX_CIRCUIT_OPEN)
    if not health.probe():
        health.record_failure()
        raise SandboxUnavailableError(SANDBOX_UNAVAILABLE)

    try:
        from agent.backends.docker_sandbox import DockerSandboxBackend

        backend = DockerSandboxBackend(
            run_id=run_id,
            repo_key=repo_key,
            read_only_projects=read_only,
        )
        backend.start()
        health.record_success()
        return backend
    except SandboxUnavailableError:
        raise
    except Exception as exc:
        health.record_failure()
        logger.exception("docker_sandbox_start_failed")
        raise SandboxUnavailableError(SANDBOX_UNAVAILABLE) from exc
