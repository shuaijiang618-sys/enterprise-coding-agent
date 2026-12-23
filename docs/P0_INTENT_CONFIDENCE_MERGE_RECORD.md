# P0 意图 Confidence 门控 + 分类评测集 · 合并记录

> 关联验证报告：`docs/P0_INTENT_CONFIDENCE_VALIDATION.md` v1.0  
> 关联规格：`spec.md` v1.0.0-clarified  
> 日期：2026-12-13  

---

## 1. 合并裁决

| 项 | 内容 |
|---|---|
| **裁决** | **有条件允许合并**（Conditional Merge） |
| **不得对外宣称** | 「`--with-model` 全量评测已在真实意图模型上通过」 |
| **允许宣称** | 「confidence 门控与 stable 评测门禁已实现并通过自动化；误入 coding 在 stable 集上为 0」 |
| **阻塞全绿的项** | 配置齐备环境下的真实模型全量评测未跑 |
| **SDD 回流** | 无需回 Clarify / Plan / Tasks；Validate 中已修 `--with-model` 假绿 |

---

## 2. 变更范围

| 类别 | 路径 |
|---|---|
| 配置 | `agent/core/settings.py`（`INTENT_CONFIDENCE_THRESHOLD`） |
| 核心 | `agent/core/task_intent.py`（门控、`IntentDecision`、`classify_with_decision`） |
| 评测数据 | `tests/fixtures/intent_eval_set.json`、`intent_eval_CHANGELOG.md` |
| 验证脚本 | `scripts/verify_intent_gate.py`、`verify_intent_eval.py`、`verify_task_intent.py` |
| SDD / 验收 | `spec.md`、`plan.md`、`tasks.md`、本合并记录与验证报告 |

**无前端改动**（B6）。

---

## 3. 验收摘要（合并前）

| Spec / 门禁 | 状态 |
|---|---|
| AC-1～7、10（mock 门控） | ☑ PASS |
| AC-8/9 stable 门禁 | ☑ accuracy=100%，false_coding=0% |
| B1–B8 决策落地 | ☑（B5 全量模型待环境） |
| `--with-model` 真实全量 | ☐ 待补跑 |
| 上一 P0 `verify_run_control` 无回归 | ☑ PASS |

---

## 4. 测试门禁执行情况

| 门禁 | 结果（2026-12-13） |
|---|---|
| `verify_intent_gate.py` | **PASS** |
| `verify_intent_eval.py` | **PASS** |
| `verify_task_intent.py` | **PASS** |
| `verify_intent_eval.py --with-model`（无 key） | **FAIL exit 2**（预期：拒绝假全量） |
| `verify_run_control.py` | **PASS** |

---

## 5. 已知限制（写入发布说明）

1. 阈值默认 **0.70**，可用 `INTENT_CONFIDENCE_THRESHOLD` 覆盖。  
2. 低置信 / 模型失败 → **规则兜底**，不弹澄清（B1）。  
3. confidence **不对用户展示**（B6）。  
4. 不做带会话上下文分类（B7）。  
5. stable 门禁证明的是「快速路径 + 兜底 + 安全修正」契约；**不能替代**真实模型全量。  
6. 仓库无 `.env.example`（T8 跳过）；部署文档需自行声明阈值变量。

---

## 6. 合并检查单（执行人填写）

- [ ] 已阅读验证报告 v1.0  
- [ ] stable 两脚本在目标环境 PASS  
- [ ] 无误提交密钥  
- [ ] PR 说明引用本记录与「有条件」裁决  
- [ ] （推荐）配置 `DEEPSEEK_*` 后跑通 `--with-model`，再去掉条件  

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
| Implement | | | T1–T9 + with-model 诚实性修复 |
| Validate | Auto / 代理 | 2026-12-13 | 有条件通过，见报告 |
| 合并审批 | | | |
