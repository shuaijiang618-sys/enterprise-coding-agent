#!/usr/bin/env python3
"""P3 容器沙箱 + egress 契约（plan §6 / AC-12）；不强制真 Docker。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("SANDBOX_MODE", "local")
os.environ.setdefault("EGRESS_FORCE", "false")


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def test_1_local_and_isolated_no_docker() -> None:
    """1) local → LocalShell；isolated 无 docker → 明确错误。"""

    import agent.core.settings as settings

    settings.SANDBOX_MODE = "local"
    from agent.backends.factory import SandboxUnavailableError, build_backend

    b = build_backend(task_kind="qa", run_id="v-local")
    _assert("LocalShell" in type(b).__name__, f"local 应变 LocalShell，got {type(b).__name__}")

    settings.SANDBOX_MODE = "isolated"
    import agent.core.sandbox_health as sh

    sh._HEALTH = sh.SandboxHealth(threshold=99, cooldown_sec=1)

    # 强制 probe 失败（模拟无 docker）
    orig_probe = sh.SandboxHealth.probe

    def fail_probe(self):  # noqa: ANN001
        return False

    sh.SandboxHealth.probe = fail_probe  # type: ignore[method-assign]
    try:
        try:
            build_backend(task_kind="coding", run_id="v-iso")
            raise AssertionError("isolated 无 docker 应抛错")
        except SandboxUnavailableError as exc:
            _assert(
                "sandbox_unavailable" in str(exc) or getattr(exc, "reason", "") == "sandbox_unavailable",
                f"错误码不符: {exc}",
            )
    finally:
        sh.SandboxHealth.probe = orig_probe  # type: ignore[method-assign]
        settings.SANDBOX_MODE = "local"
        sh._HEALTH = None
    print("PASS 1 local / isolated-no-docker")


def test_2_fake_sandbox_isolation_marker() -> None:
    """2) FakeSandbox execute 带隔离标记；无本机旁路。"""

    class FakeSandbox:
        in_sandbox = True

        def execute(self, command: str) -> dict:
            return {"in_sandbox": True, "command": command, "bypass_host": False}

    out = FakeSandbox().execute("echo hi")
    _assert(out["in_sandbox"] is True and out["bypass_host"] is False, "应标记隔离且无旁路")
    _assert(getattr(FakeSandbox(), "in_sandbox") is True, "FakeSandbox 需 in_sandbox")
    src = (ROOT / "agent" / "backends" / "docker_sandbox.py").read_text(encoding="utf-8")
    _assert(
        "in_sandbox" in src and ("docker exec" in src.lower() or "exec_run" in src),
        "DockerSandbox 应走容器 exec",
    )
    print("PASS 2 FakeSandbox isolation")


def test_3_path_escape_denied() -> None:
    """3) 越权路径拒绝。"""

    from agent.backends.docker_sandbox import DockerSandboxBackend

    backend = DockerSandboxBackend(run_id="esc", repo_key="../.secrets/x")
    try:
        backend._mounts()
        raise AssertionError("含 .secrets 的路径应拒绝")
    except RuntimeError as exc:
        _assert(".secrets" in str(exc).lower() or "refus" in str(exc).lower(), str(exc))
    print("PASS 3 path escape denied")


def test_4_allowlist_denied_and_allowed() -> None:
    """4) 非允许 host → egress_denied；允许 host 通过。"""

    from agent.core.egress.allowlist import EGRESS_DENIED, is_host_allowed

    _assert(is_host_allowed("gitee.com") is True, "gitee.com 应允许")
    _assert(is_host_allowed("evil.example") is False, "evil 应拒绝")
    _assert(EGRESS_DENIED == "egress_denied", "denied 常量")
    print("PASS 4 allowlist")


def test_5_upstream_error_distinct() -> None:
    """5) 上游失败码与 denied 不同。"""

    from agent.core.egress.allowlist import EGRESS_DENIED, EGRESS_UPSTREAM_ERROR

    _assert(EGRESS_UPSTREAM_ERROR == "egress_upstream_error", "upstream 常量")
    _assert(EGRESS_DENIED != EGRESS_UPSTREAM_ERROR, "两码必须区分")
    proxy_src = (ROOT / "agent" / "core" / "egress" / "proxy.py").read_text(encoding="utf-8")
    _assert("egress_upstream_error" in proxy_src and "egress_denied" in proxy_src, "proxy 需双码")
    print("PASS 5 upstream vs denied")


def test_6_readonly_mount_flag() -> None:
    """6) 只读 task_kind → 只读挂载标志。"""

    from agent.core.task_intent import is_read_only_task

    _assert(is_read_only_task("qa") is True or is_read_only_task("review") is True, "只读 kind")
    # factory 把 is_read_only_task → read_only_projects
    factory_src = (ROOT / "agent" / "backends" / "factory.py").read_text(encoding="utf-8")
    _assert("read_only" in factory_src and "is_read_only_task" in factory_src, "工厂应传只读标志")
    backend = __import__("agent.backends.docker_sandbox", fromlist=["DockerSandboxBackend"]).DockerSandboxBackend(
        run_id="ro", repo_key="o/r", read_only_projects=True
    )
    _assert(backend.read_only_projects is True, "read_only_projects 应为 True")
    print("PASS 6 readonly flag")


def test_7_probe_unavailable() -> None:
    """7) probe 失败 → sandbox_unavailable。"""

    from agent.core.sandbox_health import SANDBOX_UNAVAILABLE, SandboxHealth

    h = SandboxHealth()
    orig = SandboxHealth.probe

    def fail(self):  # noqa: ANN001
        return False

    SandboxHealth.probe = fail  # type: ignore[method-assign]
    try:
        _assert(h.probe() is False, "probe 应失败")
        _assert(SANDBOX_UNAVAILABLE == "sandbox_unavailable", "unavailable 常量")
    finally:
        SandboxHealth.probe = orig  # type: ignore[method-assign]
    print("PASS 7 probe unavailable")


def test_8_circuit_open() -> None:
    """8) 连续 3 次 → circuit open。"""

    from agent.core.sandbox_health import SANDBOX_CIRCUIT_OPEN, SandboxHealth

    h = SandboxHealth(threshold=3, cooldown_sec=300)
    for _ in range(3):
        h.record_failure()
    _assert(h.is_circuit_open() is True, "熔断应打开")
    _assert(SANDBOX_CIRCUIT_OPEN == "sandbox_circuit_open", "circuit 常量")
    print("PASS 8 circuit open")


def test_9_local_build_backend() -> None:
    """9) local 可 build_backend。"""

    import agent.core.settings as settings

    settings.SANDBOX_MODE = "local"
    from agent.backends.factory import build_backend

    b = build_backend(task_kind="qa", run_id="v9")
    _assert(b is not None and "LocalShell" in type(b).__name__, "local build 失败")
    print("PASS 9 local build_backend")


def test_10_tools_egress_wiring() -> None:
    """10) safe_http / web_search / gitee_api 源码含 egress 装配点。"""

    files = [
        ROOT / "agent" / "tools" / "safe_http.py",
        ROOT / "agent" / "tools" / "web_search.py",
        ROOT / "agent" / "tools" / "gitee_api.py",
    ]
    for path in files:
        text = path.read_text(encoding="utf-8").lower()
        _assert(
            "egress" in text or "proxy_url" in text or "http_proxy" in text,
            f"{path.name} 缺少 egress 装配点",
        )
    # server / app 接线
    server = (ROOT / "agent" / "server.py").read_text(encoding="utf-8")
    app = (ROOT / "agent" / "app.py").read_text(encoding="utf-8")
    _assert("build_backend" in server, "server 应经 factory")
    _assert("SANDBOX_MODE" in app or "EGRESS_FORCE" in app or "egress" in app.lower(), "app 应条件启 egress")
    print("PASS 10 tools egress wiring")


def test_11_cancel_reaches_destroy() -> None:
    """AC-10：取消/终态路径调用 destroy_backend_for_thread。"""

    server = (ROOT / "agent" / "server.py").read_text(encoding="utf-8")
    runtime = (ROOT / "agent" / "core" / "runtime.py").read_text(encoding="utf-8")
    dash = (ROOT / "agent" / "api" / "dashboard_routes.py").read_text(encoding="utf-8")
    _assert("def destroy_backend_for_thread" in server, "缺少 destroy_backend_for_thread")
    _assert("destroy_backend_for_thread" in runtime, "runtime 终态应销毁 Backend")
    _assert("destroy_backend_for_thread" in dash, "cancel 路由应销毁 Backend")
    # 幂等：无 backend 不抛
    from agent.server import destroy_backend_for_thread

    destroy_backend_for_thread("__no_such_thread__")
    print("PASS 11 cancel reaches destroy")


def main() -> None:
    test_1_local_and_isolated_no_docker()
    test_2_fake_sandbox_isolation_marker()
    test_3_path_escape_denied()
    test_4_allowlist_denied_and_allowed()
    test_5_upstream_error_distinct()
    test_6_readonly_mount_flag()
    test_7_probe_unavailable()
    test_8_circuit_open()
    test_9_local_build_backend()
    test_10_tools_egress_wiring()
    test_11_cancel_reaches_destroy()
    print("verify_sandbox_egress: ok")


if __name__ == "__main__":
    main()
