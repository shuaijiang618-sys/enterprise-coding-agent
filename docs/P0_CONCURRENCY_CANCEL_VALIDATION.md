# P0 同会话/同仓并发 + 可取消 · 验证报告（Validate）

> **对照原始规格**：`spec.md` v1.0.0-clarified（P0-Concurrency-Cancel）  
> **方案 / 任务**：`plan.md` v1.0.0 · `tasks.md` v1.1.0 · `constitution.md` v1.0.0  
> **联调清单**：`docs/P0_CONCURRENCY_CANCEL_LOCAL_CHECKLIST.md`  
> **验证日期**：2026-12-13  
> **验证环境**：macOS darwin 27.2 · 系统 `python3` 3.12.10 · 仓库 Windows 风格 `.venv` **不可用**  
> **自动预检**：`python3 scripts/verify_run_control.py` → **ok**  

---

## 0. Validate 结论（先看）

| 维度 | 结论 |
|---|---|
| 规格符合性（AC / BR / A1–A8） | **有条件通过**：核心互斥、取消契约、Store 终态、API/前端接线有自动化 + 源码证据；**AC-6 / AC-10 / AC-11 端到端人工联调未勾选** |
| 是否仅「能启动」 | **否**：本报告按 Spec 行为验收，不以 health 代替 |
| 是否回 Clarify | **否**（规格无歧义、A1–A8 已确认） |
| 是否回 Plan | **否**（实现未偏离 plan 架构；单进程 Registry 与 409/cancel 设计一致） |
| 是否回 Tasks | **否**（T1–T14 交付物齐全；无任务拆解错误需重开） |
| 是否回 Implement | **部分**：补齐 L1/L3/L5/L9 人工联调证据后，方可认定「全部 AC 通过」；本机完整 `verify_*.py` 需可用 DeepAgents/LangGraph 环境 |
| **合并建议** | **有条件合并**：可合入教学/单机分支，但须在合并记录中标注「E2E 人工项待办」；**不得**宣称 Spec 全绿 |

---

## 1. 验收表（Spec AC × 证据）

| 验收标准 | 实现证据 | 自动化测试 | 人工审查结果 |
|---|---|---|---|
| **AC-1** 同会话拒绝并行 | `RunRegistry.try_begin_run` 同 `thread_id` 抛 `thread_busy`；`dashboard_routes._post_streaming_response` 捕获 → HTTP **409** `detail={code,message}`；冲突前不 `initialize_task_record` | `verify_run_control.test_registry` 断言 `thread_busy`；源码契约含 `try_begin_run`/`409` | ☐ 未勾联调 L1（双发/两标签）；前端另有 `streaming` 挡连点 |
| **AC-2** 终态后可再开 | `end_run` 释放会话槽；`cancelled`/`completed`/`failed`/`awaiting_approval` 不占槽（plan §3.2） | `end_run` 后二次 `try_begin_run` 通过 | ☐ 联调 L2 未勾 |
| **AC-3** 不同仓互不影响 | 写槽按规范化 `repo_key`；不同 key 可并行 | 双 write 不同 `repo_key` 通过 | ☐ 联调 L6 未勾 |
| **AC-4** 同仓跨会话写冲突 | 同规范化 key + `is_write` → `repo_write_busy` → 409 | `Owner/Repo.git` vs `owner/repo` 归一后冲突通过 | ☐ 联调 L5 未勾 |
| **AC-5** 读写组合（A3） | 只读不占 `_repo_write_owner`；写+读 / 读+写允许 | registry 读写组合断言通过 | ☐ 联调 L7 未勾；「只读不得升级写副作用」依赖既有权限模型（本规格不改授权，BR-K3） |
| **AC-6** 取消执行中 | `POST .../cancel` → `request_cancel`；streaming/runtime 轮询 `is_cancelled` → `AgentRunCancelled` → `_finish_cancelled`（Store=`cancelled`，文案「已取消」）；前端「停止」=`AbortController` | Registry cancel 旗标自动化；源码含取消路径；**无带模型的取消 E2E 自动测** | ☐ **必须**联调 L3（点停止→「已取消」） |
| **AC-7** 取消后可开新跑 | 取消收尾 `end_run`；槽释放后可再 `try_begin_run` | cancel→`end_run`→再 begin 通过 | 依赖 L3 后验证 |
| **AC-8** 重复取消 | 无 active → API `status=idle`「当前没有执行中的任务」；`request_cancel`→`False` | 自动化断言 idle / False | ☐ API 对照可选 |
| **AC-9** 不自动清理远程（A5） | `_finish_cancelled` 仅标 cancelled + 事件；**无** `git reset` / 关 PR / 远程回滚 | 源码扫描：`runtime.py` 取消路径无 reset/关 PR；`verify` 含 AC-9 注释检查 | ☐ 有远程副作用时扫 PR（联调 L11）；源码审查 **通过** |
| **AC-10** 冲突可感知结束 | 409 不建 SSE；前端 `error.status===409` → `status:'idle'`；解析 `detail.message`（`ui/src/api/sse.js`） | 源码契约；**无 UI 自动化** | ☐ **必须**联调 L1（不无限转圈） |
| **AC-11** 连接断开按取消（A6/A8） | SSE `watch_disconnect` + 超时轮询 `is_disconnected` → `request_cancel`；文案统一「已取消」 | 源码契约含 `is_disconnected`；**无断连 E2E 自动测** | ☐ **必须**联调 L9 |

