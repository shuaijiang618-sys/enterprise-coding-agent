# PLAN：Middleware 可配置装配（按 task_kind）

> 文档类型：SDD · 第 4 步 Plan  
> 功能代号：P2-Middleware-Configurable-Assembly  
> 版本：v1.1.0  
> 更新日期：2026-12-13  
> 依据：`spec.md`（v1.0.0-clarified）、`constitution.md` §3.6、`AGENTS_副本2.md`  
> 状态：**设计已拍板** · 待 Tasks / Implement  
> 上一功能 Plan：`docs/P1_LANGFUSE_TRACE_PLAN.md`

### Plan 通过标准自检（复检后）

| 标准 | 结论 |
|---|---|
| Spec 每条 AC 有对应设计 | **通过**（§5；AC-8 补强为「默认启用集含清洗/限额/错误恢复」） |
| 无待定 / 无双轨可选方案 | **通过**（已删「可选导出 / 或演示 / 双日志开关」） |
| 设计决策无矛盾 | **通过**（§3.0；D6/D7 分层；去掉「顺序死结」歧义） |

---

## 0. 约束

1. 不改 `spec.md` 范围、AC、M1–M8。  
2. 服从 `constitution.md`：横切顺序可解释；不削弱默认安全基线。  
3. 本 Plan **唯一**实现路径。  
4. 不纳入：租户 IAM、热加载第三方插件、streaming `AgentRunLimitTracker` 迁入、Langfuse 进装配表、改前端。

---

## 1. 一句话方案

用 **内置 Registry**（稳定名 → 工厂）+ **默认声明表**（等价今日 `server.py` 硬编码八件套）按 `task_kind` 做启用/顺序覆盖；`get_agent` **只**通过 `build_middleware_chain(...)` 取列表；装配结果打结构化日志；未知能力名或默认表重复名 → **抛错失败**。

---

## 2. 已拍板决策一览

| ID | 决策 |
|---|---|
| **D1** | 稳定能力名（全局唯一）：`context_injection`、`message_sanitize`、`tool_sanitize`、`context_budget`、`summarization`、`model_call_limit`、`tool_error`、`memory_update` |
| **D2** | 默认 order：injection=10, message_sanitize=20, tool_sanitize=30, context_budget=40, summarization=50, model_call_limit=60, tool_error=70, memory_update=80；**全部 enabled=true** |
| **D3** | 配置载体：仅 `agent/core/middleware/registry_config.py` 的 `DEFAULT_ENTRIES` + `TASK_KIND_OVERRIDES`；**不读** YAML/JSON；**不**另设日志环境变量（清单一律 `logger.info`，见 D9） |
| **D4** | 合并：默认表为底；`TASK_KIND_OVERRIDES.get(task_kind, [])` 按 name 覆盖 `enabled`/`order`（字段为 `None` 则不改）；未知 task_kind → 空覆盖 = 纯默认 |
| **D5** | 覆盖或默认中出现 **REGISTRY 未注册** 的 name → 抛 `MiddlewareAssemblyError`；禁止跳过 |
| **D6** | 排序：`order` 升序，其次 `name` 字典序。同 `order`、不同 `name` → **允许**（靠字典序稳定）。**默认表**内禁止重复 `name`（校验失败） |
| **D7** | **覆盖列表**内同一 `name` 出现多次 → **后者覆盖前者** + `logger.warning`（与 D6「默认表禁重名」分层，不冲突） |
| **D8** | 任一能力均可显式 `enabled=false`；关闭时必打 `middleware_disabled name=... task_kind=...`。默认表中安全/稳定四件套（`message_sanitize`、`tool_sanitize`、`model_call_limit`、`tool_error`）必须为 enabled=true |
| **D9** | `build_middleware_chain(*, task_kind, backend, main_model, agent_backend) -> list`；仅实例化 enabled；`logger.info("middleware_assembly task_kind=%s chain=%s", ...)`，`chain` 为启用名有序 CSV |
| **D10** | `server.get_agent` 删除内联八件套字面量，只调用 `build_middleware_chain` |
| **D11** | `REGISTRY` 在 `registry.py`；`MODEL_CALL_RECURSION_LIMIT` 迁入 `settings.py`（默认 5000）；server 与 registry 同读 settings；registry **不** import server |
| **D12** | `BuildContext`：`task_kind`, `backend`, `main_model`, `agent_backend` |
| **D13** | streaming 限额、Langfuse **不**进 REGISTRY |
| **D14** | `resolve_entries(task_kind, *, tenant_id: str \| None = None)`；`tenant_id` 非空仅 `logger.debug` 忽略（未落地） |
| **D15** | `scripts/verify_middleware_assembly.py` |
| **D16** | `MiddlewareAssemblyError(ValueError)` 定义于 `assembly.py` |
| **D17** | `middleware/__init__.py` **必须**导出：`build_middleware_chain`、`resolve_entries`、`MiddlewareAssemblyError`（不再「可选」） |

---

## 3. 设计

### 3.0 一致性

