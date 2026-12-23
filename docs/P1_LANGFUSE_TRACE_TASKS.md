# TASKS：Langfuse 最小 trace（run_id 贯通 intent / model / tool）

> 文档类型：SDD · 第 5 步 Tasks  
> 功能代号：P1-Observability-Minimal-Trace  
> 版本：v1.0.1  
> 更新日期：2026-12-13  
> 依据：`plan.md` v1.1.0、`spec.md` v1.0.0-clarified、`constitution.md`  
> 状态：Implement 已完成（见 `docs/P1_LANGFUSE_TRACE_VALIDATION.md`）  
> 上一功能 Tasks：`docs/P1_CONTEXT_BUDGET_TASKS.md`

---

## 0. 执行红线

1. 只实现 `plan.md` v1.1.0（D1–D19）；禁止另挂 ObservabilityMiddleware；禁止改 SSE / 前端。  
2. **单任务修改文件数 ≤ 3**。  
3. 依赖为 **DAG**，无环。  
4. 未要求则不擅自 commit。  
5. 有歧义先问，严禁猜测。  
6. 观测失败不得改变任务业务失败原因；`dashboard_routes` 不写意图 span（D7）。

### 0.1 三项质检结论（v1.0.1）

| 检查项 | 结论 | 说明 |
|---|---|---|
| 每项含计划依据、依赖、文件范围、完成标准、验证命令 | **通过** | T1–T8 齐全；「文件范围」字段名与「允许修改的文件」对齐（见各 Task） |
| 依赖有向无环 | **通过** | 见 §0.2；v1.0.0 总览误画 T2→T3、且 T2 孤立，已改为 T4 依赖 T2 |
| 技术方案可追溯 spec/plan | **通过** | 见 §2；T8 报告路径为 SDD Validate 过程产物（plan §5 AC 映射），已在 T8 计划依据写明 |

### 0.2 任务总览（DAG）

```text
T1 settings ──────────► T3 redact ──┐
                                     ├──► T4 facade ──┬──► T5 streaming ──┐
T2 pyproject ────────────────────────┘                ├──► T6 runtime ────┼──► T8 Validate
                                                     └──► T7 verify ──────┘
                                                          (T7 另依赖 T3)
```

| ID | 任务名称 | 文件数 | 依赖 |
|---|---|---|---|
| T1 | settings 增加 Langfuse 配置 | 1 | — |
| T2 | pyproject 增加 langfuse 依赖 | 1 | — |
| T3 | 实现 summarize_for_trace 脱敏摘要 | 1 | T1 |
| T4 | 实现 langfuse_facade + 包导出 | 2 | T1, T2, T3 |
| T5 | streaming 注入 callbacks 与 run_id | 1 | T4 |
| T6 | runtime 贯通 begin / intent / end | 1 | T4 |
| T7 | verify_langfuse_trace 契约脚本 | 1 | T3, T4 |
| T8 | Validate 对照 Spec 报告骨架 | 1 | T5, T6, T7 |

---

## 1. 任务明细

### T1

**任务名称：** settings 增加 Langfuse 配置  

**计划依据：** `plan.md` §3.2；D2、D3、D9  

**依赖任务：** 无  

**文件范围：**  
- `agent/core/settings.py`  

**实施内容：**  
1. 增加 `_parse_bool(raw, *, default=False)`：真值集合 `{1,true,yes,on}`（大小写不敏感）；其余含空 → default。  
2. 导出：`LANGFUSE_ENABLED`（默认 False）、`LANGFUSE_PUBLIC_KEY`（`""`）、`LANGFUSE_SECRET_KEY`（`""`）、`LANGFUSE_HOST`（`""`）、`LANGFUSE_SUMMARY_MAX_CHARS`（500，复用 `_parse_positive_int`）。  
3. 导出 `observability_ready() -> bool`：`LANGFUSE_ENABLED and bool(PUBLIC.strip()) and bool(SECRET.strip())`。  