### 1.1 业务规则（BR）抽查

| 规则 | 结果 | 证据 |
|---|---|---|
| BR-T1～T3 会话互斥 / 拒启不写 | **通过（自动+源码）** | Registry + 409 在 `initialize_task_record` 之前 |
| BR-T4 等待确认可开新跑（A7） | **通过（设计+映射）** | `_status_for_frontend`：`awaiting_approval`→`finished`（非 running）；不占 Registry 槽。**联调 L8 未勾** |
| BR-R1～R6 仓互斥 / 主因说明 | **通过（自动+源码）** | `conflict.code` 区分 `thread_busy` / `repo_write_busy` + 中文 `message` |
| BR-C1～C7 取消语义 | **部分通过** | C1–C6 源码+自动；**C7 断连需人工** |
| BR-K1～K3 写判定 / pull=写 / 不改门控 | **通过（源码）** | `is_read_only_task`；`sync` 非只读；升降级 `upgrade_to_write`/`downgrade_write` |

### 1.2 边界表（spec §6）

| 边界 | 结果 | 说明 |
|---|---|---|
| 连点两次发送 | 部分 | 前端挡 + 后端 409；E2E 未勾 |
| 两会话同时写同仓 | 部分 | Registry 自动过；E2E 未勾 |
| 取消瞬间刚好完成 | 设计允许单一终态 | 竞态未做专门压测 |
| 取消时耗时命令 | 协作式停止 | 允许当前步结束；符合 BR-C4 |
| 同仓不同写法 | **通过（自动）** | key 规范化用例 |
| 无法解析仓库 | 既有校验 | 本规格不新定义解析 |
| 等待确认非执行中 | 源码映射通过 | L8 未勾 |
| 删除中会话先取消 | **通过（源码）** | `cancel_and_delete_task`；L10 未勾 |

---

## 2. 模板焦点项映射（本研究规格等价项）

> 说明：通用 Validate 模板中的「多轮研究 / 资料去重 / 证据追溯 / 报告生成」等属于**研究类 Agent**能力；**本功能原始 Spec 为并发与取消**，不包含上述能力。下表给出**等价映射**，避免用无关能力冒充验收。

| 模板焦点 | 本 Spec 等价含义 | 验收结论 |
|---|---|---|
| 计划修改 | HITL「等待确认」后确认/修订新跑（A7 / BR-T4）；**不**改方案门控本身（BR-K3） | 源码：`awaiting_approval` 不占执行槽；E2E L8 未勾 |
| 多轮研究 | **Out of Scope**（非本 Spec） | N/A — 不作为本功能通过条件 |
| 资料去重 | **Out of Scope** | N/A |
| 证据追溯 | 取消可追查：`runs.status=cancelled`、事件 `cancelled`、「已取消」文案（BR-C6） | Store `mark_run_cancelled` 自动过；过程事件有记录 |
| 冲突处理 | 会话忙 / 仓写忙 → 拒绝启动 + 可理解说明（AC-1/4/10，A1/A2） | 自动过；UI E2E 未勾 |
| 证据不足 | **Out of Scope**（研究充分性） | N/A；本报告对「证据不足的 AC」标为人工待办，不硬通过 |
| 中断恢复 | 主动取消 + 断连按取消 + 取消后可再开（AC-6/7/11）；启动调和假 running（`reconcile_stale_runs`） | 自动：cancel/reconcile；断连 E2E 未勾 |
| 过程留痕 | Store run 终态、`record_event`、日志「任务已取消」 | 源码+Store 自动过 |

---

## 3. 人工专项审查（计划要求）

### 3.1 状态转移

| 转移 | 期望 | 审查 |
|---|---|---|
| → running | 仅抢占成功后 `initialize_task_record` | **通过（源码）** |
| running → cancelled | `_finish_cancelled` / `mark_run_cancelled` | **通过（源码+Store 测）** |
| running → completed/failed | 既有路径 + `end_run` | 既有；非本 P0 独测 |
| → awaiting_approval | 不占写执行槽；前端 `finished` | **通过（映射源码）** |
| 冲突 | 不进入 running；前端 idle | **源码通过；UI 未勾** |
| 进程重启残留 running | `reconcile_stale_runs` → failed | **自动通过** |