| 主题 | 唯一约定 |
|---|---|
| 默认链 | 仅 D2 八项全开 |
| 装配入口 | 仅 `build_middleware_chain` |
| 失败 | 未知名 / 默认表重名 → 抛错；**不**回退空链、**不**静默忽略 |
| 重名 | 默认表：失败；覆盖列表：后者胜（D6/D7） |
| 同 order | 字典序打破，允许 |
| 清单日志 | 一律 info（D9）；无第二开关 |
| 观测/租户 | 不进表 / 参数预留 |

### 3.1 模块

| 路径 | 职责 |
|---|---|
| `agent/core/middleware/assembly.py` | Entry/Override/BuildContext、`resolve_entries`、`build_middleware_chain`、Error、清单日志 |
| `agent/core/middleware/registry_config.py` | `DEFAULT_ENTRIES`、`TASK_KIND_OVERRIDES = {}` |
| `agent/core/middleware/registry.py` | `REGISTRY`、工厂 |
| `agent/core/settings.py` | `MODEL_CALL_RECURSION_LIMIT` |
| `agent/server.py` | 调用 `build_middleware_chain`；限额改读 settings |
| `agent/core/middleware/__init__.py` | 导出 D17 所列 API |
| `scripts/verify_middleware_assembly.py` | 契约 |

### 3.2 数据结构

```text
MiddlewareEntry(name: str, enabled: bool, order: int)
MiddlewareOverride(name: str, enabled: bool | None = None, order: int | None = None)
BuildContext(task_kind, backend, main_model, agent_backend)
```

### 3.3 工厂映射

| name | 工厂 |
|---|---|
| `context_injection` | `ContextInjectionMiddleware()` |
| `message_sanitize` | `MessageSanitizeMiddleware()` |
| `tool_sanitize` | `SanitizeToolInputsMiddleware(backend=ctx.backend)` |
| `context_budget` | `ContextBudgetMiddleware()` |
| `summarization` | `create_summarization_tool_middleware(ctx.main_model, ctx.agent_backend)` |
| `model_call_limit` | `ModelCallLimitMiddleware(run_limit=MODEL_CALL_RECURSION_LIMIT, exit_behavior="end")` |
| `tool_error` | `ToolErrorMiddleware(backend=ctx.backend)` |
| `memory_update` | `MemoryUpdateMiddleware()` |

### 3.4 生产 overrides

`TASK_KIND_OVERRIDES = {}`。AC-2 差异化由契约脚本 **monkeypatch** 注入临时覆盖验证，不把演示差异写入生产默认。

### 3.5 get_agent

```text
middleware=build_middleware_chain(
    task_kind=task_kind,
    backend=backend,
    main_model=main_model,
    agent_backend=agent_backend,
)
```

### 3.6 租户扩展点（注释）

```text
# Future: tenant > task_kind > default
# resolve_entries(task_kind, tenant_id=None)
```

---

## 4. 文件变更清单

| 动作 | 文件 |
|---|---|
| 新 | `assembly.py`、`registry_config.py`、`registry.py` |
| 改 | `settings.py`、`server.py`、`middleware/__init__.py` |
| 新 | `scripts/verify_middleware_assembly.py` |

---

## 5. AC → 设计映射

| AC | 落点 |
|---|---|
| **AC-1** 默认基线 | D2；overrides 空；默认含安全四件套 |
| **AC-2** 按类型差异 | D4；verify monkeypatch review/qa 或 qa 关某能力 |
| **AC-3** 显式关闭可审计 | D8 + D9 清单仅 enabled；必有 disabled 日志 |
| **AC-4** 未知名失败 | D5 |
| **AC-5** 未声明回退 | D4 空覆盖 |
| **AC-6** 清单可追查 | D9 info 日志 |
| **AC-7** 顺序稳定 | D6 |
| **AC-8** 只读安全 | 不改 permissions；**默认启用集必须含** `message_sanitize`/`tool_sanitize`/`model_call_limit`/`tool_error`（D2/D8） |
| **AC-9** 契约 | D15；§6 六条 |
| **AC-10** 无双轨 | D10 |

---

## 6. 验证设计

`scripts/verify_middleware_assembly.py`：

1. `resolve_entries("coding")` 名序列 == D2 八项顺序。  
2. monkeypatch：`qa` 关闭 `context_budget` → 启用清单无该名。  
3. 未知名 → `MiddlewareAssemblyError`。  
4. 两次 `resolve_entries("planning")` 序列相等。  
5. 默认 `build_middleware_chain`（可用假 ctx）实例数 == 8。  
6. `server.py` 含 `build_middleware_chain`，且 `create_deep_agent` 处无完整八类中间件字面量并列 list。

---

## 7. 风险

| 风险 | 处置 |
|---|---|
| summarization 签名变化 | 与现 server 调用一致 |
| 循环导入 | 限额只在 settings；registry 不 import server |

---

## 8. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 D1–D16 |
| v1.1.0 | 2026-12-13 | 质检：消 D6/D7 矛盾；删可选导出/双日志；澄清同 order；AC-8 补强；D17 |