**完成标准：**  
- 未设环境变量时：`LANGFUSE_ENABLED is False`、`observability_ready() is False`、`LANGFUSE_SUMMARY_MAX_CHARS == 500`。  
- `LANGFUSE_SUMMARY_MAX_CHARS=abc` 时回退 500。  

**验证命令：**  
```bash
python3 -c "from agent.core.settings import LANGFUSE_ENABLED, LANGFUSE_SUMMARY_MAX_CHARS, observability_ready; assert LANGFUSE_ENABLED is False; assert observability_ready() is False; assert LANGFUSE_SUMMARY_MAX_CHARS==500; print('T1 ok')"
```

**禁止扩展范围：** 不改意图阈值、上下文预算常量；不在本任务引入 langfuse import。  

---

### T2

**任务名称：** pyproject 增加 langfuse 依赖  

**计划依据：** `plan.md` D1；§4 文件清单  

**依赖任务：** 无（可与 T1 并行）  

**文件范围：**  
- `pyproject.toml`  

**实施内容：**  
1. 在 `[project].dependencies` 增加 `"langfuse>=3.0,<5.0"`。  

**完成标准：**  
- `pyproject.toml` 依赖列表含上述约束；无其它无关依赖变更。  

**验证命令：**  
```bash
python3 -c "import pathlib; t=pathlib.Path('pyproject.toml').read_text(); assert 'langfuse>=3.0,<5.0' in t; print('T2 ok')"
```

**禁止扩展范围：** 不升级/删除其它依赖；不改 `requires-python`。  

---

### T3

**任务名称：** 实现 summarize_for_trace 脱敏摘要  

**计划依据：** `plan.md` §3.5；D9、D10、D16（摘要函数本体）  

**依赖任务：** T1  

**文件范围：**  
- `agent/core/observability/redact.py`（新建；若目录不存在一并创建，本任务只写此文件）  

**实施内容：**  
1. 实现 `summarize_for_trace(value) -> str`：  
   - 非 str 转为 `str` 或紧凑 JSON（失败则 `str(value)`）；  
   - 先 `mask_token`（从 `agent.tools.gitee_api`）；  
   - 再正则/替换剥离 `Bearer …`、`sk-…`、`api_key=` / `token=` 赋值片段；异常 → 返回 `[redacted]`；  
   - 长度 > `LANGFUSE_SUMMARY_MAX_CHARS` → 截断并追加 `\n…[truncated]`。  

**完成标准：**  
- 输入含 `sk-live-secret` 的字符串，输出**不包含**子串 `sk-live-secret`。  
- 超长输入截断后长度 ≤ `LANGFUSE_SUMMARY_MAX_CHARS + len('\n…[truncated]')`，且以该后缀结尾（若触发截断）。  

**验证命令：**  
```bash
python3 -c "from agent.core.observability.redact import summarize_for_trace; s=summarize_for_trace('token sk-live-secret here'); assert 'sk-live-secret' not in s; print('T3 ok', s[:80])"
```

**禁止扩展范围：** 不实现 facade；不改 `mask_token` 原函数；不做前端。  

---

### T4

**任务名称：** 实现 langfuse_facade + 包导出  

**计划依据：** `plan.md` §3.3；D4–D6、D11、D12、D16、D17、D19  

**依赖任务：** T1、T2、T3  

**文件范围：**  
- `agent/core/observability/langfuse_facade.py`（新建）  
- `agent/core/observability/__init__.py`（新建或改）  

