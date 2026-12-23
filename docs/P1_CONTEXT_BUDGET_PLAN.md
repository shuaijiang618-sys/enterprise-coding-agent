# PLAN：Context Budget / 压缩策略 + MemoryUpdateMiddleware

> 文档类型：SDD · 第 4 步 Plan  
> 功能代号：P1-Context-Budget-Memory  
> 版本：v1.1.0  
> 更新日期：2026-12-13  
> 依据：`spec.md`（v1.0.0-clarified）、`constitution.md`、`AGENTS_副本2.md`  
> 状态：**设计已拍板** · 待 Tasks / Implement  
> 上一功能 Plan：`docs/P0_INTENT_CONFIDENCE_PLAN.md`  

### Plan 通过标准自检

| 标准 | 结论 |
|---|---|
| Spec 每条 AC 有对应设计 | **通过**（§5 逐条） |
| 无待定 / 无双轨可选方案 | **通过**（§3 全部拍板） |
| 设计决策无矛盾 | **通过**（§3.0 一致性表） |
| 可在 30 分钟内审完 | **通过**（本文正文可控篇幅） |

---

## 0. 约束

1. 不改 `spec.md` 范围、AC、C1–C8。  
2. 服从 `constitution.md`：Checkpoint / Store / Repo Memory 分家；中间件横切。  
3. 本 Plan **唯一**实现路径；Implement 不得另选未记载方案。  
4. 不纳入：tiktoken、强制 auto-compact、压缩 UI 提示、记忆提炼大改、多分支记忆键、中间件 registry。

---

## 1. 一句话方案

每次模型调用前，用 **字符数** 度量并对 messages **副本**做「工具硬截断 → 超预算分层裁剪」；Agent 装配挂上已有 `MemoryUpdateMiddleware`；与 runtime 主路径写记忆用 **run_id 上下文标记** 互斥；取消/失败不写记忆。

---

## 2. 已拍板决策一览

| ID | 决策 |
|---|---|
| D1 | 体量单位 = **字符**；`CONTEXT_BUDGET_CHARS=32000` |
| D2 | `CONTEXT_KEEP_TURNS=6` |
| D3 | `TOOL_OUTPUT_MAX_CHARS=8000`；截断后缀固定为 `\n…[truncated]` |
| D4 | 错误/堆栈类消息上限 `ERROR_STACK_MAX_CHARS=2000` |
| D5 | `REPO_MEMORY_INJECT_CHARS=6000`（注入记忆硬上限，读 settings） |
| D6 | 钩子 = `wrap_model_call` + `awrap_model_call`（与 `MessageSanitizeMiddleware` 同模式） |
| D7 | 只改送入模型的 messages **副本**；**不删** Checkpoint 历史（AC-1 回放） |
| D8 | middleware **固定顺序**见 §3.1（禁止调整相对位置） |
| D9 | 写记忆协调 = 模块级 `contextvars`：`memory_written_run_ids` / `memory_skip_run_ids`；**不用**改 RunnableConfig |
| D10 | 主路径成功写记忆后：`mark_memory_written(run_id)`；取消/失败：`mark_memory_skip(run_id)`；`end_run`/finally **清理**该 run_id |
| D11 | 兜底跳过：skip 集合含 run_id **或** written 集合含 run_id **或** 既有敏感/空文本规则 |
| D12 | 「最近结论」去重 = 规范化后（小写 + 空白折叠）与 **最近一条** fact **完全相等**则不追加 |
| D13 | 预算仍超且只剩 system + 最新 human：对 human **截断到剩余预算**，**永不丢弃**最新 human 整条消息对象 |
| D14 | 不对用户展示压缩提示；仅 `logger.info`（C8） |
| D15 | 验证脚本名：`scripts/verify_context_budget.py`、`scripts/verify_memory_middleware.py` |

---

## 3. 设计

### 3.0 一致性（防矛盾）

| 主题 | 唯一约定 |
|---|---|
| 预算数字 | 仅 `CONTEXT_BUDGET_CHARS`；注入记忆另计但仍计入同一次 `sum(len)` |
| 工具上限 | 工具类 8000；错误堆栈类 2000；二者互斥分类，先判错误类 |
| 写记忆 | 成功可写；取消/失败 skip；兜底服从同一标记 |
| 去重 | 先 run_id 标记（不调用 update）；内容相等再防漏网 |
| 历史 | Checkpoint 完整；Budget 只动 model request |

### 3.1 Middleware 顺序（锁定）

