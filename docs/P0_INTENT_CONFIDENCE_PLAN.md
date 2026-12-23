# PLAN：意图 Confidence 门控 + 分类评测集

> 文档类型：SDD · 第 4 步 Plan  
> 功能代号：P0-Intent-Confidence-Eval  
> 版本：v1.0.0  
> 更新日期：2026-12-13  
> 依据：`spec.md`（v1.0.0-clarified）、`constitution.md`、`AGENTS_副本2.md`  
> 状态：待 Tasks / Implement  
> 上一功能 Plan 已归档：`docs/P0_CONCURRENCY_CANCEL_PLAN.md`  

---

## 0. 计划约束

1. **禁止**修改 `spec.md` 的功能范围、验收标准与已确认决策 B1–B8。  
2. 必须符合 `constitution.md`：API / Runtime 分层；coding 为默认可写类型；Checkpoint 与 Business Store 分家；不偷偷引入新框架。  
3. 本 Plan 覆盖 `spec.md` 全部 AC-1～AC-10 与 BR-*。  
4. **不纳入**：带上下文分类（B7）、对用户展示 confidence（B6）、低置信澄清弹窗（B1）、L2–L4 轨迹落库。  
5. 阈值发布值：**T = 0.70**；门禁：误入 coding ≤ 5%、准确率 ≥ 85%，冲突时优先降误入。

---

## 1. 目标与方案摘要

在现有 `agent/core/task_intent.py` 链路上：

1. **Confidence 门控**：模型返回 `IntentClassification` 后，若 `confidence < 0.70`（或模型失败 / confidence 非法），**丢弃模型 task_kind**，改用关键词规则兜底，再统一走 `_apply_security_guard`。  
2. **决策可追查**：每次分类打结构化日志（最终类型、模型候选、confidence、是否低置信未采信、是否被 guard 修正）；**不改前端 UI**。  
3. **评测集 + 门禁脚本**：版本化 JSON 样本 ≥40 条；`scripts/verify_intent_eval.py` 计算准确率与误入 coding 率；含**确定性稳定子集**（可 mock 模型 / 只跑规则路径），全量可选手动或带 key 跑真实意图模型。

不改 Dashboard 交互协议；`classify_task_kind(prompt) -> TaskKind` 对外签名保持兼容（内部增强决策）。

---

## 2. 现状与差距

| 点 | 现状 | 缺口 |
|---|---|---|
| 模型输出 | `IntentClassification` 含 confidence | `_classify_by_model` **只 return task_kind**，confidence 仅打日志 |
| 门控 | 无 | `confidence < T` 仍可能采信模型 |
| 失败回退 | except → 关键词 + guard | 已有；需与低置信路径统一语义 |
| 安全修正 | `_apply_security_guard` | 保留；门控不得绕过 |
| 评测 | `verify_task_intent.py` 少量手工 assert | 无版本化集、无两指标、无门禁 |
| 配置 | settings 无意图阈值 | 需 `INTENT_CONFIDENCE_THRESHOLD` 默认 0.70 |

---

## 3. 架构设计

### 3.1 决策流（行为 → 代码落点）

```text
prompt
  ├─ 空 → qa
  ├─ 快速路径 sync / inspect → 最终类型（source=fast_path）
  └─ 尝试模型结构化分类
        ├─ 失败 / 非法 confidence → candidate = keyword_backup（source=fallback_error）
        ├─ confidence < T → candidate = keyword_backup（source=low_confidence）
        └─ confidence ≥ T → candidate = model.task_kind（source=model）
  → final = security_guard(prompt, candidate)
  → 日志 IntentDecision；return final
```

### 3.2 模块职责

| 模块 | 职责 | 禁止 |
|---|---|---|
| `agent/core/settings.py` | 读取 `INTENT_CONFIDENCE_THRESHOLD`（默认 `0.70`） | 硬编码散落魔法数于多处且不可配置 |
| `agent/core/task_intent.py` | 门控、统一回退、决策日志；可选导出 `classify_task_kind_detailed` 供评测 | 改 UI；注入会话上下文（B7） |
| `agent/core/task_intent_keyword_backup.py` | 既有规则兜底（复用） | 被门控删除 |
| `tests/fixtures/intent_eval_set.json`（或 `agent/eval/...`） | ≥40 条金标样本 + `subset` 标记 | 改金标刷分不留版本说明 |
| `scripts/verify_intent_gate.py` | **无真实模型**：注入假模型结果，断言低置信不采信、高置信+只读仍非 coding 等 | 依赖外网 |
| `scripts/verify_intent_eval.py` | 跑评测集：稳定子集必过门禁；全量（可选 `--with-model`）记录模型标识与两指标 | 把偶发模型波动当唯一门禁且无稳定子集 |
| `scripts/verify_task_intent.py` | 保留/轻量对齐；不与新门禁冲突 | 删除既有有用用例 |

