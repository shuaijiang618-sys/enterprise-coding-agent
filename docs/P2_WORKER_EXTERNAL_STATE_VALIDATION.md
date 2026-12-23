# P2 Worker + 外置状态（Redis/PG）· 验证报告（Validate）

> **对照原始规格**：`spec.md` v1.0.0-clarified（P2-Worker-External-State）  
> **方案 / 任务**：`plan.md` v1.1.0 · `tasks.md` v1.0.2 · `constitution.md` §3 / §8  
> **归档副本**：`docs/P2_WORKER_EXTERNAL_STATE_{SPEC,PLAN,TASKS}.md`  
> **验证日期**：2026-12-13  
> **环境**：macOS · 系统 `python3`（无完整 deepagents/Redis/PG 联调）· 契约以替身 + 源码门禁为主  

---

## 0. Validate 结论（先看）

| 维度 | 结论 |
|---|---|
| 是否仅「能启动」 | **否**：按 Spec AC-1～11 建验收表并附契约/源码证据 |
| Spec AC（契约 + 源码） | **通过**（替身门禁）；真 Redis/PG/独立 Worker E2E **未跑** |
| 回归（P0/P1/P2 相关 verify） | **通过**（见 §4）；Validate 中发现并修复 `verify_run_control` 与编排入口不一致 |
| 回流 Clarify / Plan / Tasks | **否** |
| 回流 Implement | **是（已完成）**：适配 `verify_run_control` 源码契约至 `accept_and_dispatch` |
| **合并建议** | **有条件合并**（Conditional） |

---

## 1. 验收表（Spec AC × 证据）

| 验收标准 | 实现证据 | 自动化测试 | 人工审查结果 |
|---|---|---|---|
| **AC-1** 受理与执行分离 | `accept_and_dispatch` 长任务只 `enqueue`；`process_claimed_job` / Worker / local consumer 执行；状态 `queued→running→终态` | `verify_worker_runtime`：coding 入队且 accept 路径不调 Agent | ☑ 结构满足；☐ 真 external 双进程 E2E |
| **AC-2** 同 run 不双跑 | `try_acquire_run` / Redis `SET claim:{run_id} NX`；`BRPOPLPUSH` | `verify_worker_runtime` 互斥 claim；T4/T5 源码 | ☑ 替身；☐ 双 Worker 真 Redis |
| **AC-3** 跨实例查业务状态 | `PostgresStore` + 共享 Store URL；local 双 `LocalSqliteStore` 同路径 | 共享 Store 读 PASS | ☑ local 证据；☐ 真 PG 双 API |
| **AC-4** 跨实例续看过程 | `EventBus`（local fanout / Redis Stream `agent:events:{run_id}`）；dashboard SSE 订阅总线 | EventBus 订阅 PASS；dashboard 源码含 EventBus 订阅循环 | ☑ 协议路径；☐ 真双 ASGI+Redis Stream |
| **AC-5** 取消达执行者 | `request_cancel`；`process_claimed_job` 见取消不调 Agent；终态 cancelled | 取消短路 `agent_calls==[]` PASS；`verify_run_control` 取消契约 | ☑ 替身；☐ 执行中 Abort E2E |
| **AC-6** 同会话互斥 | `RunControl.try_begin_run` → 409 `thread_busy` | `verify_run_control` registry + orch 含 `try_begin_run`；dashboard 409 | ☑ |
| **AC-7** 同仓写互斥 | `lock:repo-write` / registry 写槽 → 409 `repo_write_busy` | `verify_run_control` registry 测写冲突 | ☑ |
| **AC-8** 本地退化 | 默认 `RUNTIME_MODE=local`；进程内队列+消费者；SQLite | `build_runtime` local PASS；app 启 consumer 源码 | ☑ 契约；☐ 真人机主路径一轮（需模型） |
| **AC-9** Checkpoint≠Store | wiring 分装配；两 URL 校验；Repo Memory 仍 SQLite | store is not checkpointer PASS；D9 源码 | ☑ |
| **AC-10** 过程协议兼容 | SSE 仍 `text_delta`/`done` 等；仅换 EventBus 来源 | dashboard/streaming 源码保留事件名 | ☑ |
| **AC-11** 契约可测 | `scripts/verify_worker_runtime.py` | **`verify_worker_runtime: ok`** | ☑ |

### 1.1 Clarify W1–W8

| 条目 | 结果 | 证据 |
|---|---|---|
| W1 MVP 范围 | **通过** | 无分队列/限流大盘代码 |
| W2 默认 local | **通过** | `RUNTIME_MODE` 默认 local |
| W3 sync/inspect 不入队 | **通过** | `short_path` + 契约 |
| W4 同 run 至多一执行 | **通过** | claim NX |
| W5 租约过期 failed 不重入队 | **通过** | `lease_expired`；无 requeue |
| W6 未领取超时 | **通过** | `unclaimed_timeout` |
| W7 SSE 协议不改 | **通过** | AC-10 |
| W8 替身门禁 | **通过** | AC-11 |