### 3.2 并发边界

| 项 | 审查 |
|---|---|
| 同 thread 1 active | **自动通过** |
| 同 repo 1 write | **自动通过**（含 key 归一） |
| 只读并行 / 读写组合 | **自动通过** |
| 单进程假设 | 符合 plan；**跨进程不在范围** |
| pull=写（A4） | `sync` ∉ read_only → 占写槽（源码约定） |

### 3.3 循环上限

| 项 | 审查 |
|---|---|
| 取消后不再新模型/工具步 | streaming/runtime 循环检查 `is_cancelled` → 抛出 | **源码通过** |
| 与既有 run limits 关系 | 本 Spec 不改限额；取消应早于耗尽 | 完整 `verify_run_limits` 本机 **SKIP**（缺 langgraph） |

### 3.4 报告生成条件

| 项 | 审查 |
|---|---|
| 本 Spec 无「研究报告生成」AC | **N/A** |
| 取消不写成功记忆 | `_finish_cancelled` 注释与路径明确「不回写成功记忆」 | **源码通过** |

### 3.5 安全控制

| 项 | 审查 |
|---|---|
| 拒启不产生写副作用 | 409 在 Agent 启动前 | **通过** |
| 取消不自动远程回滚 / 不关 PR | 取消路径无相关调用 | **通过（AC-9 源码）** |
| 只读不因并行升级写 | 依赖既有工具权限；本 P0 不放宽写授权 | **符合 BR-K3** |
| 删除会话防孤儿写 | `cancel_and_delete_task` | **源码通过；E2E L10 未勾** |

---

## 4. 全量测试运行记录

### 4.1 P0 专用

```text
$ python3 scripts/verify_run_control.py
verify_run_control: ok
manual: AC-9 code review for remote rollback; AC-11 disconnect/abort e2e
EXIT:0
```

### 4.2 仓库 `scripts/verify_*.py` 汇总（本机）

| 结果 | 数量 | 说明 |
|---|---|---|
| **PASS** | 1 | `verify_run_control.py` |
| **FAIL** | 1 | `verify_skills_sync.py`：运行时缺 `.../skills/repo-bootstrap-analysis/SKILL.md`（**与本 P0 Spec 无关**，属工作区/skills 同步环境问题） |
| **SKIP** | 23 | 典型 `ModuleNotFoundError: langgraph` / `deepagents`；仓库 `.venv` 为 Windows 布局，macOS 无法直接使用 |

**判定**：本机无法将「全量 verify」视为对本功能的否决；P0 契约脚本已绿。合并前在 **Windows 课程环境或重建 mac venv** 上重跑全量更稳妥。

### 4.3 未自动化覆盖（必须人工）

见联调清单 **L1、L3、L5、L9**（及建议 L7/L8/L10）。勾选结果应回填本节或合并记录附件。

---

## 5. 缺陷与回流裁定

| 发现 | 严重度 | 回流阶段 | 说明 |
|---|---|---|---|
| AC-6/10/11 缺 E2E 勾选 | 验收阻塞（宣称全绿时） | **Implement / 联调**（非 Spec 错） | 代码路径已存在；缺运行证据 |
| 本机全量 verify 不可跑 | 环境 | 环境修复；非 Plan 错 | Windows `.venv` + 缺依赖 |
| `verify_skills_sync` FAIL | 低 / 范围外 | 不阻塞本 P0 规格 closure | 非 concurrency/cancel AC |
| Spec/Plan/Tasks 不一致 | — | **无** | 抽查未发现需 Clarify/Plan/Tasks 回退项 |

**本轮不触发** Clarify / Plan / Tasks 回退。

---

## 6. 产物索引

| 产物 | 路径 |
|---|---|
| 本验证报告 | `docs/P0_CONCURRENCY_CANCEL_VALIDATION.md` |
| 合并记录 | `docs/P0_CONCURRENCY_CANCEL_MERGE_RECORD.md` |
| 联调清单 | `docs/P0_CONCURRENCY_CANCEL_LOCAL_CHECKLIST.md` |
| 原始规格 | `spec.md` |
| 验证脚本 | `scripts/verify_run_control.py` |

---

## 7. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v0.1 | 2026-05-13 | 初版 AC 简表 |
| **v1.0** | **2026-12-13** | 正式 Validate：完整验收表、BR/边界、状态/并发/安全审查、全量测试记录、回流裁定 |
