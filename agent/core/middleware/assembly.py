"""按 task_kind 解析并构建中间件链（plan D4–D9 / D14 / D16）。"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import Any

from agent.core.middleware.registry import REGISTRY, get_factory
from agent.core.middleware.registry_config import (
    DEFAULT_ENTRIES,
    TASK_KIND_OVERRIDES,
    ConfigEntry,
    ConfigOverride,
)

logger = logging.getLogger("agent.run.middleware.assembly")

MiddlewareEntry = ConfigEntry


class MiddlewareAssemblyError(ValueError):
    """装配声明非法（未知名、默认表重名等）。"""


@dataclass(frozen=True)
class BuildContext:
    task_kind: str
    backend: Any
    main_model: Any
    agent_backend: Any


def resolve_entries(
    task_kind: str,
    *,
    tenant_id: str | None = None,
) -> list[MiddlewareEntry]:
    """合并默认表与 task_kind 覆盖，校验并稳定排序。"""

    if tenant_id:
        logger.debug(
            "middleware assembly: tenant_id=%s ignored (not landed)",
            tenant_id,
        )

    seen_default: set[str] = set()
    for entry in DEFAULT_ENTRIES:
        if entry.name in seen_default:
            raise MiddlewareAssemblyError(
                f"DEFAULT_ENTRIES 重复 name: {entry.name}"
            )
        seen_default.add(entry.name)

    merged: dict[str, MiddlewareEntry] = {
        entry.name: entry for entry in DEFAULT_ENTRIES
    }

    overrides = TASK_KIND_OVERRIDES.get(str(task_kind), [])
    seen_override: set[str] = set()
    for ov in overrides:
        if not isinstance(ov, ConfigOverride):
            raise MiddlewareAssemblyError(f"非法覆盖项类型: {type(ov)!r}")
        if ov.name in seen_override:
            logger.warning(
                "middleware override duplicate name=%s task_kind=%s (latter wins)",
                ov.name,
                task_kind,
            )
        seen_override.add(ov.name)
        if ov.name not in REGISTRY:
            raise MiddlewareAssemblyError(f"未知中间件能力名: {ov.name}")
        if ov.name not in merged:
            raise MiddlewareAssemblyError(
                f"覆盖指向未在默认表中的 name: {ov.name}"
            )
        base = merged[ov.name]
        merged[ov.name] = replace(
            base,
            enabled=base.enabled if ov.enabled is None else ov.enabled,
            order=base.order if ov.order is None else ov.order,
        )

    for name in merged:
        if name not in REGISTRY:
            raise MiddlewareAssemblyError(f"未知中间件能力名: {name}")

    ordered = sorted(merged.values(), key=lambda e: (e.order, e.name))
    return ordered


def build_middleware_chain(
    *,
    task_kind: str,
    backend: Any,
    main_model: Any,
    agent_backend: Any,
    tenant_id: str | None = None,
) -> list[Any]:
    """按声明实例化启用的中间件，并打装配清单日志。"""

    entries = resolve_entries(task_kind, tenant_id=tenant_id)
    ctx = BuildContext(
        task_kind=str(task_kind),
        backend=backend,
        main_model=main_model,
        agent_backend=agent_backend,
    )
    chain: list[Any] = []
    enabled_names: list[str] = []
    for entry in entries:
        if not entry.enabled:
            logger.info(
                "middleware_disabled name=%s task_kind=%s",
                entry.name,
                task_kind,
            )
            continue
        try:
            factory = get_factory(entry.name)
        except KeyError as exc:
            raise MiddlewareAssemblyError(
                f"未知中间件能力名: {entry.name}"
            ) from exc
        chain.append(factory(ctx))
        enabled_names.append(entry.name)

    logger.info(
        "middleware_assembly task_kind=%s chain=%s",
        task_kind,
        ",".join(enabled_names),
    )
    return chain
