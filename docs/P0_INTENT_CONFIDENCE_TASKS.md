# TASKS：意图 Confidence 门控 + 分类评测集

> 文档类型：SDD · 第 5 步 Tasks  
> 功能代号：P0-Intent-Confidence-Eval  
> 版本：v1.0.0  
> 更新日期：2026-12-13  
> 依据：`plan.md` v1.0.0、`spec.md` v1.0.0-clarified、`constitution.md`  
> 状态：Implement 已完成（见 `docs/P0_INTENT_CONFIDENCE_VALIDATION.md`）  
> 上一功能 Tasks 已归档：`docs/P0_CONCURRENCY_CANCEL_TASKS.md`  

---

## 0. 执行红线

1. 只实现 `plan.md` 已写明的方案；禁止带上下文分类、澄清弹窗、前端展示 confidence、L2–L4 落库等未规划能力。  
2. **单任务修改文件数 ≤ 3**；优先 1–2 个。  
3. 任务依赖必须为**有向无环图（DAG）**。  
4. 每完成一条：可验证 →（用户要求时再）commit；未要求则不擅自 commit。  
5. 有歧义先问，严禁猜测。  
6. 为过旧测试而削弱只读安全修正 → **禁止**。

### 0.1 四项质检自检

| 检查项 | 结论 |
|---|---|
| 每项含计划依据、依赖、文件范围、完成标准、验证命令 | **通过** |
| 单任务文件范围 ≤ 3 | **通过** |
| 依赖为有向无环 | **通过**（见 §3） |
| 技术方案均可在 spec/plan 追溯 | **通过** |

---

## 1. 任务总览

| ID | 标题 | 文件数 | 依赖 | 计划依据 |
|---|---|---|---|---|
| T1 | settings 增加置信度阈值 | 1–2 | — | plan §3.3；spec B2/BR-G5 |
| T2 | 门控核心 + 决策结果/日志 | 1 | T1 | plan §3.1/§4；AC-1～7,10；B1 |
| T3 | mock 门控验证脚本 | 1 | T2 | plan §6；AC-1～7,10 |
| T4 | 评测集 JSON（≥40） | 1 | — | plan §5；BR-E1/E2；B8 |
| T5 | 评测集变更说明 | 1 | T4 | plan §5.1；BR-E6 |
| T6 | 评测与门禁脚本 | 1 | T2,T4 | plan §5.3/§5.4；AC-8,9；B3–B5 |
| T7 | 对齐既有 verify_task_intent | 1 | T2,T3 | plan §6 回归；plan §8 |
| T8 | 环境变量示例（若有） | 1 | T1 | plan §8 |
| T9 | Validate 对照报告 | 1 | T3,T6,T7 | plan §10 步骤6；spec AC-1～10 |

---

## 2. 任务明细

### T1 — settings 增加置信度阈值

- **计划依据**：`plan.md` §3.3；`spec.md` B2、BR-G5。  
- **依赖任务**：无。  
- **文件范围**（≤3）：  
  - `agent/core/settings.py`  
  - 若仓库已有 `.env.example`：可同任务追加一行文档（计入文件数）；**若无则跳过第二文件，改由 T8 处理**  
- **完成标准**：  
  - 提供可读常量，例如 `INTENT_CONFIDENCE_THRESHOLD`，默认 **`0.70`**  
  - 可通过环境变量 `INTENT_CONFIDENCE_THRESHOLD` 覆盖  
  - 非法/空值时回退默认 0.70（或明确抛错二选一，实现时选保守回退并在日志说明）  
- **验证命令**：  
  ```bash
  python3 -c "from agent.core.settings import INTENT_CONFIDENCE_THRESHOLD; assert abs(INTENT_CONFIDENCE_THRESHOLD-0.7)<1e-9; print(INTENT_CONFIDENCE_THRESHOLD)"
  ```  
- **禁止**：在 `task_intent.py` 散落第二套默认阈值逻辑而不读 settings。

---

### T2 — 门控核心 + 决策结果/日志