```text
1. ContextInjectionMiddleware
2. MessageSanitizeMiddleware
3. SanitizeToolInputsMiddleware
4. ContextBudgetMiddleware          # 新增
5. create_summarization_tool_middleware   # 保留；不自动触发（C5）
6. ModelCallLimitMiddleware
7. ToolErrorMiddleware
8. MemoryUpdateMiddleware           # 挂入（现有文件）
```

### 3.2 配置（`agent/core/settings.py`）

| 常量 | 默认 | 非法输入 |
|---|---|---|
| `CONTEXT_BUDGET_CHARS` | 32000 | 回退 32000 |
| `CONTEXT_KEEP_TURNS` | 6 | 回退 6 |
| `TOOL_OUTPUT_MAX_CHARS` | 8000 | 回退 8000 |
| `ERROR_STACK_MAX_CHARS` | 2000 | 回退 2000 |
| `REPO_MEMORY_INJECT_CHARS` | 6000 | 回退 6000 |

环境变量名与常量名相同。

### 3.3 `ContextBudgetMiddleware`（新文件 `agent/core/middleware/context_budget.py`）

**入口**：`wrap_model_call` / `awrap_model_call`：对 `request.messages` 深拷贝或等价不可变替换后交给 handler。

**步骤（固定顺序）**：

1. **分类**每条消息：  
   - 错误类：`tool`/`ToolMessage` 且 content 含 `Traceback` 或连续多行 `File "`；  
   - 工具类：其余 `tool`/`ToolMessage`；  
   - 用户：`human`/`user`；  
   - 助手：`ai`/`assistant`；  
   - 系统：`system`。  

2. **硬截断**：错误类 → `ERROR_STACK_MAX_CHARS`；工具类 → `TOOL_OUTPUT_MAX_CHARS`；追加 `\n…[truncated]`。  

3. **估算**：`total = sum(len(_text(m)) for m in messages)`。  

4. **若 total ≤ CONTEXT_BUDGET_CHARS**：结束；打日志 `triggered=false`。  

5. **若超预算**，按序执行直到 `total ≤ budget` 或无法再削：  
   - (a) 将「非最近 K 轮内」的工具/错误消息 content 替换为 `[tool output omitted]`；  
   - (b) 丢弃「非最近 K 轮」的旧 human/ai 消息对（从最旧开始）；K=`CONTEXT_KEEP_TURNS`；  
   - (c) 将较早 assistant 消息截断至 2000 字符；  
   - (d) 将 system（含记忆注入）截断至 `REPO_MEMORY_INJECT_CHARS`（若仍超）；  
   - (e) 若仍超：截断**最新** human 文本到剩余预算（D13）。  

6. **日志**：`before_chars, after_chars, truncated_tools, dropped_messages, triggered`。

**「一轮」定义**：一条 human 与其后连续 assistant（及夹在其间的 tool）计为至多一轮；从列表尾部向前数满 K 轮为保护区。

### 3.4 记忆写回协调

**新小模块**（可放在 `memory_update.py` 顶部或 `repo_memory_write_guard.py`，Tasks 选定一处、≤1 新文件）：

```text
mark_memory_written(run_id)
mark_memory_skip(run_id)
should_skip_memory_write(run_id) -> bool
clear_memory_write_flags(run_id)
```

**runtime.py**：

- 成功且调用 `update_repo_memory_from_text` 之后 → `mark_memory_written(run_id)`（无论返回 True/False，只要已尝试主路径成功分支且无异常，均标记 written，避免兜底再用同一 final_text 追加）。  
  - 拍板细化：仅当 `update_repo_memory_from_text` **返回 True** 或 **返回 False 但原因是无新增** 时都标记 written；仅当主路径**未调用** update（无 final_answer）时不标记，允许兜底。  
- `_finish_cancelled` 与 failed 路径入口 → `mark_memory_skip(run_id)`，且不调用 update。  
- `finally`/`end_run` → `clear_memory_write_flags(run_id)`。

**MemoryUpdateMiddleware.after_agent**：

1. 解析 `run_id`：从 `get_config().configurable["run_id"]` 读取（runtime 装配 Agent 时**必须**写入 configurable.run_id；若缺失则跳过兜底并打 warning）。  
2. `should_skip_memory_write(run_id)` → return。  
3. 既有敏感/空文本检查。  
4. `update_repo_memory_from_text(...)`；成功后 `mark_memory_written(run_id)`。

**server.py**：middleware 列表按 §3.1 加入 `ContextBudgetMiddleware()` 与 `MemoryUpdateMiddleware()`；`configurable` 已有字段外确保传入 `run_id`。

