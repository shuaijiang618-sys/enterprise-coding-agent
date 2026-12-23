# TASKS：Context Budget / 压缩策略 + MemoryUpdateMiddleware

> 文档类型：SDD · 第 5 步 Tasks  
> 功能代号：P1-Context-Budget-Memory  
> 版本：v1.0.1  
> 更新日期：2026-12-13  
> 依据：`plan.md` v1.1.0、`spec.md` v1.0.0-clarified、`constitution.md`  
> 状态：Implement 已完成（见 `docs/P1_CONTEXT_BUDGET_VALIDATION.md`）  
> 上一功能 Tasks：`docs/P0_INTENT_CONFIDENCE_TASKS.md`  

---

## 0. 执行红线

1. 只实现 `plan.md` v1.1.0 已拍板方案（D1–D15）；禁止另开预算算法或改 middleware 顺序。  
2. **单任务修改文件数 ≤ 3**。  
3. 依赖为 **DAG**，无环。  
4. 未要求则不擅自 commit。  
5. 有歧义先问，严禁猜测。  
6. 禁止改 UI；禁止强制 auto-compact；取消/失败不得写仓库记忆。

### 0.1 四项质检结论（v1.0.1）

| 检查项 | 结论 | 说明 |
|---|---|---|
| 每项含计划依据、依赖、文件范围、完成标准、验证命令 | **通过** | T1–T10 五项字段齐全 |
| 单任务文件范围 ≤ 3 | **通过** | 最大为 T8=2 |
| 依赖有向无环 | **通过** | 见 §3；无环 |
| 技术方案可追溯 plan/spec | **通过（本版已修）** | 原 T2/T4/T9 含「或/推荐」双轨，已改为与 plan D9/D15/§3.3 单一拍板一致 |

---

## 1. 任务总览

| ID | 标题 | 文件数 | 依赖 | 计划依据 |
|---|---|---|---|---|
| T1 | settings 五项上下文/记忆配置 | 1 | — | plan §3.2；D1–D5 |
| T2 | 新增 ContextBudgetMiddleware | 1 | T1 | plan §3.3；AC-1～4,9 |
| T3 | verify_context_budget | 1 | T2 | plan §5/§6；AC-1～4,9 |
| T4 | 记忆写标记 API + middleware 跳过逻辑 | 1 | — | plan §3.4；D9–D11；AC-5～8 |
| T5 | runtime 标记 written/skip + run_id | 1 | T4 | plan §3.4；D10；AC-5,6,8 |
| T6 | repo_memory 最近结论精确去重 | 1 | — | plan D12；AC-6 |
| T7 | context_injection 读 settings | 1 | T1 | plan §3.4 末；D5 |
| T8 | server 挂载 Budget + MemoryUpdate | 2 | T2,T4 | plan §3.1；AC-10 |
| T9 | verify_memory_middleware | 1 | T4,T5,T8 | plan §5/§6；AC-5～8,10 |
| T10 | Validate 对照报告 | 1 | T3,T6,T7,T9 | plan §8 步骤6；spec AC-1～10 |

---

## 2. 任务明细

### T1 — settings 五项配置

- **计划依据**：`plan.md` §3.2；D1–D5。  
- **依赖任务**：无。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/settings.py`  
- **完成标准**：  
  - 提供并导出：`CONTEXT_BUDGET_CHARS`（默认 32000）、`CONTEXT_KEEP_TURNS`（6）、`TOOL_OUTPUT_MAX_CHARS`（8000）、`ERROR_STACK_MAX_CHARS`（2000）、`REPO_MEMORY_INJECT_CHARS`（6000）  
  - 均可通过同名环境变量覆盖；非法/空值回退默认  
- **验证命令**：  
  ```bash
  python3 -c "from agent.core.settings import CONTEXT_BUDGET_CHARS, CONTEXT_KEEP_TURNS, TOOL_OUTPUT_MAX_CHARS, ERROR_STACK_MAX_CHARS, REPO_MEMORY_INJECT_CHARS; assert CONTEXT_BUDGET_CHARS==32000; assert CONTEXT_KEEP_TURNS==6; assert TOOL_OUTPUT_MAX_CHARS==8000; assert ERROR_STACK_MAX_CHARS==2000; assert REPO_MEMORY_INJECT_CHARS==6000; print('ok')"
  ```

---

### T2 — 新增 ContextBudgetMiddleware

- **计划依据**：`plan.md` §3.3；D3/D4/D6/D7/D13/D14；AC-1～4,9。  
- **依赖任务**：T1。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/middleware/context_budget.py`（新建）  
- **完成标准**：  
  - 实现 `ContextBudgetMiddleware`，提供 `wrap_model_call` 与 `awrap_model_call`（plan D6）  
  - 按 plan §3.3 固定步骤：分类 → 工具/错误硬截断 → 超预算分层裁剪  
  - 只处理 messages 副本；日志含 `before_chars/after_chars/triggered/...`（D14）  
  - **必须**导出纯函数 `apply_context_budget(messages) -> list`，供 T3 无模型断言（实现与 middleware 共用同一逻辑）  
