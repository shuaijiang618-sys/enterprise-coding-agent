# P2 Middleware 可配置装配 · 验证报告（Validate）

> **对照原始规格**：`spec.md` v1.0.0-clarified（P2-Middleware-Configurable-Assembly）  
> **方案 / 任务**：`plan.md` v1.1.0 · `tasks.md` v1.0.1 · `constitution.md` §3.6  
> **验证日期**：2026-12-13  
> **环境**：macOS · 系统 `python3` · 契约以 resolve/装配桩为主（真实中间件例化受 langgraph 缺失限制）  

---

## 0. Validate 结论（先看）

| 维度 | 结论 |
|---|---|
| 是否仅「能启动」 | **否**：按 Spec AC-1～10 / M1–M8 验收 |
| Spec AC（契约证据） | **通过** |
| 真实 DeepAgents 中间件全量例化 E2E | **未跑**（环境缺 langgraph sqlite）→ 合并条件项 |
| 回流 Clarify / Plan / Tasks / Implement | **否** |
| **合并建议** | **有条件合并**（Conditional） |

---

## 1. 验收表（Spec AC × 证据）

| 验收标准 | 实现证据 | 自动化测试 | 人工审查结果 |
|---|---|---|---|
| **AC-1** 默认装配等价基线 | `DEFAULT_ENTRIES` 八项全开，顺序 = 原硬编码；coding/planning 同默认 | `verify_middleware_assembly` 默认序列；人工 `resolve_entries` | ☑ |
| **AC-2** 按任务类型可差异化 | `TASK_KIND_OVERRIDES` 合并；生产为空，机制经 monkeypatch | qa 关 `context_budget` PASS | ☑ |
| **AC-3** 显式关闭可审计 | disabled 不入 chain；`middleware_disabled` 日志 | override disable PASS | ☑ |
| **AC-4** 未知名失败 | `MiddlewareAssemblyError` | unknown name PASS | ☑ |
| **AC-5** 未声明任务类型回退 | 未知 kind → 空覆盖 = 默认 | `totally_new_kind` 断言 PASS | ☑ |
| **AC-6** 清单可追查 | `middleware_assembly task_kind=… chain=…` info | 源码 + build 路径 | ☑ |
| **AC-7** 顺序稳定 | order + name 字典序 | 两次 planning 相等 PASS | ☑ |
| **AC-8** 只读安全语义 | 未改 permissions；默认含清洗/限额/错误恢复 | 默认四件套 enabled 断言；permissions 源码未动 | ☑ 设计；☐ 只读写仓 E2E |
| **AC-9** 契约可测 | `scripts/verify_middleware_assembly.py` | ALL PASS（6 项） | ☑ |
| **AC-10** 无双轨硬编码 | `server.get_agent` 仅 `build_middleware_chain` | server wired PASS | ☑ |

### 1.1 Clarify M1–M8

| 条目 | 结果 | 证据 |
|---|---|---|
| M1 全局+task_kind；租户预留 | **通过** | overrides 空；`tenant_id` debug 忽略 |
| M2 类型覆盖 > 默认 | **通过** | `resolve_entries` 合并 |
| M3 未知名失败 | **通过** | AC-4 |
| M4 同 order 字典序 | **通过** | sort key `(order, name)` |
| M5 默认可显式关、默认真开 | **通过** | D2/D8 |
| M6 streaming 不纳入 | **通过** | REGISTRY 无 streaming |
| M7 清单日志 | **通过** | D9 |
| M8 Langfuse 不进表 | **通过** | REGISTRY 无 langfuse |

---

## 2. 模板焦点项映射

> 通用模板「计划修改 / 多轮研究…」属研究 Agent；本 Spec 为**横切装配**。

| 模板焦点 | 本 Spec 等价 | 结论 |
|---|---|---|
| 计划修改 | 不改变 HITL；仅改横切如何选入 | **N/A（不破坏）** |
| 多轮研究 | Out of Scope | **N/A** |
| 资料去重 | 覆盖列表同名后者胜；默认表禁重名 | **通过** |
| 证据追溯 | 装配清单日志；稳定能力名 | **通过** |
| 冲突处理 | 未知名失败；同 order 字典序；覆盖后者胜 | **通过** |
| 证据不足 | 未知 task_kind 回退默认，不空链 | **通过** |
| 中断恢复 | 本功能不改取消/checkpoint；装配失败不跑无防护链 | **通过（边界）** |
| 过程留痕 | `middleware_assembly` / `middleware_disabled` 日志 | **通过** |

---

## 3. 人工专项审查

### 3.1 状态转移（装配）

| 转移 | 审查 |
|---|---|
| 默认表 → resolve → enabled 工厂 → chain | ☑ |
| disabled → 日志 + 跳过实例化 | ☑ |
| 未知名 → 抛错，不生成空防护链 | ☑ |

### 3.2 并发边界

| 项 | 审查 |
|---|---|
| RunRegistry | **未改**；`verify_run_control` PASS |
| 装配配置 | 模块级 dict；本 P2 无运行时热更新要求 |

### 3.3 循环上限

| 项 | 审查 |
|---|---|
| `MODEL_CALL_RECURSION_LIMIT` | 迁入 settings，默认仍 5000；经 `model_call_limit` 工厂注入 |
| AgentRunLimitTracker | **未迁入**装配（M6） |

### 3.4 报告生成条件

本功能不生成业务报告；本文件为 SDD Validate 产物。

### 3.5 安全控制

| 项 | 审查 |
|---|---|
| 默认安全四件套全开 | ☑ |
| 显式关闭可审计 | ☑ |
| 未知名禁止静默削弱基线 | ☑ |
| 只读写权限仍由 permissions 层 | ☑（未改） |

---

## 4. 全量回归（2026-12-13）

| 脚本 | 结果 |
|---|---|
| `verify_middleware_assembly.py` | **PASS** |
| `verify_langfuse_trace.py` | **PASS** |
| `verify_context_budget.py` | **PASS** |
| `verify_memory_middleware.py` | **PASS**（已适配 P2 装配入口；不再断言 server 字面量类名） |
| `verify_intent_gate.py` | **PASS** |
| `verify_intent_eval.py` | **PASS** |
| `verify_run_control.py` | **PASS** |
| `verify_task_intent.py` | **PASS**（工具列表子项因缺 langgraph 跳过） |

---

## 5. 回流判定

| 阶段 | 是否回流 | 说明 |
|---|---|---|
| Clarify | **否** | M1–M8 仍成立 |
| Plan | **否** | D1–D17 无需改 |
| Tasks | **否** | T1–T7 已覆盖 |
| Implement | **已就地修复** | `verify_memory_middleware` 过时断言导致假失败 → 改为检查装配表挂载（非 Spec/Plan 问题） |

---

## 6. 已知限制

1. 契约中 `build` 长度测试对工厂打桩，避免本机缺 langgraph 时真实例化失败；完整环境应可去掉桩做实装冒烟。  
2. 生产 `TASK_KIND_OVERRIDES={}`；按类型差异靠配置机制 + 契约证明，非预置业务差异。  
3. 租户档仅签名预留，未落地。

---

## 7. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-13 | 正式 Validate：全量回归 + AC 表 + 模板映射；修复 memory verify 假回归；有条件合并 |