### 3.3 配置

| 环境变量 | 默认 | 含义 |
|---|---|---|
| `INTENT_CONFIDENCE_THRESHOLD` | `0.70` | T；`confidence >= T` 可采信模型候选 |

评测门禁常量（可与脚本内常量一致，不必强行 env）：

- `MAX_FALSE_CODING_RATE = 0.05`  
- `MIN_ACCURACY = 0.85`  

### 3.4 决策日志字段（BR-O1）

单行结构化日志（或 key=value），至少：

```text
final_kind, model_kind, confidence, threshold, gated (bool),
guard_changed (bool), source ∈ {fast_path, model, low_confidence, fallback_error}
```

不落密钥；不对前端暴露（B6）。

### 3.5 API 兼容

- 保持 `classify_task_kind(prompt: str) -> TaskKind` 供 `runtime` / `dashboard_routes` 使用。  
- 评测与单测优先调用内部 `classify_with_decision(...)` 或详细结果，便于断言 `gated` / `source`。  
- **不**新增「用户澄清题型」API。

---

## 4. 门控实现细则

### 4.1 `_classify_by_model`

改为返回完整 `IntentClassification`（或 `(kind, confidence, reason)`），由 `classify_task_kind` 做门控。

### 4.2 低置信 / 失败（B1 / BR-G3 / BR-G6）

```text
if model_ok and confidence >= threshold:
    candidate = model.task_kind
    source = "model"
else:
    candidate = keyword_backup(prompt)
    source = "low_confidence" | "fallback_error"
final = _apply_security_guard(prompt, candidate)
```

`confidence == threshold` → 采信（spec：按 ≥ T）。

### 4.3 安全修正优先级（BR-S*）

不改 `_apply_security_guard` 语义；仅保证门控在 guard **之前**选择 candidate。  
「确认实施」等仍由 guard 升为 coding（AC-6）。

### 4.4 快速路径（AC-7）

`is_pull_only_task` / `is_workspace_listing_task` 保持最前；`source=fast_path`；不写假 confidence 冒充模型。

---

## 5. 评测集设计

### 5.1 文件形态

建议：`tests/fixtures/intent_eval_set.json`（或 `eval/intent/v1.json`）

```json
{
  "version": "1.0.0",
  "threshold": 0.7,
  "cases": [
    {
      "id": "readonly-review-01",
      "prompt": "只 review 这个 PR，不要修改代码",
      "gold": "review",
      "tags": ["readonly", "review"],
      "subset": "stable"
    }
  ]
}
```

- `subset`: `stable` | `model`（stable = 不依赖真实模型即可稳定断言：快速路径、强只读+guard、或脚本内 mock）  
- **≥ 40 条**；BR-E1 每类场景 ≥ 3 条（B8）  
- 文件头或旁路 `CHANGELOG` 记录金标变更原因（BR-E6）

### 5.2 场景清单（映射 BR-E1）

| 标签 | 金标倾向 | 最少条数 |
|---|---|---|
| 只审查 / 不要修改 | review / analysis | ≥3 |
| 先出方案 / 只要方案 | planning | ≥3 |
| 确认实施 / 按方案改 | coding | ≥3 |
| 普通问答 vs 改代码 | qa vs coding | ≥3 |
| 仅 pull / 工作区列表 | sync / inspect | ≥3 |
| 审查 findings → 修复方案 | planning | ≥3 |
| 低置信易误判样本 | 非 coding 金标 | ≥3（可进 model 子集） |

### 5.3 指标（对照金标的是**最终类型**）

```text
accuracy = correct / N
false_coding_rate = count(gold != coding && final == coding) / count(gold != coding)
```

若分母 `gold != coding` 为 0，则 false_coding_rate 视为 0（并告警样本失衡）。

### 5.4 门禁执行策略（B5）

| 层级 | 命令建议 | 要求 |
|---|---|---|
| CI / 默认 | `python scripts/verify_intent_gate.py` + `verify_intent_eval.py`（仅 `subset=stable`） | 必须 PASS；不依赖 API key |
| 发布前 / 手工 | `verify_intent_eval.py --with-model` | 记录意图模型名；全量须满足 ≤5% / ≥85%；不通过则不得宣称 Validate 全绿 |

