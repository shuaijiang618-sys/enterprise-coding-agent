#!/usr/bin/env python3
"""Middleware 可配置装配契约测试（plan §6）。"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.core.middleware.assembly import (
    MiddlewareAssemblyError,
    build_middleware_chain,
    resolve_entries,
)
from agent.core.middleware.registry_config import (
    ConfigOverride,
    TASK_KIND_OVERRIDES,
)

EXPECTED = [
    "context_injection",
    "message_sanitize",
    "tool_sanitize",
    "context_budget",
    "summarization",
    "model_call_limit",
    "tool_error",
    "memory_update",
]


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def test_default_coding_order() -> None:
    names = [e.name for e in resolve_entries("coding") if e.enabled]
    _assert(names == EXPECTED, f"coding 默认序列不符: {names}")
    print("PASS default coding order")


def test_override_disable() -> None:
    TASK_KIND_OVERRIDES["qa"] = [ConfigOverride("context_budget", enabled=False)]
    try:
        names = [e.name for e in resolve_entries("qa") if e.enabled]
        _assert("context_budget" not in names, f"qa 应关闭 context_budget: {names}")
        print("PASS override disable")
    finally:
        TASK_KIND_OVERRIDES.clear()


def test_unknown_name() -> None:
    TASK_KIND_OVERRIDES["x"] = [ConfigOverride("no_such_mw", enabled=True)]
    try:
        try:
            resolve_entries("x")
        except MiddlewareAssemblyError:
            print("PASS unknown name")
            return
        raise AssertionError("未知名应抛 MiddlewareAssemblyError")
    finally:
        TASK_KIND_OVERRIDES.clear()


def test_stable_order() -> None:
    a = [e.name for e in resolve_entries("planning")]
    b = [e.name for e in resolve_entries("planning")]
    _assert(a == b, "planning 两次 resolve 应稳定")
    print("PASS stable order")


def test_build_len() -> None:
    # 用轻量桩替换工厂，避免本机缺 deepagents/langgraph 时无法实例化真实中间件；
    # 仍验证「resolve → 对 enabled 调工厂 → 得到 8 个实例」装配路径。
    from agent.core.middleware import registry as reg

    original = dict(reg.REGISTRY)
    try:
        for key in list(reg.REGISTRY):
            reg.REGISTRY[key] = lambda ctx, _k=key: SimpleNamespace(name=_k)
        chain = build_middleware_chain(
            task_kind="coding",
            backend=object(),
            main_model=SimpleNamespace(),
            agent_backend=SimpleNamespace(),
        )
        _assert(len(chain) == 8, f"默认实例数应为 8，实际 {len(chain)}")
        print("PASS build len==8")
    finally:
        reg.REGISTRY.clear()
        reg.REGISTRY.update(original)


def test_server_wired() -> None:
    text = (ROOT / "agent" / "server.py").read_text(encoding="utf-8")
    _assert("build_middleware_chain" in text, "server 应调用 build_middleware_chain")
    # create_deep_agent 段内不应再出现八件套字面量构造
    after = text.split("create_deep_agent", 1)[-1]
    mid = after.split("skills=", 1)[0]
    _assert(
        "ContextInjectionMiddleware()" not in mid,
        "create_deep_agent 处不应残留 ContextInjectionMiddleware()",
    )
    print("PASS server wired")


def main() -> int:
    try:
        test_default_coding_order()
        test_override_disable()
        test_unknown_name()
        test_stable_order()
        test_build_len()
        test_server_wired()
    except Exception as exc:
        print(f"FAIL: {exc}")
        return 1
    print("ALL PASS verify_middleware_assembly")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