**实施内容：**  
1. 实现：`is_enabled`、`begin_run_trace`、`record_intent_observation`、`get_langchain_callbacks`、`end_run_trace`、`flush_traces`（行为严格按 plan §3.3）。  
2. `langfuse` / `CallbackHandler` **仅**在 `is_enabled()` 为真的路径惰性 import（D19）。  
3. Client 初始化必须带全局 mask=`summarize_for_trace`（D16；参数名按已安装 SDK 文档等价适配；**若完全无 mask API：本任务失败退出，不得静默跳过**）。  
4. `create_trace_id(seed=run_id)`；metadata 必含 `run_id`、`thread_id`。  
5. 同 `run_id` 意图只记一次（contextvars）。  
6. 任意底层异常吞掉，只打日志（D11）。  
7. `__init__.py` 导出上述公共 API（及必要时 `summarize_for_trace`）。  

**完成标准：**  
- 默认环境下 `is_enabled()` False；`get_langchain_callbacks('r')==[]`；`begin/record/end/flush` 调用不抛。  
- 强制 monkeypatch enabled + 假 client 时（由 T7 详测）：能写入带 `run_id` 的意图字段。  

**验证命令：**  
```bash
python3 -c "from agent.core.observability import is_enabled, begin_run_trace, record_intent_observation, get_langchain_callbacks, end_run_trace, flush_traces; assert is_enabled() is False; assert get_langchain_callbacks('r')==[]; begin_run_trace('r', thread_id='t'); end_run_trace('r', status='completed'); flush_traces(); print('T4 ok')"
```

**禁止扩展范围：** 不改 `runtime` / `streaming_runtime`；不挂 middleware；不改 `task_intent` 内部。  

---

### T5

**任务名称：** streaming 注入 callbacks 与 run_id  

**计划依据：** `plan.md` §3.4.1；D8、D18  

**依赖任务：** T4  

**文件范围：**  
- `agent/core/streaming_runtime.py`  

**实施内容：**  
1. 在 `run_agent_with_event_stream` 的 `agent.stream_events(..., config=...)` 中：  
   - `configurable` 同时包含 `thread_id` 与 `run_id`；  
   - `callbacks` = `get_langchain_callbacks(run_id)`（关闭时为空列表）。  
2. 不新增 ObservabilityMiddleware；不改 SSE 事件 schema。  

**完成标准：**  
- 源码中 `stream_events` 的 config 含 `run_id` 与 `callbacks`（可读检查或 import 冒烟）。  
- 默认观测关闭时行为：callbacks 为空，调用不抛。  

**验证命令：**  
```bash
python3 -c "import inspect; from agent.core import streaming_runtime as sr; src=inspect.getsource(sr.run_agent_with_event_stream); assert 'run_id' in src and 'callbacks' in src and 'get_langchain_callbacks' in src; print('T5 ok')"
```

**禁止扩展范围：** 不改 todo/文本流解析逻辑；不改限额 tracker；不引入第二套 trace id。  

---

### T6

**任务名称：** runtime 贯通 begin / intent / end  

**计划依据：** `plan.md` §3.4.2–3；D6、D7、D15、AC-2/3/8  

**依赖任务：** T4  

**文件范围：**  
- `agent/core/runtime.py`  

**实施内容：**  
1. 凡 `record_run(..., status="running")` 之后：`begin_run_trace(run_id, thread_id=..., task_kind=...)`。  
2. 在持有 `IntentDecision` 处（`classify_with_decision` 返回后）调用 `record_intent_observation(run_id, decision)`；若当前仅 `classify_task_kind`，改为先 `classify_with_decision` 再取 `final_kind` 并记录（**不**在 `task_intent` 模块内联网）。  
3. `finally`（或等价收尾）**最先** best-effort：`end_run_trace(run_id, status=completed|error|cancelled)`；取消路径 status=`cancelled`（D15）；不得因观测异常改变原有 raise/return。  
4. sync / inspect 短路径：同样 begin + intent + end；不依赖 stream callbacks。  

**完成标准：**  
- `runtime.py` 出现 `begin_run_trace`、`record_intent_observation`、`end_run_trace` 引用。  
- 取消收尾路径可见 `cancelled` 状态传入 `end_run_trace`（或与现有 `_cancel` 辅助函数等价封装）。  
- 不修改 `dashboard_routes.py`。  

