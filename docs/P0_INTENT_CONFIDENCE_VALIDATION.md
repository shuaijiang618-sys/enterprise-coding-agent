# P0 意图 Confidence 门控 + 分类评测集 · 验证报告（Validate）

> **对照原始规格**：`spec.md` v1.0.0-clarified（P0-Intent-Confidence-Eval）  
> **方案 / 任务**：`plan.md` v1.0.0 · `tasks.md` v1.0.0 · `constitution.md`  
> **验证日期**：2026-12-13  
> **环境**：macOS · 系统 `python3` 3.12 · 无可用 `DEEPSEEK_BASE_URL`（本机无法做真实模型全量）  

---

## 0. Validate 结论（先看）

| 维度 | 结论 |
|---|---|
| 是否仅「能启动」 | **否**：按 Spec AC/BR/B1–B8 行为验收 |
| Spec AC-1～10（可自动部分） | **通过** |
| stable 评测门禁（B3/B4） | **通过**：n=40，准确率 **100%**，误入 coding **0%** |
| `--with-model` 真实全量 | **未完成**（缺模型环境）；脚本已改为 **拒绝**「无模型却宣称全量通过」 |
| 回流 Clarify / Plan / Tasks | **否** |
| 回流 Implement | **已做小修**：`verify_intent_eval --with-model` 在模型不可用时 exit 2 |
| **合并建议** | **有条件合并**（Conditional）：stable 门禁与门控契约已证；真实模型全量待补跑 |

---

## 1. 验收表（Spec AC × 证据）

| 验收标准 | 实现证据 | 自动化测试 | 人工审查结果 |
|---|---|---|---|
| **AC-1** 高置信采信模型类型 | `confidence ≥ T` → `source=model`，再经 `_apply_security_guard` | `verify_intent_gate.test_ac1` **PASS** | ☑ 源码+脚本；☐ 生产日志抽查（可选） |
| **AC-2** 低置信不得直接采信 | `confidence < T` → keyword 兜底，`gated=True`，`source=low_confidence` | `test_ac2` **PASS** | ☑ |
| **AC-3** 低置信误报 coding | 无实施词时 final ≠ coding | `test_ac3` **PASS** | ☑ |
| **AC-4** 高置信+明确只读 | 采信后 guard 改写；final=review ≠ coding | `test_ac4` **PASS** | ☑ |
| **AC-5** 模型失败同低置信 | `source=fallback_error` + 兜底 + guard | `test_ac5` **PASS** | ☑ |
| **AC-6** 确认实施不被误伤 | 「确认实施」→ coding | `test_ac6` **PASS** | ☑ |
| **AC-7** 快速路径 | sync/inspect，`source=fast_path`，不经模型门控 | `test_ac7` **PASS** | ☑ |
| **AC-8** 评测两指标可重复 | `verify_intent_eval.py` 输出 accuracy / false_coding_rate | stable **PASS**（可重复） | ☑ |
| **AC-9** 门禁不达标不得宣称完成 | 超标 exit≠0；无模型的 `--with-model` 亦拒绝假通过 | 门禁常量 0.85/0.05；本轮 stable 达标 | ☑ 脚本行为；☐ 负向改阈值抽测（可选） |
| **AC-10** 决策可追查 | `IntentDecision` 字段 + 日志；**不对用户展示**（B6） | `test_ac10` **PASS**；UI 无 confidence | ☑ |

### 1.1 业务规则 / Clarify 决策

| 条目 | 结果 | 证据 |
|---|---|---|
| BR-G1～G6 / B1/B2 | **通过** | 门控 + `INTENT_CONFIDENCE_THRESHOLD=0.70` |
| BR-S1～S3 安全修正优先 | **通过** | guard 在 candidate 之后；AC-4 |
| BR-F1/F2 快速路径 | **通过** | AC-7 |
| BR-W1～W3 写风险 | **通过（契约）** | 最终 kind 仍驱动 runtime；本规格不改 HITL |
| BR-O1/O2 / B6 | **通过** | 决策日志；无前端展示 |
| BR-E1～E6 / B3–B5/B8 | **部分通过** | 45 条集 + CHANGELOG；stable 门禁绿；**真实模型全量未跑** |
| B7 不带上下文 | **通过** | 分类 API 无 thread/plan 注入 |

---

## 2. 模板焦点项映射（研究类模板 → 本 Spec）

> 通用 Validate 模板中的「多轮研究 / 资料去重 / 报告生成」等**不属于本功能 Spec**。下表为等价映射，避免无关能力冒充验收。