---

## 2. 模板焦点项映射

> 通用模板「计划修改 / 多轮研究…」偏研究 Agent；本 Spec 为 **Worker/外置状态**。按下表做等价审查。

| 模板焦点 | 本 Spec 等价 | 结论 |
|---|---|---|
| 计划修改 | 未改 HITL/方案确认业务含义 | **N/A（不破坏）** |
| 多轮研究 | Out of Scope | **N/A** |
| 资料去重 | 同 `run_id` 不双跑（claim 互斥） | **通过** |
| 证据追溯 | `finished_reason`（`enqueue_failed`/`lease_expired`/`unclaimed_timeout`）；Store runs | **通过** |
| 冲突处理 | 会话/仓写 409；入队失败 503 + 回滚 | **通过** |
| 证据不足 | 队列不可用明确失败，不写幽灵 running | **通过** |
| 中断恢复 | 取消协作停；启动/Worker 收割 stale | **通过（边界）**；☐ 长跑中断真人机 |
| 过程留痕 | EventBus + 既有 `run_events`/SSE | **通过** |

---

## 3. 人工专项审查

### 3.1 状态转移

| 转移 | 审查 |
|---|---|
| 长任务 `queued → running → completed\|failed\|cancelled` | ☑ 编排/consumer 写入 |
| 入队失败 → `failed` + `enqueue_failed` + 释锁 | ☑ |
| 未领取超时 / 租约过期 → `failed` + 固定 reason | ☑ reconcile |
| 取消（未执行/执行中）→ `cancelled` | ☑ 未执行有契约；执行中依赖既有 P0 协作 |

### 3.2 并发边界

| 项 | 审查 |
|---|---|
| 同会话 / 同仓写 | ☑ `verify_run_control` + orch 抢锁 |
| 同 run 双消费者 | ☑ 替身互斥 |
| dashboard 不再直 `Thread(run_agent_task)` 长跑 | ☑ 源码（短路径除外） |

### 3.3 循环上限

| 项 | 审查 |
|---|---|
| `MODEL_CALL_RECURSION_LIMIT` | **未改语义**；本功能不放大限额 |
| AgentRunLimitTracker | **未迁入**队列层 |

### 3.4 报告生成条件

本功能不新增业务报告生成器；本文件为 SDD Validate 产物。

### 3.5 安全控制

| 项 | 审查 |
|---|---|
| 只读任务不因入队获写权 | ☑ `is_write` 仍由 task_kind；短路径/锁语义保留 |
| Checkpoint/Store/Memory 分家 | ☑ AC-9 |
| 取消不自动远程回滚 | ☑ `verify_run_control` 既有断言 |

---

## 4. 全量/回归测试门禁（2026-12-13）

| 脚本 | 结果 |
|---|---|
| `verify_worker_runtime.py` | **PASS** |
| `verify_run_control.py` | **PASS**（已适配编排入口） |
| `verify_middleware_assembly.py` | **PASS** |
| `verify_memory_middleware.py` | **PASS** |
| `verify_context_budget.py` | **PASS** |
| `verify_intent_gate.py` | **PASS** |
| `verify_task_intent.py` | **PASS** |
| `verify_intent_eval.py` | **PASS** |
| `verify_langfuse_trace.py` | **PASS** |

未作为门禁：真 Redis/PG docker 冒烟、完整 deepagents 流式 E2E（本机缺依赖）。

---

## 5. Validate 中发现的问题与处置

| 问题 | 分类 | 处置 |
|---|---|---|
| `verify_run_control` 仍要求 dashboard 字面量 `try_begin_run` | **Implement / 回归契约滞后** | 已改为断言 `accept_and_dispatch` + orchestrator 含 `try_begin_run`；重跑 PASS |
| 真 external 双进程/Redis/PG E2E 未跑 | **环境限制**（非 Spec 回退） | 记入合并条件；不阻塞替身 AC-11 |

**未发现需回 Clarify / Plan / Tasks 的需求或设计错误。**

---

## 6. 已知限制（发布说明）

1. 默认 local；external 需显式配置与 `[external]` 依赖。  
2. 真 Redis/PG/多 Worker 联调为增强证据，非 AC-11 门禁。  
3. 本机无 deepagents 时 checkpointer 可退化为 stub（仅便于契约；生产 Windows/Linux 课程环境仍用 SqliteSaver）。  
4. Repo Memory 仍 SQLite（Plan D10）。  

---

## 7. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-13 | 首版 Validate；AC 表 + 回归；Conditional Merge |
