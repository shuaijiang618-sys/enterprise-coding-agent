"""Docker 隔离沙箱 Backend（plan D4–D9/D15/D19）。

不挂载平台源码与 `.secrets`；凭证仅 env 注入；出站经 HTTP_PROXY。
"""

from __future__ import annotations

import logging
import shlex
from typing import Any

from agent.core.egress.client import proxy_url
from agent.core.settings import (
    EGRESS_PROXY_HOST,
    SANDBOX_CPU_LIMIT,
    SANDBOX_EXEC_TIMEOUT_SEC,
    SANDBOX_IMAGE,
    SANDBOX_MEM_LIMIT,
    WORKSPACE_ROOT,
)

logger = logging.getLogger("agent.sandbox.docker")

# 明确：永不把宿主 .secrets 挂进容器 Agent 可见树
_FORBIDDEN_MOUNT_SECRETS = ".secrets"


class DockerSandboxBackend:
    """每 run_id 一容器；execute → docker exec。"""

    def __init__(
        self,
        *,
        run_id: str,
        repo_key: str | None = None,
        read_only_projects: bool = False,
        image: str | None = None,
    ) -> None:
        self.run_id = run_id
        self.repo_key = (repo_key or "").strip() or None
        self.read_only_projects = bool(read_only_projects)
        self.image = image or SANDBOX_IMAGE
        self._container = None
        self._client = None
        self.in_sandbox = True

    def _docker(self):
        if self._client is not None:
            return self._client
        try:
            import docker
        except ImportError as exc:
            raise RuntimeError(
                "docker 包未安装；请 pip install 'lx-aicoding-course[sandbox]'"
            ) from exc
        self._client = docker.from_env()
        return self._client

    def _mounts(self) -> list[Any]:
        """构建挂载；禁止挂载 `.secrets` 与平台源码。"""

        # 路径校验先于 docker 依赖，便于无 docker 环境做契约测试
        if self.repo_key:
            rel = self.repo_key.replace("\\", "/").strip("/")
            if _FORBIDDEN_MOUNT_SECRETS in rel.split("/"):
                raise RuntimeError("refusing to mount .secrets into sandbox")
            host_proj = (WORKSPACE_ROOT / "projects" / rel).resolve()
            try:
                host_proj.relative_to((WORKSPACE_ROOT / "projects").resolve())
            except ValueError as exc:
                raise RuntimeError("project path escapes workspace") from exc

        import docker.types

        mounts: list[Any] = []
        # skills / policies 只读
        for name in ("skills", "policies"):
            src = WORKSPACE_ROOT / name
            src.mkdir(parents=True, exist_ok=True)
            mounts.append(
                docker.types.Mount(
                    target=f"/{name}",
                    source=str(src.resolve()),
                    type="bind",
                    read_only=True,
                )
            )
        if self.repo_key:
            rel = self.repo_key.replace("\\", "/").strip("/")
            host_proj = (WORKSPACE_ROOT / "projects" / rel).resolve()
            host_proj.mkdir(parents=True, exist_ok=True)
            mounts.append(
                docker.types.Mount(
                    target=f"/projects/{rel}",
                    source=str(host_proj),
                    type="bind",
                    read_only=self.read_only_projects,
                )
            )
        # 显式不挂载 WORKSPACE_ROOT/.secrets
        return mounts

    def _env(self) -> dict[str, str]:
        proxy = proxy_url() or f"http://{EGRESS_PROXY_HOST}:18080"
        env = {
            "HTTP_PROXY": proxy,
            "HTTPS_PROXY": proxy,
            "http_proxy": proxy,
            "https_proxy": proxy,
            "NO_PROXY": f"127.0.0.1,localhost,{EGRESS_PROXY_HOST}",
            "no_proxy": f"127.0.0.1,localhost,{EGRESS_PROXY_HOST}",
            # 凭证：仅占位说明由编排注入；禁止写入 /projects
            "GIT_TERMINAL_PROMPT": "0",
        }
        return env

    def start(self) -> None:
        if self._container is not None:
            return
        client = self._docker()
        nano_cpus = int(float(SANDBOX_CPU_LIMIT) * 1_000_000_000)
        self._container = client.containers.run(
            self.image,
            command=["sleep", "infinity"],
            detach=True,
            mounts=self._mounts(),
            environment=self._env(),
            mem_limit=SANDBOX_MEM_LIMIT,
            nano_cpus=nano_cpus,
            network_mode="bridge",
            labels={"lx.aicoding.sandbox": "1", "lx.aicoding.run_id": self.run_id},
            name=f"lx-sandbox-{self.run_id}"[:63],
        )
        logger.info("sandbox_exec started run_id=%s container=%s", self.run_id, self._container.id)

    def execute(self, command: str, *, timeout: int | None = None) -> dict[str, Any]:
        self.start()
        assert self._container is not None
        timeout = int(timeout or SANDBOX_EXEC_TIMEOUT_SEC)
        # docker exec
        exec_cmd = ["sh", "-lc", command]
        result = self._container.exec_run(exec_cmd, demux=True)
        exit_code = int(result.exit_code or 0)
        stdout_b, stderr_b = result.output if isinstance(result.output, tuple) else (result.output, b"")
        stdout = (stdout_b or b"").decode("utf-8", errors="replace")
        stderr = (stderr_b or b"").decode("utf-8", errors="replace")
        _ = timeout  # SDK exec_run 无统一 timeout；限额由外层/容器策略约束
        logger.info("sandbox_exec run_id=%s exit=%s cmd=%s", self.run_id, exit_code, command[:120])
        return {
            "exit_code": exit_code,
            "stdout": stdout,
            "stderr": stderr,
            "in_sandbox": True,
        }

    def destroy(self) -> None:
        """kill+remove；幂等（D19）。"""

        if self._container is None:
            return
        try:
            self._container.kill()
        except Exception:
            pass
        try:
            self._container.remove(force=True)
        except Exception:
            logger.exception("sandbox_destroy_failed run_id=%s", self.run_id)
        self._container = None

    def cancel(self) -> None:
        self.destroy()

    # --- 最小文件面：经 docker exec 转发（避免本机旁路）---
    def read(self, path: str) -> str:
        r = self.execute(f"cat -- {shlex.quote(path)}")
        if r["exit_code"] != 0:
            raise FileNotFoundError(path)
        return r["stdout"]

    def write(self, path: str, content: str) -> None:
        if self.read_only_projects:
            raise PermissionError("read-only sandbox")
        # 避免本机写：printf 管道
        encoded = content.replace("'", "'\\''")
        r = self.execute(f"printf '%s' '{encoded}' > {shlex.quote(path)}")
        if r["exit_code"] != 0:
            raise OSError(r["stderr"] or "write failed")