- **验证命令**：  
  ```bash
  python3 -c "from agent.core.middleware.context_budget import ContextBudgetMiddleware, apply_context_budget; print('ok', ContextBudgetMiddleware, apply_context_budget)"
  ```  
  （完整行为由 T3 覆盖。）  
- **禁止**：改 Checkpoint；对用户弹提示。

---

### T3 — verify_context_budget

- **计划依据**：`plan.md` §5/§6；AC-1～4,9。  
- **依赖任务**：T2。  
- **文件范围**（1 ≤ 3）：  
  - `scripts/verify_context_budget.py`（新建）  
- **完成标准**：  
  - 无真实模型：构造超预算 messages，断言 after ≤ `CONTEXT_BUDGET_CHARS`，最新 human 仍在  
  - 工具消息 >8k → 截断后长度符合 D3  
  - 含 Traceback 的错误类 → ≤ `ERROR_STACK_MAX_CHARS` + 后缀量级  
  - 旧长 tool + 近 6 轮 → 近轮保留、旧 tool 被省略/截断  
  - 打印 before/after，断言 after < before（超预算夹具）  
  - 失败 exit ≠ 0  
- **验证命令**：  
  ```bash
  python3 scripts/verify_context_budget.py
  ```

---

### T4 — 记忆写标记 API + middleware 跳过逻辑

- **计划依据**：`plan.md` §3.4；D9–D11；AC-5～8。  
- **依赖任务**：无（可与 T1/T2 并行）。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/middleware/memory_update.py`  
- **完成标准**：  
  - 实现 `mark_memory_written` / `mark_memory_skip` / `should_skip_memory_write` / `clear_memory_write_flags`（同文件；**仅** plan D9：`contextvars` 持有 written/skip 集合，**不用** RunnableConfig 存标记）  
  - `after_agent`：读 `configurable.run_id`；缺失则 warning 并跳过；`should_skip_memory_write` 则跳过；否则走既有写回；写回尝试后 `mark_memory_written(run_id)`  
  - 保留既有敏感跳过（AC-7）  
- **验证命令**：  
  ```bash
  python3 -c "from agent.core.middleware.memory_update import mark_memory_written, mark_memory_skip, should_skip_memory_write, clear_memory_write_flags; mark_memory_skip('r1'); assert should_skip_memory_write('r1'); clear_memory_write_flags('r1'); print('ok')"
  ```

---

### T5 — runtime 标记 written/skip + run_id

- **计划依据**：`plan.md` §3.4；D10；AC-5,6,8。  
- **依赖任务**：T4。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/runtime.py`  
- **完成标准**：  
  - Agent `configurable` **必须**包含 `run_id`（供 middleware `get_config` 读取）  
  - 成功路径调用 `update_repo_memory_from_text` 后（无论返回 True/False）→ `mark_memory_written(run_id)`；无 `final_answer` 未调用 update → **不** mark written  
  - `_finish_cancelled` 与 failed 路径 → `mark_memory_skip(run_id)`，不写记忆  
  - 对应 finally/`end_run` 路径 → `clear_memory_write_flags(run_id)`  
- **验证命令**：  
  ```bash
  python3 -c "import inspect, agent.core.runtime as r; src=inspect.getsource(r); assert 'mark_memory_written' in src and 'mark_memory_skip' in src and 'clear_memory_write_flags' in src; print('ok')"
  ```

---

### T6 — repo_memory 最近结论精确去重

- **计划依据**：`plan.md` D12；AC-6。  
- **依赖任务**：无。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/repo_memory_update.py`  
- **完成标准**：  
  - `_append_recent`：新 fact 经小写+空白折叠后与最近一条全等 → 不追加  
- **验证命令**：  
  ```bash
  python3 -c "
  from agent.core.repo_memory_update import build_updated_repo_memory, RepoMemoryUpdate
  base='## 最近结论\\n- [coding] hello world\\n'
  u=RepoMemoryUpdate(task_kind='coding', final_text='hello world')
  once=build_updated_repo_memory(base, u)
  twice=build_updated_repo_memory(once, u)
  assert once==twice, (once, twice)
  print('ok')
  "
  ```

---

### T7 — context_injection 读 settings

- **计划依据**：`plan.md` §3.4 末；D5。  
- **依赖任务**：T1。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/middleware/context_injection.py`  
- **完成标准**：  
  - 注入记忆长度使用 `REPO_MEMORY_INJECT_CHARS`，不再写死仅模块常量 6000（可保留常量别名指向 settings）  
  - 文档注释改为：记忆写回 = runtime 主路径 + MemoryUpdateMiddleware 兜底  