**repo_memory_update._append_recent**：追加前若规范化新 fact == 规范化最近一条，则不追加（D12）。

**context_injection.py**：`MAX_REPO_MEMORY_CHARS` 改为读取 `REPO_MEMORY_INJECT_CHARS`；文档改为「主路径 runtime + 兜底 MemoryUpdateMiddleware」。

---

## 4. 文件清单（封闭）

| 文件 | 动作 |
|---|---|
| `agent/core/settings.py` | 五项配置 |
| `agent/core/middleware/context_budget.py` | **新建** Budget 中间件 |
| `agent/core/middleware/memory_update.py` | skip/written 判断；导出自卫 API 可同文件 |
| `agent/core/middleware/__init__.py` | 导出 ContextBudget、MemoryUpdate |
| `agent/core/middleware/context_injection.py` | 读 settings 上限；改注释 |
| `agent/core/repo_memory_update.py` | recent 精确去重 |
| `agent/core/runtime.py` | mark written/skip；configurable.run_id；finally clear |
| `agent/server.py` | 挂载顺序 §3.1 |
| `scripts/verify_context_budget.py` | **新建** |
| `scripts/verify_memory_middleware.py` | **新建** |

禁止本功能改 UI。

---

## 5. Spec AC → 设计落点（逐条）

| AC | 设计落点 | 验证 |
|---|---|---|
| **AC-1** 超预算不灌满；历史可回放 | §3.3 裁剪；D7 不改 Checkpoint | `verify_context_budget`：after≤32000；最新 human 在 |
| **AC-2** 工具硬上限 | §3.3 步骤2；D3 | 单条 tool >8k → ≤8k+后缀 |
| **AC-3** 堆栈截断 | §3.3 错误类；D4 | traceback → ≤2000+后缀 |
| **AC-4** 分层保护近轮/记忆优先于旧工具 | §3.3 步骤5 a→b；保护区含近 K 轮与 system | 夹具：旧长 tool + 近 6 轮 → 近轮在、旧 tool 被 omitted |
| **AC-5** 兜底生效 | §3.1 挂载；主路径未调 update 时不 mark written → after_agent 写 | `verify_memory_middleware` mock |
| **AC-6** 不重复 | D10/D11 run_id；D12 内容相等 | written 后兜底不调用；或相等不追加 |
| **AC-7** 敏感跳过 | 既有 `SENSITIVE_MARKERS` + mask | 含 `api_key`/`私钥` 不写 |
| **AC-8** 取消/失败不写 | D10 skip；middleware 服从 | skip 后 after_agent 不写 |
| **AC-9** 体量可对照 | 日志 before/after；verify 打印 | after<before 且 after≤budget |
| **AC-10** 兜底已挂入 | `server.py` 列表含 `MemoryUpdateMiddleware` | 源码断言 |

### BR 覆盖

| BR | 落点 |
|---|---|
| BR-B1～B5 | D1/D2/D7、§3.2–3.3 |
| BR-C1～C6 | §3.3；C5→保留 summarization 工具不强制 |
| BR-M1～M7 | §3.1/3.4；C7→skip |
| BR-O1～O3 | D14 日志；敏感跳过；不改只读模型 |

---

## 6. 验证命令

```bash
python3 scripts/verify_context_budget.py
python3 scripts/verify_memory_middleware.py
python3 scripts/verify_intent_gate.py
python3 scripts/verify_intent_eval.py
python3 scripts/verify_run_control.py
```

任一门禁失败不得宣称本 Plan 已实现完成。

---

## 7. 风险（已闭合，无开放选项）

| 风险 | 闭合方式 |
|---|---|
| 字符≠token | 接受；Spec 允许 Plan 定义度量；默认 32k 字符 |
| 裁剪过猛 | D13 + 近 6 轮 + 保留 system |
| 双写 | run_id 标记优先于内容去重 |
| run_id 缺失 | 兜底跳过并 warning（不写脏记忆） |

---

## 8. 实施顺序（供 Tasks，无分叉）

1. settings 五项配置  
2. context_budget 中间件 + `verify_context_budget`  
3. memory 标记 API + middleware/runtime 接线 + server 挂载两中间件  
4. repo_memory recent 去重 + context_injection 读 settings  
5. `verify_memory_middleware`  
6. Validate 报告  

---

## 9. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 初版（含若干「或/可选」未拍板表述） |
| **v1.1.0** | **2026-12-13** | 按 Plan 通过标准修订：消除待定、锁定 D1–D15、AC 逐条设计落点、顺序/标记/去重无矛盾 |