- **计划依据**：`plan.md` §3.1、§3.4、§4；`spec.md` BR-G1～G6、BR-S*、BR-F*、BR-O1、AC-1～7,10；B1。  
- **依赖任务**：T1。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/task_intent.py`  
- **完成标准**：  
  - `_classify_by_model` 返回完整分类（含 confidence），不再只丢弃 confidence  
  - `confidence < INTENT_CONFIDENCE_THRESHOLD` → **不采信**模型 `task_kind`，改用关键词兜底，再 `_apply_security_guard`  
  - 模型失败 / 非法 confidence → 同低置信路径（`source` 可区分 `low_confidence` / `fallback_error`）  
  - `confidence >= T` → 采信模型候选，再 guard  
  - 快速路径 sync/inspect 保持前置，`source=fast_path`  
  - 对外保持 `classify_task_kind(prompt) -> TaskKind`  
  - 新增可供测试的详细入口（如 `classify_with_decision` / dataclass），字段至少含：`final_kind`、`model_kind`、`confidence`、`threshold`、`gated`、`guard_changed`、`source`  
  - 每次决策打可追查日志（BR-O1）；**不**改前端  
- **验证命令**：  
  ```bash
  python3 -c "from agent.core.task_intent import classify_task_kind, classify_with_decision; print(classify_task_kind('把工作区项目列表列一下'))"
  ```  
  （完整行为由 T3 覆盖；若本机缺模型依赖，至少保证模块可 import 与快速路径不调模型。）  
- **禁止**：注入会话/方案上下文（B7）；删除或绕过 `_apply_security_guard`。

---

### T3 — mock 门控验证脚本

- **计划依据**：`plan.md` §6 AC-1～7,10；§3.2 `verify_intent_gate.py`。  
- **依赖任务**：T2。  
- **文件范围**（1 ≤ 3）：  
  - `scripts/verify_intent_gate.py`（新建）  
- **完成标准**：  
  - **不依赖**真实意图模型 / API key（通过 monkeypatch / 注入假分类结果）  
  - 至少覆盖：  
    - 高置信采信（AC-1）  
    - 低置信不采信模型（AC-2）；低置信误报 coding 不直接可写（AC-3）  
    - 高置信 + 明确只读 → 非 coding（AC-4）  
    - 模型抛错 → 兜底（AC-5）  
    - 「确认实施」→ coding（AC-6）  
    - pull / 工作区列表 → sync/inspect（AC-7）  
    - detailed 结果含 gated/source 等（AC-10）  
  - 失败 exit code ≠ 0；成功打印明确 ok 文案  
- **验证命令**：  
  ```bash
  python3 scripts/verify_intent_gate.py
  ```

---

### T4 — 评测集 JSON（≥40）

- **计划依据**：`plan.md` §5；`spec.md` BR-E1/E2、B8。  
- **依赖任务**：无（可与 T1/T2 并行）。  
- **文件范围**（1 ≤ 3）：  
  - `tests/fixtures/intent_eval_set.json`（新建；若需先建目录则同任务内创建）  
- **完成标准**：  
  - `version` 字段；`cases` **≥ 40**  
  - 每条含：`id`、`prompt`、`gold`（合法 TaskKind）、`tags`、`subset`（`stable` \| `model`）  
  - 覆盖 BR-E1 各类，**每类 ≥ 3**  
  - `stable` 子集足以支撑无模型门禁（快速路径、强只读、确认实施、安全修正等）  
  - 金标不得自相矛盾（同 prompt 不同 gold）  
- **验证命令**：  
  ```bash
  python3 -c "import json; from pathlib import Path; d=json.loads(Path('tests/fixtures/intent_eval_set.json').read_text()); assert len(d['cases'])>=40; print(len(d['cases']), 'cases')"
  ```

---

### T5 — 评测集变更说明

- **计划依据**：`plan.md` §5.1；`spec.md` BR-E6。  
- **依赖任务**：T4。  
- **文件范围**（1 ≤ 3）：  
  - `tests/fixtures/intent_eval_CHANGELOG.md`（新建）  
- **完成标准**：  
  - 记录初始版本 `1.0.0` 与样本规模、覆盖意图  
  - 约定：后续改金标必须追加条目（原因 / 影响指标）  
- **验证命令**：  
  ```bash
  test -f tests/fixtures/intent_eval_CHANGELOG.md && head -n 5 tests/fixtures/intent_eval_CHANGELOG.md
  ```

---

### T6 — 评测与门禁脚本

- **计划依据**：`plan.md` §5.3、§5.4；`spec.md` AC-8/9、BR-E3～E5、B3–B5。  
- **依赖任务**：T2、T4。  
- **文件范围**（1 ≤ 3）：  
  - `scripts/verify_intent_eval.py`（新建）  
- **完成标准**：  
  - 读取 `intent_eval_set.json`，对每条用**最终任务类型**对照 `gold`  
  - 默认只跑 `subset=stable`：计算准确率、误入 coding 率；不达标（准确率 \< 85% 或 误入 coding \> 5%）→ exit ≠ 0  
  - 支持 `--with-model` 跑全量（含 `model` 子集）；输出中记录模型标识（若可得）  
  - 打印汇总：N、accuracy、false_coding_rate、失败 case id 列表（便于修）  
  - 误入 coding 分母为 `gold != coding` 的条数；分母为 0 时按 plan 视为 0 并告警  
- **验证命令**：  
  ```bash
  python3 scripts/verify_intent_eval.py
  # 可选：
  # python3 scripts/verify_intent_eval.py --with-model
  ```

---

### T7 — 对齐既有 `verify_task_intent`

- **计划依据**：`plan.md` §6 回归；§8。  
- **依赖任务**：T2、T3。  
- **文件范围**（1 ≤ 3）：  
  - `scripts/verify_task_intent.py`  
- **完成标准**：  
  - 与门控后行为一致；若旧断言与「只读优先」冲突，**改断言或样本**，不得削弱 guard  
  - 在缺 `langgraph` 等依赖时：允许跳过需全量 import tools 的部分，或改为不拖入重依赖的纯分类断言（若改结构，须仍验证分类相关 AC）  
  - 与 T3 不重复失控；本任务以回归兼容为主  
- **验证命令**：  
  ```bash
  python3 scripts/verify_intent_gate.py
  # 环境允许时：
  # python3 scripts/verify_task_intent.py
  ```

---

### T8 — 环境变量示例（可选）

- **计划依据**：`plan.md` §8。  
- **依赖任务**：T1。  
- **文件范围**（1 ≤ 3）：  
  - `.env.example`（仅当仓库已存在该文件时修改；**若不存在则本任务标为跳过并在完成说明写明**）  
- **完成标准**：  
  - 增加 `INTENT_CONFIDENCE_THRESHOLD=0.70` 及一行中文注释  
- **验证命令**：  
  ```bash
  grep -n INTENT_CONFIDENCE_THRESHOLD .env.example || echo "SKIP: no .env.example"
  ```

---

### T9 — Validate 对照报告

- **计划依据**：`plan.md` §10 步骤 6；SDD Validate；`spec.md` AC-1～10。  
- **依赖任务**：T3、T6、T7。  
- **文件范围**（1 ≤ 3）：  
  - `docs/P0_INTENT_CONFIDENCE_VALIDATION.md`（新建）  
- **完成标准**：  
  - 验收表：验收标准 / 实现证据 / 自动化测试 / 人工审查  
  - 写明 `verify_intent_gate`、`verify_intent_eval`（stable）结果；`--with-model` 若未跑则标待办  
  - 明确是否达到 B3/B4 门禁；未全绿则写回流建议（Clarify/Plan/Tasks/Implement）  
- **验证命令**：  
  ```bash
  test -f docs/P0_INTENT_CONFIDENCE_VALIDATION.md
  python3 scripts/verify_intent_gate.py
  python3 scripts/verify_intent_eval.py
  ```

---

## 3. 依赖关系（DAG）

```text
T1 ──► T2 ──► T3 ──► T7 ──┐
              │            │
              ▼            ▼
T4 ──► T5     └──► T6 ──► T9
T1 ──► T8（可选，可与 T2 并行）
```

- T4 可与 T1/T2 **并行**。  
- T5 仅依赖 T4。  
- T6 依赖 T2+T4（不强制等 T5，但建议 T5 同批完成）。  
- T9 在 T3、T6、T7 之后。  
- **无环。**

---

## 4. 建议实施批次

| 批次 | 任务 | 说明 |
|---|---|---|
| 1 | T1 → T2 | 阈值 + 门控核心 |
| 2 | T3 | mock 证明 AC |
| 3 | T4 → T5 | 评测数据 |
| 4 | T6 | 门禁脚本 |
| 5 | T7、T8 | 回归与文档化配置 |
| 6 | T9 | Validate 报告 |

---

## 5. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 Tasks：T1–T9；对齐 plan §10；四项质检字段齐全 |
