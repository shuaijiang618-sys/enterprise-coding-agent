# P1 Langfuse 最小 trace · 验证报告（Validate）

> **对照原始规格**：`spec.md` v1.0.0-clarified（P1-Observability-Minimal-Trace）  
> **方案 / 任务**：`plan.md` v1.1.0 · `tasks.md` v1.0.1 · `constitution.md` §5.3  
> **验证日期**：2026-12-13  
> **环境**：macOS · 系统 `python3` · 无完整 DeepAgents / 未装通 langfuse 包（以无真实账号契约 + 源码审查为主）  

---

## 0. Validate 结论（先看）

| 维度 | 结论 |
|---|---|
| 是否仅「能启动」 | **否**：按 Spec AC-1～10 / BR / L1–L8 验收 |
| Spec AC（可自动证据） | **通过**（意图/开关/脱敏/失败不挡） |
| 真 Langfuse UI + 模型/工具 span E2E | **未跑** → 合并条件项 |
| 回流 Clarify / Plan / Tasks | **否** |
| 回流 Implement | **否**（本轮 Validate 未发现新缺陷） |
| **合并建议** | **有条件合并**（Conditional） |

---

## 1. 验收表（Spec AC × 证据）

| 验收标准 | 实现证据 | 自动化测试 | 人工审查结果 |
|---|---|---|---|
| **AC-1** 默认关闭可本地跑通 | `LANGFUSE_ENABLED` 默认 False；`is_enabled()` False；惰性 import（D19） | `verify_langfuse_trace` disabled；settings 冒烟 | ☑ |
| **AC-2** run_id 贯通意图/模型/工具 | `begin`+intent span metadata.run_id；`CallbackHandler(trace_context=seed(run_id))` 挂 `stream_events` | 意图：假 Recorder PASS；模型/工具：装配源码 ☑，**真导出 ☐** | ☑ 契约；☐ UI |
| **AC-3** 意图要点可查 | span metadata：`final_kind`/`gated`/`guard_changed`/`confidence` | Recorder 断言 PASS | ☑ |
| **AC-4** 多轮不串 | 每 run 独立 `create_trace_id(seed=run_id)` + 新 Handler + begin/end | 设计+源码 | ☑ 设计；☐ 双轮 E2E |
| **AC-5** 观测故障不挡主路径 | facade 吞异常只打日志；无凭证=未开启（D17） | errors swallowed PASS | ☑ |
| **AC-6** 敏感信息不入库 | `summarize_for_trace` + client mask（D16） | `sk-live-secret` 不可见 PASS | ☑ 摘要；☐ Callback 真载荷抽检 |
| **AC-7** 产品事件可互跳 | `runs.run_id` ↔ `metadata.run_id`（不改 run_events 表） | 设计/源码 | ☑ 约定；☐ 互跳演示 |
| **AC-8** 短路径不强制假跨度 | inspect/sync：begin+intent+end，无 stream callbacks | runtime 源码 | ☑ |
| **AC-9** 前端协议不变 | 无前端/SSE schema 变更 | 文件清单 diff 审查 | ☑ |
| **AC-10** 关闭后行为回归 | 关 → 空操作；业务路径未改语义 | disabled 用例 | ☑ |

### 1.1 Clarify L1–L8 / 关键 BR

| 条目 | 结果 | 证据 |
|---|---|---|
| L1 默认关 | **通过** | settings + verify |
| L2 仅意图+模型+工具 | **通过（契约）** | 无 HITL/Git 强制 span；Callback 挂载在 stream |
| L3 主标识 run_id | **通过** | metadata.run_id；seed 仅线格式 |
| L4 失败不中断 | **通过** | D11 + verify |
| L5 摘要优先 | **通过** | SUMMARY_MAX_CHARS=500 |
| L6 不改 SSE | **通过** | 无前端改动 |
| L7 同 run_id 互跳 | **通过（约定）** | runs 表 |
| L8 无真实账号契约 | **通过** | verify_langfuse_trace |
| BR-S2 开启失败降级 | **通过** | D17/D11 |
| BR-C5 不强制全量跨度 | **通过** | Out of Scope 未实现 |
| 边界：取消 | **通过（源码）** | `trace_status=cancelled` → `end_run_trace` |
| 与 Context Budget 并存 | **通过** | 未改 budget 语义 |