- **验证命令**：  
  ```bash
  python3 -c "import agent.core.middleware.context_injection as c; assert 'REPO_MEMORY_INJECT_CHARS' in open(c.__file__,encoding='utf-8').read(); print('ok')"
  ```

---

### T8 — server 挂载 Budget + MemoryUpdate

- **计划依据**：`plan.md` §3.1；D8；AC-10。  
- **依赖任务**：T2、T4。  
- **文件范围**（2 ≤ 3）：  
  - `agent/core/middleware/__init__.py`  
  - `agent/server.py`  
- **完成标准**：  
  - `__init__.py` 导出 `ContextBudgetMiddleware`、`MemoryUpdateMiddleware`  
  - `create_deep_agent` 的 middleware 列表**严格**为 plan §3.1 顺序（Budget 在 summarization 前；MemoryUpdate 在 ToolError 后）  
- **验证命令**：  
  ```bash
  python3 -c "
  from pathlib import Path
  src=Path('agent/server.py').read_text(encoding='utf-8')
  assert 'ContextBudgetMiddleware' in src and 'MemoryUpdateMiddleware' in src
  i1,i2=src.index('ContextBudgetMiddleware'), src.index('MemoryUpdateMiddleware')
  assert i1 < i2
  print('ok')
  "
  ```

---

### T9 — verify_memory_middleware

- **计划依据**：`plan.md` §5/§6；AC-5～8,10。  
- **依赖任务**：T4、T5、T8。  
- **文件范围**（1 ≤ 3）：  
  - `scripts/verify_memory_middleware.py`（新建）  
- **完成标准**：  
  - 断言 `server.py` 已挂入 `MemoryUpdateMiddleware`（AC-10）  
  - `mark_memory_skip` 后 `should_skip_memory_write` 为 True（AC-8）  
  - `mark_memory_written` 后 `should_skip_memory_write` 为 True（AC-6 标记层）  
  - 断言 `memory_update.py` 源码仍含敏感标记跳过逻辑（`SENSITIVE_MARKERS` / 跳过分支）（AC-7）  
  - 失败 exit ≠ 0  
- **验证命令**：  
  ```bash
  python3 scripts/verify_memory_middleware.py
  ```

---

### T10 — Validate 对照报告

- **计划依据**：`plan.md` §8 步骤 6；SDD Validate；`spec.md` AC-1～10。  
- **依赖任务**：T3、T6、T7、T9。  
- **文件范围**（1 ≤ 3）：  
  - `docs/P1_CONTEXT_BUDGET_VALIDATION.md`（新建）  
- **完成标准**：  
  - 验收表：标准 / 实现证据 / 自动化 / 人工审查  
  - 记录 `verify_context_budget`、`verify_memory_middleware` 及回归脚本结果  
  - 明确通过/有条件通过与回流裁定  
- **验证命令**：  
  ```bash
  test -f docs/P1_CONTEXT_BUDGET_VALIDATION.md
  python3 scripts/verify_context_budget.py
  python3 scripts/verify_memory_middleware.py
  python3 scripts/verify_intent_gate.py
  python3 scripts/verify_run_control.py
  ```

---

## 3. 依赖关系（DAG）

```text
T1 ──► T2 ──► T3 ──┐
 │         │        │
 │         ▼        │
 │        T8 ◄── T4 ──► T5 ──► T9 ──► T10
 │         ▲                │
 │         └────────────────┘
 T1 ──► T7 ─────────────────────────► T10
 T6 ─────────────────────────────────► T10
```

- T4、T6 可与 T1/T2 **并行**。  
- T8 依赖 T2+T4（两个中间件都已存在再挂载）。  
- **无环。**

---

## 4. 建议实施批次

| 批次 | 任务 |
|---|---|
| 1 | T1 → T2 → T3 |
| 2 | T4 → T5（可与批次1并行启动 T4） |
| 3 | T6、T7 |
| 4 | T8 → T9 |
| 5 | T10 Validate |

---

## 5. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 Tasks：T1–T10；对齐 plan v1.1.0 D1–D15 |
| v1.0.1 | 2026-12-13 | 四项质检：消除 T2/T4/T9 双轨表述；`apply_context_budget` 必选；D9 仅 contextvars |
