# PLAN：Langfuse 最小 trace（run_id 贯通 intent / model / tool）

> 文档类型：SDD · 第 4 步 Plan  
> 功能代号：P1-Observability-Minimal-Trace  
> 版本：v1.1.0  
> 更新日期：2026-12-13  
> 依据：`spec.md`（v1.0.0-clarified）、`constitution.md` §5.3、`AGENTS_副本2.md`  
> 状态：**设计已拍板** · 待 Tasks / Implement  
> 上一功能 Plan：`docs/P1_CONTEXT_BUDGET_PLAN.md`

### Plan 通过标准自检（复检后）

| 标准 | 结论 |
|---|---|
| Spec 每条 AC 有对应设计 | **通过**（§5；v1.1 补齐 AC-5/AC-6 落点） |
| 无待定 / 无双轨可选方案 | **通过**（已删「或 / 若需要」双轨措辞） |
| 设计决策无矛盾 | **通过**（§3.0；脱敏与采集路径已对齐） |

---

## 0. 约束

1. 不改 `spec.md` 范围、AC、L1–L8。  
2. 服从 `constitution.md`：对外 tracing 默认可关、可脱敏；失败不挡主任务；用统一运行标识关联。  
3. 本 Plan **唯一**实现路径；Implement 不得另选未记载方案。  
4. 不纳入：经营面板、Dataset/Score 闭环、HITL/Git/SSE/SubAgent 全量跨度、改前端 SSE、改意图/预算业务语义。

---

## 1. 一句话方案

默认关闭；显式开启且密钥齐全时，用 **Langfuse Python SDK** 按 `run_id` 播种确定性 `trace_id`，写入 **意图 span**，并用 **LangChain CallbackHandler**（同一 seed trace）采集 **模型 / 工具**；客户端级 **mask=summarize_for_trace** 统一脱敏截断；任何观测异常吞掉只打日志。

---

## 2. 已拍板决策一览

| ID | 决策 |
|---|---|
| **D1** | 厂商 / SDK = **`langfuse` Python 包**（`pyproject.toml`：`langfuse>=3.0,<5.0`）；API：`langfuse.langchain.CallbackHandler`、`langfuse.get_client`、`Langfuse.create_trace_id` |
| **D2** | **开启条件**（同时满足）：`LANGFUSE_ENABLED` ∈ `{1,true,yes,on}`（大小写不敏感）**且** `LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY` 均非空。否则 **关闭**（缺一即关）。默认 `LANGFUSE_ENABLED` 未设 → False |
| **D3** | `LANGFUSE_HOST`：非空则传给 client；**空字符串则不传 host 参数**（用 SDK 默认）。不是第二套开关 |
| **D4** | 业务主关联键 = 现网 **`run_id` 字符串**；每条根观察 / 意图 span 的 **metadata.run_id**（及 `metadata.thread_id`）必须写入 |
| **D5** | Langfuse 线格式 `trace_id` = `Langfuse.create_trace_id(seed=run_id)`（32 hex）。**不是**第二套业务主 ID；人排障与互跳一律用 **metadata.run_id** / `runs.run_id` |
| **D6** | 生命周期固定：`begin_run_trace` → `record_intent_observation` → `stream_events(..., callbacks=…)` → `end_run_trace` / `flush`（均 best-effort） |
| **D7** | 意图观测**只**在持有 `run_id` 的调用方触发：`runtime` 主路径在 `classify_with_decision`（或已有 `IntentDecision`）之后调用；**禁止**在 `classify_task_kind` / `classify_with_decision` 内部联网。`dashboard_routes` **不**写意图 span（只做路由用的分类）；避免双写 |
| **D8** | 模型 / 工具采集：**仅** `CallbackHandler(trace_context={"trace_id": seeded(run_id)})` 注入 `run_agent_with_event_stream` 的 `config["callbacks"]`。**禁止**再挂 ObservabilityMiddleware（防双计） |
| **D9** | `LANGFUSE_SUMMARY_MAX_CHARS=500`（`_parse_positive_int`，非法回退 500）；截断后缀固定 `\n…[truncated]` |
| **D10** | `summarize_for_trace`：`mask_token` + 剥 `Bearer …` / `sk-…` / `api_key=` / `token=`；失败 → `[redacted]`；再按 D9 截断 |
| **D11** | 所有 facade API **永不向调用方抛出**；`logger.warning` / `exception` |
| **D12** | `is_enabled()==False` → 全部空操作；`get_langchain_callbacks` → `[]` |
| **D13** | 互跳主键：`runs.run_id` ↔ `metadata.run_id`。**不改** `run_events` 表结构；**不改** SSE 协议。产品侧「看见 run_id」以 `runs` 表及现有已带 `run_id` 的消息/事件 id 为准（满足 L7，不要求 run_events 行级新列） |
| **D14** | 门禁脚本：`scripts/verify_langfuse_trace.py`（假客户端）；不要求真实账号 |
| **D15** | 取消路径：`end_run_trace(status="cancelled")` best-effort；**不得**阻塞取消 |
| **D16** | 脱敏覆盖面（消 AC-6 缺口）：`get_client()` **必须**以 `mask=summarize_for_trace`（或当前 SDK 等价「全局 mask 回调」参数名）初始化；意图 span 的 input/output **额外**再走一遍 `summarize_for_trace`。禁止打开会增大 raw 原文入库的 debug/verbose 开关 |
| **D17** | AC-5 语义对齐：Spec 中「开启但无凭证」在本实现映射为 **D2 未就绪 → 关闭空操作**（不算开启成功）；「开启且凭证齐但目标不可达 / 导出抛错」→ **D11** 吞异常 + 告警日志，主任务继续 |
| **D18** | `stream_events` 的 `configurable` **必须**含 `thread_id` 与 `run_id`（与 MemoryUpdate 一致） |
| **D19** | 惰性导入：`langfuse` **仅**在 `is_enabled()` 为真的代码路径 import；关闭时即使未安装包也不因本功能导致启动失败（开发机未 pip 时仍满足 AC-1；正式依赖仍写入 pyproject） |

