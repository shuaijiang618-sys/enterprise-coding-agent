# P1 Context Budget / 记忆写回兜底 · 合并记录

> 关联验证报告：`docs/P1_CONTEXT_BUDGET_VALIDATION.md` v1.0  
> 关联规格：`spec.md` v1.0.0-clarified  
> 日期：2026-12-13  

---

## 1. 合并裁决

| 项 | 内容 |
|---|---|
| **裁决** | **有条件允许合并**（Conditional Merge） |
| **不得对外宣称** | 「已在真实长会话 DeepAgents E2E 上验证记忆双写与预算」 |
| **允许宣称** | 「上下文字符预算裁剪、工具/堆栈硬上限、MemoryUpdateMiddleware 已挂入，并通过自动化契约/夹具验证」 |
| **阻塞全绿的项** | 完整 Agent 环境长会话联调（AC-5 E2E、取消后 after_agent 时序） |
| **SDD 回流** | 无需回 Clarify / Plan / Tasks / Implement |

---

## 2. 变更范围

| 类别 | 路径 |
|---|---|
| 配置 | `agent/core/settings.py` |
| Budget | `agent/core/middleware/context_budget.py` |
| 记忆兜底 | `agent/core/middleware/memory_update.py` |
| 注入 | `agent/core/middleware/context_injection.py` |
| 导出 | `agent/core/middleware/__init__.py` |
| 记忆去重 | `agent/core/repo_memory_update.py` |
| Runtime | `agent/core/runtime.py`（run_id / mark skip·written / clear） |
| 装配 | `agent/server.py`（§3.1 顺序挂载） |
| 验证 | `scripts/verify_context_budget.py`、`verify_memory_middleware.py` |
| SDD/验收 | `spec.md`、`plan.md`、`tasks.md`、本记录与验证报告 |

**无前端改动**（C8）。

---

## 3. 验收摘要

| 项 | 状态 |
|---|---|
| AC-1～4、9（预算裁剪） | ☑ 自动 PASS |
| AC-7、8、10（敏感/跳过/挂载） | ☑ 自动/源码 PASS |
| AC-5、6（兜底真写 + 双写） | ☑ 契约；☐ Store E2E |
| C1–C8 | ☑ |
| 回归 intent / run_control / task_intent | ☑ PASS |

---

## 4. 测试门禁（2026-12-13）

| 门禁 | 结果 |
|---|---|
| `verify_context_budget.py` | **PASS** |
| `verify_memory_middleware.py` | **PASS** |
| `verify_intent_gate.py` | **PASS** |
| `verify_intent_eval.py` | **PASS** |
| `verify_run_control.py` | **PASS** |
| `verify_task_intent.py` | **PASS** |

---

## 5. 已知限制（发布说明）

1. 预算单位为 **字符**（默认 32000），非精确 tokenizer token。  
2. 不强制 auto-compact；summarization 仍为按需工具。  
3. 不对用户弹「已压缩」提示。  
4. 取消/失败不写仓库记忆。  
5. `after_agent` 可能早于 runtime 主路径写记忆；靠 **内容精确去重** + written 标记共同防重复。  
6. 本机无完整 DeepAgents 时，以契约脚本为准。

---

## 6. 合并检查单

- [ ] 已读验证报告 v1.0  
- [ ] 上述 6 个 verify 在目标环境 PASS  
- [ ] 无密钥误提交  
- [ ] PR 注明 Conditional Merge  
- [ ] （推荐）完整环境长会话联调后去条件化  

| 字段 | 填写 |
|---|---|
| 目标分支 | |
| 合并人 | |
| 合并时间 | |
| Commit / PR | |
| 是否已去条件化 | ☐ 是 / ☑ 否（当前） |

---

## 7. 签字

| 角色 | 姓名 | 日期 | 意见 |
|---|---|---|---|
| Implement | | | T1–T10 已落地 |
| Validate | Auto / 代理 | 2026-12-13 | 有条件通过 |
| 合并审批 | | | |
