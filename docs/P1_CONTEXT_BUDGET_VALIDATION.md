# P1 Context Budget / 压缩策略 + 记忆写回兜底 · 验证报告（Validate）

> **对照原始规格**：`spec.md` v1.0.0-clarified（P1-Context-Budget-Memory）  
> **方案 / 任务**：`plan.md` v1.1.0 · `tasks.md` v1.0.1 · `constitution.md`  
> **验证日期**：2026-12-13  
> **环境**：macOS · 系统 `python3` · 无完整 DeepAgents E2E（以无模型脚本 + 源码契约为主）  

---

## 0. Validate 结论（先看）

| 维度 | 结论 |
|---|---|
| 是否仅「能启动」 | **否**：按 Spec AC-1～10 / BR / C1–C8 验收 |
| Spec AC（可自动证据） | **通过** |
| 真实 Agent 长会话 E2E | **未跑**（环境缺完整依赖）→ 合并条件项 |
| 回流 Clarify / Plan / Tasks | **否** |
| 回流 Implement | **否**（本轮无新代码缺陷；先前 AC-1 裁剪补强已在实现中） |
| **合并建议** | **有条件合并**（Conditional） |

---

## 1. 验收表（Spec AC × 证据）

| 验收标准 | 实现证据 | 自动化测试 | 人工审查结果 |
|---|---|---|---|
| **AC-1** 超预算不得全量灌入；历史可回放 | `apply_context_budget` / `ContextBudgetMiddleware` 只改模型 messages **副本**；不改 Checkpoint | `verify_context_budget`：before=181380 → after=30205 ≤32000；最新 human 保留 | ☑ 脚本+源码；☐ 产品侧历史回放联调（Checkpoint 未改，风险低） |
| **AC-2** 工具输出硬上限 | 工具类截断至 `TOOL_OUTPUT_MAX_CHARS=8000` + `…[truncated]` | 单条超长 tool 断言 PASS | ☑ |
| **AC-3** 失败堆栈截断 | 错误类 ≤ `ERROR_STACK_MAX_CHARS=2000` | Traceback 夹具 PASS | ☑ |
| **AC-4** 分层保护近轮/记忆优先于旧工具 | 近 `CONTEXT_KEEP_TURNS=6` 保护区；区外工具 omit/丢弃 | 旧长 tool + 近轮夹具 PASS | ☑；「方案要点」依赖消息仍在近轮/system 中时被保留（启发式，非 NLP 抽取） |
| **AC-5** 兜底写回生效 | `MemoryUpdateMiddleware` 已挂入；主路径未 `mark_written` 时可走 `after_agent` | 挂载断言 PASS；**after_agent 真写 Store 的 E2E 未跑** | ☑ 装配；☐ 有仓有 Store 的联调 |
| **AC-6** 主路径+兜底不重复 | `mark_memory_written` + `_normalize_recent_fact` 最近一条全等不追加 | 标记层 + 去重源码/夹具 PASS | ☑；时序上 after_agent 可能先于 runtime 主路径，内容去重为第二道闸 |
| **AC-7** 敏感跳过 | `SENSITIVE_MARKERS`（api_key/私钥/.env 等） | 源码断言 PASS | ☑ |
| **AC-8** 取消/失败不写 | `mark_memory_skip` 于 cancel/fail；middleware `should_skip` | 标记层 PASS | ☑；☐ 取消后 after_agent 是否仍触发需框架联调 |
| **AC-9** 体量可对照 | 日志 `context_budget: before/after`；脚本打印 | after&lt;before 且 ≤budget PASS | ☑ |
| **AC-10** 兜底已挂入 | `server.py` middleware 含 `MemoryUpdateMiddleware`（ToolError 之后） | 源码顺序断言 PASS | ☑ |

### 1.1 BR / Clarify（C1–C8）

| 条目 | 结果 | 证据 |
|---|---|---|
| C1 预算 32k 字符 | **通过** | `CONTEXT_BUDGET_CHARS=32000` |
| C2 近 6 轮 | **通过** | `CONTEXT_KEEP_TURNS=6` |
| C3 分层顺序 | **通过** | `context_budget.py` 步骤 2→5 |
| C4 工具 8k | **通过** | `TOOL_OUTPUT_MAX_CHARS` |
| C5 不强制 auto-compact | **通过** | 仍挂 summarization **工具**中间件，Budget 不自动 compact |
| C6 同轮去重 | **通过** | run_id 标记 + recent 精确去重 |
| C7 取消/失败不写 | **通过** | `mark_memory_skip` |
| C8 不对用户提示压缩 | **通过** | UI 无相关文案；仅 logger |
| BR-B4 历史可回放 | **通过（设计）** | Budget 不删 Checkpoint |
| BR-O2 敏感不进记忆 | **通过** | AC-7 |