---

## 3. 设计

### 3.0 一致性（防矛盾）

| 主题 | 唯一约定 |
|---|---|
| 是否开启 | 仅 D2；有 key 未 ENABLED → 关 |
| 业务关联 | 只认 `run_id`；seed trace_id 仅线格式 |
| 模型/工具 | 只 CallbackHandler（D8） |
| 意图 | 只 runtime 调用 facade（D7） |
| 脱敏 | 全局 mask（D16）+ 意图再摘要（D10）；无「Callback 免脱敏」例外 |
| 失败 | 只日志，不改任务业务 status 原因 |
| AC-5 无凭证 | 视为未开启（D17），不是「开启后失败」 |

### 3.1 模块结构（无备选文件）

| 路径 | 职责 |
|---|---|
| `agent/core/observability/__init__.py` | 导出 facade 公共 API |
| `agent/core/observability/redact.py` | `summarize_for_trace` |
| `agent/core/observability/langfuse_facade.py` | `is_enabled` / `begin_run_trace` / `record_intent_observation` / `get_langchain_callbacks` / `end_run_trace` / `flush_traces` |
| `agent/core/settings.py` | D2/D3/D9 配置 |
| `agent/core/streaming_runtime.py` | callbacks + configurable.run_id |
| `agent/core/runtime.py` | begin → intent → stream → finally end |
| `pyproject.toml` | 增加 `langfuse` |
| `scripts/verify_langfuse_trace.py` | 契约测试 |

**不修改** `dashboard_routes.py` 写 span（D7）。若 dashboard 仍 `classify_task_kind` 仅用于路由，保持即可；意图跨度只在 runtime 记一次。

### 3.2 配置

| 常量 | 默认 / 规则 |
|---|---|
| `LANGFUSE_ENABLED` | False |
| `LANGFUSE_PUBLIC_KEY` | `""` |
| `LANGFUSE_SECRET_KEY` | `""` |
| `LANGFUSE_HOST` | `""` → 不传 host |
| `LANGFUSE_SUMMARY_MAX_CHARS` | 500 |

`observability_ready() := LANGFUSE_ENABLED and PUBLIC.strip() and SECRET.strip()`。

### 3.3 Facade（锁定）

```text
is_enabled() -> observability_ready()

begin_run_trace(run_id, *, thread_id, task_kind=None)
  关则 return；seed trace_id；contextvars 保存；根观察 name="agent-run"
  metadata={run_id, thread_id, task_kind}；异常 log 并清 partial

record_intent_observation(run_id, decision)
  关则 return；同 run_id 已记则 return
  span name="intent"；字段：final_kind, model_kind, confidence, gated,
  guard_changed, source；reason 经 summarize_for_trace
  异常 log

get_langchain_callbacks(run_id) -> list
  关则 []；否则 [CallbackHandler(trace_context={"trace_id": seeded})]
  异常 → []

end_run_trace(run_id, *, status)
  更新根观察；flush；清 contextvars；异常 log

flush_traces()
  best-effort flush
```