| 模板焦点 | 本 Spec 等价含义 | 验收结论 |
|---|---|---|
| 计划修改 | HITL「确认实施 / 方案类」不被门控误伤（AC-6）；不改门控含义（BR-W3） | **通过（自动）** |
| 多轮研究 | Out of Scope | **N/A** |
| 资料去重 | Out of Scope | **N/A** |
| 证据追溯 | IntentDecision / 日志：final、confidence、gated、source、guard_changed（AC-10） | **通过** |
| 冲突处理 | 低置信与模型/规则冲突时以门控+兜底+guard 决策（AC-2/3/4） | **通过** |
| 证据不足 | 低置信 / 模型失败 = 不可采信模型（AC-2/5）；评测「证据不足」不得假绿 | **通过**；`--with-model` 无模型时 **FAIL** |
| 中断恢复 | 本 Spec 不定义会话取消（属上一 P0）；分类失败可恢复为兜底路径 | **N/A（取消）** / **通过（失败兜底）** |
| 过程留痕 | 每次分类可追查；评测 CHANGELOG（BR-E6） | **通过** |

---

## 3. 人工专项审查

### 3.1 状态转移（意图决策）

| 转移 | 期望 | 审查 |
|---|---|---|
| 空输入 → qa | fast_path | **通过（源码）** |
| → sync/inspect | 快速路径 | **通过（AC-7）** |
| 模型高置信 → candidate → guard → final | AC-1/4 | **通过** |
| 低置信/失败 → keyword → guard → final | AC-2/5 | **通过** |
| 明确只读 → 非 coding | AC-4 | **通过** |
| 确认实施 → coding | AC-6 | **通过** |

### 3.2 并发边界

| 项 | 审查 |
|---|---|
| 本 Spec 无会话/仓锁要求 | **N/A**（上一 P0 已单独验收；`verify_run_control` 本轮仍 **PASS**，无回归） |

### 3.3 循环上限

| 项 | 审查 |
|---|---|
| 分类本身单次决策，无 Agent 循环 | **N/A** |
| 低置信不反复调模型抬置信 | **通过（源码：一次模型，不重试刷分）** |

### 3.4 报告生成条件

| 项 | 审查 |
|---|---|
| 研究报告生成 | **N/A（非本 Spec）** |
| 评测「报告」= 两指标输出 | **通过**（`verify_intent_eval`） |
| 门禁不达标不得宣称完成 | **通过**（AC-9） |

### 3.5 安全控制

| 项 | 审查 |
|---|---|
| 明确只读不得最终 coding | **通过（AC-4）** |
| 低置信不得盲信 coding | **通过（AC-2/3）** |
| 不向用户展示 confidence 以免干扰 | **通过（B6，无 UI 改动）** |
| 误入 coding 优先于单纯准确率 | **通过（门禁双指标 + 冲突优先级约定）** |
| 评测金标可追溯 | **通过（CHANGELOG）** |

---

## 4. 全量测试运行记录（本轮）

| 脚本 | 结果 |
|---|---|
| `python3 scripts/verify_intent_gate.py` | **PASS** |
| `python3 scripts/verify_intent_eval.py`（stable） | **PASS** accuracy=1.0 false_coding=0.0 n=40 |
| `python3 scripts/verify_task_intent.py` | **PASS**（工具列表缺 langgraph 时 skip） |
| `python3 scripts/verify_run_control.py` | **PASS**（无回归） |
| `python3 scripts/verify_intent_eval.py --with-model` | **FAIL exit 2**：`DEEPSEEK_BASE_URL` 缺失；**正确拒绝假全量** |

Validate 中发现并修复：原先无模型时 `--with-model` 仍可能靠兜底刷过门禁 → 已改为模型不可用即失败（Implement 小修，非 Spec/Plan 错）。

---

## 5. 缺陷与回流裁定

| 发现 | 严重度 | 回流 | 处理 |
|---|---|---|---|
| 无 key 时 `--with-model` 曾可假绿 | 中（验收诚实性） | **Implement** | 已修：不可用则 exit 2 |
| 真实模型全量未跑 | 验收条件项 | 环境 / 联调 | 合并记录标条件；有 key 后补跑 |
| Spec/Plan/Tasks 不一致 | — | **无** | — |

**本轮不触发** Clarify / Plan / Tasks 回退。

---

## 6. 产物索引

| 产物 | 路径 |
|---|---|
| 本验证报告 | `docs/P0_INTENT_CONFIDENCE_VALIDATION.md` |
| 合并记录 | `docs/P0_INTENT_CONFIDENCE_MERGE_RECORD.md` |
| 原始规格 | `spec.md` |
| 评测集 | `tests/fixtures/intent_eval_set.json` |

---

## 7. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v0.9 | 2026-12-13 | Implement T9 初稿 |
| **v1.0** | **2026-12-13** | 正式 Validate：完整验收表、模板映射、专项审查、全量测试、`--with-model` 诚实性修复 |
