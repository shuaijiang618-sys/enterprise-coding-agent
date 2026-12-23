# P1 Langfuse 最小 trace · 合并记录

> 关联验证报告：`docs/P1_LANGFUSE_TRACE_VALIDATION.md` v1.1  
> 关联规格：`spec.md` v1.0.0-clarified（P1-Observability-Minimal-Trace）  
> 日期：2026-12-13  

---

## 1. 合并裁决

| 项 | 内容 |
|---|---|
| **裁决** | **有条件允许合并**（Conditional Merge） |
| **不得对外宣称** | 「已在真实 Langfuse 上验证模型/工具全量 span」 |
| **允许宣称** | 「默认关闭的最小观测：run_id 意图 span + stream CallbackHandler 装配；契约测试通过」 |
| **阻塞全绿的项** | 安装 langfuse 后的 UI 联调（AC-2 模型/工具、AC-6 Callback 抽检、AC-7 互跳演示） |
| **SDD 回流** | 无需回 Clarify / Plan / Tasks / Implement |

---

## 2. 变更范围

| 类别 | 路径 |
|---|---|
| 依赖 | `pyproject.toml`（`langfuse>=3.0,<5.0`） |
| 配置 | `agent/core/settings.py` |
| 观测包 | `agent/core/observability/__init__.py`、`redact.py`、`langfuse_facade.py` |
| 装配 | `agent/core/streaming_runtime.py`、`agent/core/runtime.py` |
| 验证 | `scripts/verify_langfuse_trace.py` |
| SDD/验收 | `spec.md`、`plan.md`、`tasks.md`、本记录与验证报告 |

**无前端改动**（L6 / AC-9）。

---

## 3. 验收摘要

| 项 | 状态 |
|---|---|
| AC-1、3、5、8、9、10 | ☑ 自动/源码 PASS |
| AC-2、4、6、7 | ☑ 契约/约定；☐ 真平台增强 |
| L1–L8 | ☑ |
| 回归 7 脚本 | ☑ PASS |

---

## 4. 测试门禁（2026-12-13）

| 门禁 | 结果 |
|---|---|
| `verify_langfuse_trace.py` | **PASS** |
| `verify_context_budget.py` | **PASS** |
| `verify_memory_middleware.py` | **PASS** |
| `verify_intent_gate.py` | **PASS** |
| `verify_intent_eval.py` | **PASS** |
| `verify_run_control.py` | **PASS** |
| `verify_task_intent.py` | **PASS** |

---

## 5. 已知限制（发布说明）

1. 默认关闭；需 `LANGFUSE_ENABLED=true` + 公私钥。  
2. 未安装 `langfuse` 时不得开启期望导出。  
3. 意图同 run 只记一次；取消 `end_run_trace(cancelled)`。  
4. 脱敏依赖 `summarize_for_trace` + client mask。  

---

## 6. 合并检查单

- [ ] 已读验证报告 v1.1  
- [ ] 上述 verify 在目标环境 PASS  
- [ ] 无密钥误提交  
- [ ] PR 注明 Conditional Merge  
- [ ] （推荐）装 langfuse 并 UI 联调后去条件化  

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
| Implement | | | T1–T8 已落地 |
| Validate | Auto / 代理 | 2026-12-13 | 有条件通过 |
| 合并审批 | | | |