---

## 2. 模板焦点项映射

> 通用模板中「多轮研究 / 资料去重 / 报告生成」等属研究 Agent；本 Spec 为上下文预算与记忆兜底。

| 模板焦点 | 本 Spec 等价 | 结论 |
|---|---|---|
| 计划修改 | 不改变 HITL；方案要点在近轮/system 中优先于旧工具（AC-4） | **通过（契约）** |
| 多轮研究 | Out of Scope | **N/A** |
| 资料去重 | 仓库记忆「最近结论」精确去重（AC-6/D12） | **通过** |
| 证据追溯 | `context_budget` / MemoryUpdate 日志；Intent 非本功能 | **通过** |
| 冲突处理 | 预算冲突时分层裁剪；写记忆 written vs skip | **通过** |
| 证据不足 | 超预算仍保最新 human（D13）；敏感则跳过写记忆 | **通过** |
| 中断恢复 | 取消→skip 不写记忆（AC-8）；会话取消属上一 P0 | **通过（记忆策略）** |
| 过程留痕 | before/after 日志；记忆写跳过原因日志 | **通过** |

---

## 3. 人工专项审查

### 3.1 状态转移（上下文 / 记忆）

| 转移 | 审查 |
|---|---|
| 模型调用前 messages → 裁剪后 request | **通过（源码+脚本）** |
| Checkpoint 历史不变 | **通过（设计：只改副本）** |
| 成功 + final_answer → mark_written | **通过（runtime 源码）** |
| 取消/失败 → mark_skip | **通过（runtime 源码）** |
| after_agent：无 run_id / skip / 敏感 → 不写 | **通过（middleware 源码）** |

### 3.2 并发边界

| 项 | 审查 |
|---|---|
| 本 Spec 无会话/仓锁 | **N/A**；`verify_run_control` 本轮 **PASS**（无回归） |
| 写记忆标记 | contextvars（同 worker 线程）；跨线程取消主要靠 worker 内 skip |

### 3.3 循环上限

| 项 | 审查 |
|---|---|
| Budget 为字符串扫描，无额外模型循环 | **通过** |
| 既有 ModelCallLimit 仍挂载 | **通过（server 列表）** |
| C5 不因超预算强制再调模型 compact | **通过** |

### 3.4 报告生成条件

| 项 | 审查 |
|---|---|
| 研究报告 | **N/A** |
| 评测/体量「报告」= before/after 指标 | **通过（AC-9）** |

### 3.5 安全控制

| 项 | 审查 |
|---|---|
| 敏感不写记忆 | **通过（AC-7）** |
| 不对用户展示压缩细节 | **通过（C8）** |
| 不放宽只读写权限 | **通过（未改权限模型）** |
| 注入记忆仍截断 | **通过（REPO_MEMORY_INJECT_CHARS=6000）** |

---

## 4. 全量测试运行记录（本轮）

| 脚本 | 结果 |
|---|---|
| `verify_context_budget.py` | **PASS** |
| `verify_memory_middleware.py` | **PASS** |
| `verify_intent_gate.py` | **PASS** |
| `verify_intent_eval.py` | **PASS** |
| `verify_run_control.py` | **PASS** |
| `verify_task_intent.py` | **PASS** |

---

## 5. 缺陷与回流裁定

| 发现 | 严重度 | 回流 | 处理 |
|---|---|---|---|
| after_agent 真写 Store E2E 未跑 | 条件项 | 环境联调 | 合并记录标注 |
| after_agent 可能早于 runtime 主路径写 | 已知时序 | 已用内容去重补强；非 Spec 错 | 保持；可选后续 plan 注明 |
| Spec/Plan/Tasks 不一致 | — | **无** | — |

**本轮不触发** Clarify / Plan / Tasks / Implement 回退。

---

## 6. 产物索引

| 产物 | 路径 |
|---|---|
| 本验证报告 | `docs/P1_CONTEXT_BUDGET_VALIDATION.md` |
| 合并记录 | `docs/P1_CONTEXT_BUDGET_MERGE_RECORD.md` |
| 原始规格 | `spec.md` |

---

## 7. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v0.9 | 2026-12-13 | Implement T10 初稿 |
| **v1.0** | **2026-12-13** | 正式 Validate：完整验收表、模板映射、专项审查、6 项脚本全绿、合并条件 |