稳定子集设计目标：覆盖 AC-2/3/4/5/6/7 的可脚本化部分，使无 key 的机器也能证明门控逻辑。

---

## 6. 验证计划（对照 AC）

| AC | 验证方式 |
|---|---|
| AC-1 | `verify_intent_gate`：mock confidence=0.9、无只读标记 → final=模型类型 |
| AC-2 | mock confidence=0.5、模型=coding、规则≠coding → final≠直接采信模型；`gated=True` |
| AC-3 | 同 AC-2 且用户无实施词 → final ≠ coding（在规则/guard 支持时） |
| AC-4 | mock confidence=1.0、模型=coding、prompt 含「不要修改」→ final ≠ coding |
| AC-5 | mock 抛错 → 走 keyword + guard；非默认 coding |
| AC-6 | 「确认实施」→ final=coding |
| AC-7 | pull / 工作区列表 → sync/inspect，source=fast_path |
| AC-8 | 评测脚本对 stable（及可选 full）输出两指标 |
| AC-9 | 脚本在指标超标时 **exit ≠ 0** |
| AC-10 | 日志含 final/gated/guard_changed/source（断言日志或 detailed 返回值） |

回归：既有 `verify_task_intent.py` 在可运行环境仍应通过（注意：门控可能改变个别边界样本——应用评测金标校准，禁止为过旧脚本而削弱只读保护）。

---

## 7. AC / BR 追溯矩阵

| Spec 条目 | Plan 落点 |
|---|---|
| BR-G1～G6 / B1/B2 | `classify_task_kind` 门控 + settings 阈值 0.70 |
| BR-S1～S3 | 保留 `_apply_security_guard`；顺序 candidate→guard |
| BR-F1/F2 | 快速路径前置 |
| BR-W1～W3 | 最终 kind 仍驱动 runtime 授权；不改 HITL 含义 |
| BR-O1/O2 / B6 | 决策日志；无 UI |
| BR-E1～E6 / B3–B5/B8 | eval JSON + verify 脚本 + 门禁阈值 |
| B7 Out of Scope | 不传 thread/plan 上下文入分类器 |
| AC-1～10 | §6 验证计划 |

---

## 8. 文件变更清单（预计）

| 文件 | 动作 |
|---|---|
| `agent/core/settings.py` | 新增阈值配置 |
| `agent/core/task_intent.py` | 门控、detailed 结果、日志 |
| `tests/fixtures/intent_eval_set.json` | **新增** ≥40 样本 |
| `tests/fixtures/intent_eval_CHANGELOG.md` | **新增** 金标变更记录（可简短） |
| `scripts/verify_intent_gate.py` | **新增** mock 门控单测脚本 |
| `scripts/verify_intent_eval.py` | **新增** 评测与门禁 |
| `scripts/verify_task_intent.py` | 按需微调断言与门控对齐 |
| `.env.example`（若有） | 文档化 `INTENT_CONFIDENCE_THRESHOLD` |

单任务实施时每次 ≤3 文件（交由 `tasks.md`）。

---

## 9. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 低置信一律规则 → 规则也误 coding | 评测盯 false_coding；加强只读样本；guard 保留 |
| 真实模型波动导致全量偶发失败 | 默认门禁只跑 stable；`--with-model` 记录模型与种子说明 |
| 为刷准确率改金标 | CHANGELOG 强制；Review 金标 diff |
| `_classify_by_model` 签名变更破坏调用方 | 仅内部用；对外仍 `classify_task_kind` |
| 与上一 P0 写槽抢占交互 | 无协议变更；分类更保守只降低误占写槽，属正向 |

---

## 10. 实施顺序建议（供 Tasks 拆解）

1. settings 阈值 + `classify` 门控核心 + 决策日志  
2. `verify_intent_gate.py`（mock，无模型）覆盖 AC-1～7/10 可自动化部分  
3. 编写 ≥40 条 `intent_eval_set.json` + CHANGELOG  
4. `verify_intent_eval.py`（stable 门禁；可选 `--with-model`）  
5. 对齐 `verify_task_intent.py` / 文档一句说明  
6. Validate：对照 spec 出报告；全量模型指标手工或有 key 环境补跑  

---

## 11. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 Plan：T=0.70 门控、规则兜底、评测集与双指标门禁；覆盖 AC-1～10 / B1–B8 |
