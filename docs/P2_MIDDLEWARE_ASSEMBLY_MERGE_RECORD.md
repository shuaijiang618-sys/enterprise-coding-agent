# P2 Middleware 可配置装配 · 合并记录

> 关联验证报告：`docs/P2_MIDDLEWARE_ASSEMBLY_VALIDATION.md` v1.0  
> 关联规格：`spec.md` v1.0.0-clarified（P2-Middleware-Configurable-Assembly）  
> 日期：2026-12-13  

---

## 1. 合并裁决

| 项 | 内容 |
|---|---|
| **裁决** | **有条件允许合并**（Conditional Merge） |
| **不得对外宣称** | 「已在完整 DeepAgents 环境对全部真实中间件实例做过 E2E 装配联调」 |
| **允许宣称** | 「横切能力经 Registry + 声明表按 task_kind 装配；默认八件套等价原硬编码；契约测试通过」 |
| **阻塞全绿的项** | 完整依赖环境下真实中间件例化冒烟；可选：写入首个生产 task_kind 差异配置（非必须） |
| **SDD 回流** | 无需回 Clarify / Plan / Tasks / Implement |

---

## 2. 变更范围

| 类别 | 路径 |
|---|---|
| 配置 | `agent/core/settings.py`（`MODEL_CALL_RECURSION_LIMIT`） |
| 装配 | `agent/core/middleware/registry_config.py`、`registry.py`、`assembly.py`、`__init__.py` |
| 工厂 | `agent/server.py`（`build_middleware_chain`） |
| 验证 | `scripts/verify_middleware_assembly.py`；`verify_memory_middleware.py`（适配装配入口） |
| SDD/验收 | `spec.md`、`plan.md`、`tasks.md`、本记录与验证报告 |

**无前端改动。**

---

## 3. 验收摘要

| 项 | 状态 |
|---|---|
| AC-1～7、9、10 | ☑ 契约/源码 PASS |
| AC-8 | ☑ 默认安全基线 + permissions 未改；☐ 只读写仓 E2E |
| M1–M8 | ☑ |
| 回归 8 脚本 | ☑ PASS |

---

## 4. 测试门禁（2026-12-13）

| 门禁 | 结果 |
|---|---|
| `verify_middleware_assembly.py` | **PASS** |
| `verify_langfuse_trace.py` | **PASS** |
| `verify_context_budget.py` | **PASS** |
| `verify_memory_middleware.py` | **PASS** |
| `verify_intent_gate.py` | **PASS** |
| `verify_intent_eval.py` | **PASS** |
| `verify_run_control.py` | **PASS** |
| `verify_task_intent.py` | **PASS** |

---

## 5. 已知限制（发布说明）

1. 生产 overrides 为空；差异化靠改 `TASK_KIND_OVERRIDES`。  
2. 未知名整次失败，不静默跳过。  
3. 租户参数预留未落地。  
4. streaming 限额 / Langfuse 不在本装配表。  

---

## 6. 合并检查单

- [ ] 已读验证报告 v1.0  
- [ ] 上述 verify 在目标环境 PASS  
- [ ] 无密钥误提交  
- [ ] PR 注明 Conditional Merge  
- [ ] （推荐）完整依赖下真实中间件例化冒烟后去条件化  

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
| Implement | | | T1–T7 已落地 |
| Validate | Auto / 代理 | 2026-12-13 | 有条件通过 |
| 合并审批 | | | |