Client 单例创建时应用 **D16** mask。

### 3.4 装配点

1. `run_agent_with_event_stream`：`configurable={thread_id, run_id}` + `callbacks=get_langchain_callbacks(run_id)`。  
2. `runtime` 凡 `record_run(... running)` 的路径：其后 `begin_run_trace`；在得到 `IntentDecision` 后 `record_intent_observation`；`finally` 最先 best-effort `end_run_trace`（成功 `completed` / 失败 `error` / 取消 `cancelled`）。  
3. sync / inspect：begin + intent + end；**不**调 `stream_events`、不注入 callbacks（AC-8）。

### 3.5 脱敏

所有经 facade 写入的字符串与 client mask 回调，一律 `summarize_for_trace`。  
验证脚本必须断言含 `sk-` 的样例经 mask 后无原文（AC-6）。

### 3.6 依赖

- 保持默认关 LangSmith（`env_utils` 不改开）。  
- Langfuse 惰性 import（D19）。

---

## 4. 文件变更清单

| 动作 | 文件 |
|---|---|
| 改 | `pyproject.toml` |
| 改 | `agent/core/settings.py` |
| 新 | `agent/core/observability/__init__.py` |
| 新 | `agent/core/observability/redact.py` |
| 新 | `agent/core/observability/langfuse_facade.py` |
| 改 | `agent/core/streaming_runtime.py` |
| 改 | `agent/core/runtime.py` |
| 新 | `scripts/verify_langfuse_trace.py` |

---

## 5. AC → 设计映射

| AC | 设计落点 |
|---|---|
| **AC-1** 默认关可跑 | D2 默认关；D12 空操作；D19 惰性 import |
| **AC-2** run_id 贯通三类 | D4–D8、D18；intent span + CallbackHandler 模型/工具 |
| **AC-3** 意图要点 | `record_intent_observation`：`gated` / `guard_changed` / `final_kind` / `confidence` |
| **AC-4** 多轮不串 | 每轮独立 `seed(run_id)` + 新 Handler + 独立 begin/end |
| **AC-5** 故障不挡 | D17（无凭证=未开启）+ D11（开启后导出失败只日志）；契约测抛错不穿透 |
| **AC-6** 脱敏 | D9+D10+D16；契约测 `summarize_for_trace` / mask |
| **AC-7** 互跳 | D13：`runs.run_id` ↔ `metadata.run_id` |
| **AC-8** 短路径 | §3.4.3；无强制模型/工具 span |
| **AC-9** 前端不变 | D13；文件清单无前端 |
| **AC-10** 关闭回归 | D2 关 → D12 空操作，业务路径不变 |

---

## 6. 验证设计（L8）

`scripts/verify_langfuse_trace.py`：

1. 默认 / 无 key → `is_enabled()` False；begin/record/end/get_callbacks 不抛；callbacks=`[]`。  
2. Monkeypatch 假 Recorder + 强制 enabled：begin + record_intent 后含 `run_id` 与 `gated`/`guard_changed` 字段。  
3. `summarize_for_trace` 含 `sk-live-secret` 的样例 → 输出无 `sk-live-secret`。  
4. 同 `run_id` 两次 `record_intent` → 仅一条意图。  
5. 底层 raise → facade 不向调用方抛。  

真实 UI 联调 = 增强证据，不阻塞契约有条件合并。

---

## 7. 风险（非双轨实现）

| 风险 | 处置（仍唯一路径） |
|---|---|
| `stream_events` 未触发 Callback 模型/工具 span | **不**在 Implement 私自改挂 middleware。若契约外联调证实 0 span：停 Implement，**先改 Plan 增补 D 决策**再改 Tasks |
| SDK mask 参数名差异 | Implement 对照锁定主版本文档；参数名可适配，**语义必须等于** D16；若该主版本完全无 mask API：停工改 Plan（改为 middleware 摘要 span 并废 CallbackHandler）——**当前版本假定 mask 可用**；Tasks 含「探测 mask 参数」子步，探测失败则任务失败而非静默跳过脱敏 |

---

## 8. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 D1–D15 |
| v1.1.0 | 2026-12-13 | 质检修复：去双轨措辞；D16–D19；AC-5/AC-6 落点对齐；意图仅 runtime；删 dashboard/settings_bridge 备选 |