---

## 2. 模板焦点项映射

> 通用模板中「计划修改 / 多轮研究 / 资料去重…」属研究 Agent；本 Spec 为**最小外部观测**。

| 模板焦点 | 本 Spec 等价 | 结论 |
|---|---|---|
| 计划修改 | 不改变 HITL/方案业务；观测只记录事实 | **N/A（不破坏）** |
| 多轮研究 | Out of Scope | **N/A** |
| 资料去重 | 同 run_id 意图只记一次 | **通过**（verify） |
| 证据追溯 | run_id 贯通 intent +（装配）model/tool；与 runs 互跳 | **通过（契约）** |
| 冲突处理 | 开关 vs 凭证：未齐=关；导出失败不改任务 status 原因 | **通过** |
| 证据不足 | 短路径允许无模型/工具 span（AC-8） | **通过** |
| 中断恢复 | 取消路径 end(cancelled)；不阻塞取消 | **通过（源码）** |
| 过程留痕 | 意图 span + CallbackHandler + 本地告警日志 | **通过（契约）** |

---

## 3. 人工专项审查

### 3.1 状态转移

| 转移 | 审查 |
|---|---|
| record_run(running) → begin_run_trace | ☑ runtime / plan / pull / inspect |
| IntentDecision → record_intent_observation | ☑（最终 kind 经 `_decision_with_final_kind`） |
| finally → end_run_trace(completed\|error\|cancelled) | ☑ 最先 best-effort |
| 关闭时 begin/end 空操作 | ☑ |

### 3.2 并发边界

| 项 | 审查 |
|---|---|
| RunRegistry / 写槽 | **未改**（回归 `verify_run_control` PASS） |
| 多轮 Handler | 每 run 新建 callbacks 列表；contextvars 按 run_id |

### 3.3 循环上限

| 项 | 审查 |
|---|---|
| ModelCallLimit / AgentRunLimit | **未改** |
| 观测失败重试拖死主路径 | **无**（不阻塞重试） |

### 3.4 报告生成条件

本功能**不**生成业务报告 / PR 报告；N/A。验收报告本文件为 SDD 产物。

### 3.5 安全控制

| 项 | 审查 |
|---|---|
| 默认关、无密钥不强迫启动 | ☑ |
| 脱敏 summarize + mask 探测 | ☑ 契约；开启后须 D16 |
| 不向浏览器推 raw prompt | ☑ |
| 观测异常不改业务失败原因 | ☑ |

---

## 4. 全量回归（2026-12-13）

| 脚本 | 结果 |
|---|---|
| `verify_langfuse_trace.py` | **PASS** |
| `verify_context_budget.py` | **PASS** |
| `verify_memory_middleware.py` | **PASS** |
| `verify_intent_gate.py` | **PASS** |
| `verify_intent_eval.py` | **PASS**（stable n=40 acc=1.0 false_coding=0） |
| `verify_run_control.py` | **PASS** |
| `verify_task_intent.py` | **PASS**（工具列表因缺 langgraph 跳过子项，主断言通过） |

---

## 5. 回流判定

| 阶段 | 是否回流 | 说明 |
|---|---|---|
| Clarify | **否** | L1–L8 仍成立 |
| Plan | **否** | D1–D19 无需改 |
| Tasks | **否** | T1–T8 已覆盖 |
| Implement | **否** | 本轮无新修 |

---

## 6. 已知限制（发布说明）

1. 本机 `pip install langfuse` 曾网络失败；**默认关闭不依赖安装**。  
2. AC-2 模型/工具 span 以 CallbackHandler 装配为准；真 UI 见 span 为增强证据。  
3. 若联调发现 0 模型/工具 span：**先改 Plan**，禁止 Implement 私自挂 ObservabilityMiddleware。  
4. D16：SDK 无 mask API 时 client 初始化失败并打日志（不静默跳过脱敏）。

---

## 7. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-13 | Implement 后初稿 |
| v1.1 | 2026-12-13 | 正式 Validate：全量回归 + 模板焦点映射 + 人工专项；有条件合并 |