**验证命令：**  
```bash
python3 -c "import pathlib; t=pathlib.Path('agent/core/runtime.py').read_text(); assert 'begin_run_trace' in t and 'record_intent_observation' in t and 'end_run_trace' in t; print('T6 ok')"
```

**禁止扩展范围：** 不改并发锁 / 记忆写回业务语义；不写 dashboard 意图 span；不改前端。  

---

### T7

**任务名称：** verify_langfuse_trace 契约脚本  

**计划依据：** `plan.md` §6；D14；L8；AC-1、3、5、6  

**依赖任务：** T3、T4  

**文件范围：**  
- `scripts/verify_langfuse_trace.py`（新建）  

**实施内容：**  
实现并在 `__main__` 跑通下列断言（失败 exit ≠ 0）：  
1. 默认 / 无 key → `is_enabled()` False；begin/record/end/get_callbacks 不抛；callbacks=`[]`。  
2. Monkeypatch 假 Recorder + 强制 enabled：`begin` + `record_intent` 后记录含 `run_id` 与 `gated`/`guard_changed`/`final_kind`。  
3. `summarize_for_trace('...sk-live-secret...')` 输出不含该明文。  
4. 同 `run_id` 两次 `record_intent` → 仅一条意图。  
5. 底层 raise 时 facade 不向调用方抛。  

**完成标准：**  
- 脚本在无真实 Langfuse 账号下 **PASS**。  
- 打印简短汇总；失败非零退出。  

**验证命令：**  
```bash
python3 scripts/verify_langfuse_trace.py
```

**禁止扩展范围：** 不要求网络访问真实 Langfuse；不改生产代码（仅脚本）。  

---

### T8

**任务名称：** Validate 对照 Spec 报告骨架  

**计划依据：** `plan.md` §5 AC 映射；`spec.md` AC-1～10；`AGENTS_副本2.md` Validate（验证报告产物；非 plan §4 代码清单内文件）  

**依赖任务：** T5、T6、T7  

**文件范围：**  
- `docs/P1_LANGFUSE_TRACE_VALIDATION.md`（新建）  

**实施内容：**  
1. 建立验收表：验收标准 | 实现证据 | 自动化测试 | 人工审查结果。  
2. 覆盖 AC-1～10，并注明 L1–L8；标出「契约 PASS / 真平台联调待补」的有条件合并项（若有）。  
3. 记录 `verify_langfuse_trace.py` 运行结果；列出人工审查项：状态转移（begin→end）、多轮 run_id、短路径、脱敏、关闭回归、安全（无密钥入库）。  

**完成标准：**  
- 文档存在且每条 AC 有一行；未声称「未跑脚本却全绿」。  

**验证命令：**  
```bash
python3 -c "import pathlib; p=pathlib.Path('docs/P1_LANGFUSE_TRACE_VALIDATION.md'); assert p.exists() and 'AC-1' in p.read_text() and 'AC-10' in p.read_text(); print('T8 ok')"
```

**禁止扩展范围：** 不在本任务改业务代码；不擅自合并/发布。  

---

## 2. 覆盖追溯

| Plan / Spec | 任务 |
|---|---|
| D1 依赖 | T2（T4 依赖 T2，避免孤立） |
| D2/D3/D9 配置 | T1 |
| D10 脱敏函数 | T3 |
| D4–D6/D11/D12/D16/D19 facade | T4 |
| D8/D18 streaming | T5 |
| D6/D7/D15 runtime | T6 |
| D14/L8 契约 | T7 |
| AC-1～10 验收文档 | T8 |
| 禁止 ObservabilityMiddleware / 改 SSE | 各任务「禁止扩展范围」 |

---

## 3. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 T1–T8；字段按用户指定八项固定模板 |
| v1.0.1 | 2026-12-13 | 三项质检：字段统一为「文件范围」；T4 依赖补 T2；修正 DAG 图；T8 追溯写明 |
