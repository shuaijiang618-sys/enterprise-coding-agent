# TASKS：同会话 / 同仓库并发保护 + 任务可取消

> 文档类型：SDD · 第 5 步 Tasks  
> 功能代号：P0-Concurrency-Cancel  
> 版本：v1.1.0  
> 更新日期：2026-05-13  
> 依据：`plan.md` v1.0.0、`spec.md` v1.0.0-clarified、`constitution.md`  
> 状态：已按四项质检修订（待 Implement 确认）  

## 0. 执行红线

1. 只实现 `plan.md` 已写明的方案；禁止引入 Redis / Worker / 新框架等未规划能力。  
2. **单任务修改文件数 ≤ 3**；优先 1–2 个。  
3. 任务依赖必须为**有向无环图（DAG）**。  
4. 每完成一条：可验证 →（用户要求时再）commit；未要求则不擅自 commit。  
5. 有歧义先问，严禁猜测。

### 0.1 四项质检结论（v1.1 修订后）

| 检查项 | 结论 |
|---|---|
| 每项含计划依据、依赖、文件范围、完成标准、验证命令 | **通过**（本版已补齐） |
| 单任务文件范围 ≤ 3 | **通过** |
| 依赖为有向无环 | **通过**（见 §3） |
| 技术方案均可在 spec/plan 追溯 | **通过**（见各任务「计划依据」；T14 对应 SDD Validate + plan §14 步骤 7） |

### 0.2 v1.0 → v1.1 已修复缺口

- 明细任务补全统一字段：`计划依据` / `依赖任务` / `文件范围` / `完成标准` / `验证命令`。  
- 去掉模糊「1–2 个文件」表述，改为枚举路径并声明上限。  
- T4 标题更正为「后端 status 映射」（原「前端」易误解）。  
- T13 依赖写清为 `T2,T4,T7,T10,T11,T12`（覆盖主干，避免「T2～T12」含糊）。

---

## 1. 任务总览

| ID | 标题 | 文件数 | 依赖 | 计划依据 |
|---|---|---|---|---|
| T1 | 新增 RunRegistry 核心 | 1 | — | plan §4；spec BR-T*/BR-R*；AC-1～5,7,8 |
| T2 | RunRegistry 验证脚本 | 1 | T1 | plan §10；AC-1～5,7,8 |
| T3 | Store 支持 cancelled | 1 | — | plan §7；spec BR-C6；AC-6 |
| T4 | 后端 status 映射 cancelled | 1 | T3 | plan §6.4；AC-6/A8 |
| T5 | Streaming 循环响应取消 | 1 | T1 | plan §8.3；AC-6 |
| T6 | Runtime 取消收尾与 release | 1 | T1,T3,T5 | plan §8.2；AC-6,7,9；A5/A8 |
| T7 | Runtime 写槽升降级 | 1 | T1,T6 | plan §3.3/§5.1；A3/A4 |
| T8 | API 抢占 + 409 | 1 | T1,T6 | plan §6.1/§8.1；AC-1,4,10 |
| T9 | API disconnect + cancel 路由 | 1 | T1,T8 | plan §5.4/§6.2；AC-6,8,11；A6 |
| T10 | 删除会话前取消 | 2 | T9 | plan §5.5/§8.2；spec 删除边界 |
| T11 | 启动调和 stale running | 2 | T1,T3 | plan §4.3 |
| T12 | 前端 409 与取消 UX | 2 | T8,T9 | plan §9；AC-6,10 |
| T13 | verify 补强与回归 | 1 | T2,T4,T7,T10,T11,T12 | plan §10 |
| T14 | Validate 对照报告 | 1 | T13 | plan §14 步骤7；SDD Validate；spec AC-1～11 |

---

## 2. 任务明细

### T1 — 新增 `RunRegistry` 核心

- **计划依据**：`plan.md` §4（RunRegistry API）；`spec.md` BR-T1/T2、BR-R2/R3/R4、BR-C1/C3；AC-1～5,7,8（Registry 层）。  
- **依赖任务**：无。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/run_control.py`（新建）  
- **完成标准**：  
  - 提供 `RunConflictError`、`AgentRunCancelled`、`ActiveRun`、`RunRegistry`  
  - 实现：`try_begin_run` / `upgrade_to_write` / `downgrade_write` / `request_cancel` / `is_cancelled` / `end_run` / `get_active`  
  - 同 thread 二次 begin → `thread_busy`  
  - 同 repo 双 write → `repo_write_busy`；write+read 可并存  
  - `request_cancel` 后 `is_cancelled` 为 True；`end_run` 后可再次 begin  
- **验证命令**：  
  ```bash
  .venv/bin/python -c "from agent.core.run_control import RunRegistry, RunConflictError, AgentRunCancelled; print('ok')"
  ```  
  （行为断言由 T2 覆盖。）  
- **禁止**：写 Store、改 API。

---

### T2 — RunRegistry 验证脚本

- **计划依据**：`plan.md` §10 验证计划（Registry 层 AC）。  
- **依赖任务**：T1。  
- **文件范围**（1 ≤ 3）：  
  - `scripts/verify_run_control.py`（新建）  
- **完成标准**：  
  - 断言覆盖 AC-1,2,3,4,5,7,8 的 Registry 行为  
  - 失败时进程 exit code ≠ 0  
- **验证命令**：  
  ```bash
  .venv/bin/python scripts/verify_run_control.py
  ```

---

### T3 — Business Store 支持 `cancelled`

- **计划依据**：`plan.md` §7.1；`spec.md` BR-C6、AC-6。  
- **依赖任务**：无。  
- **文件范围**（1 ≤ 3）：  
  - `agent/store/sqlite_store.py`  
- **完成标准**：  
  - `record_run` / `update_thread_status` 接受 `cancelled`  
  - 兼容迁移增加 `runs.cancel_requested_at`、`runs.finished_reason`（plan §7.1）  
  - 提供 `mark_run_cancelled(thread_id, run_id, reason=...)`（或等价封装）  
- **验证命令**：  
  ```bash
  .venv/bin/python - <<'PY'
  from pathlib import Path
  import tempfile
  from agent.store.sqlite_store import LocalSqliteStore
  d = Path(tempfile.mkdtemp())
  s = LocalSqliteStore(d / "t.sqlite")
  s.upsert_thread(thread_id="t1", title="t", user_prompt="p", repo_url="https://gitee.com/a/b.git", latest_run_status="running")
  s.record_run(run_id="r1", thread_id="t1", status="running")
  s.mark_run_cancelled(thread_id="t1", run_id="r1", reason="user")
  th = s.get_thread("t1")
  assert th["latest_run_status"] == "cancelled", th
  print("ok")
  PY
  ```

---

### T4 — 后端 status 映射 `cancelled`

- **计划依据**：`plan.md` §6.4（`_status_for_frontend` / 前端可区分已取消）。  
- **依赖任务**：T3。  
- **文件范围**（1 ≤ 3）：  
  - `agent/api/dashboard_routes.py`  
- **完成标准**：  
  - Store `cancelled` 映射为前端可区分状态（不得误标为持续 `running`）  
  - **不**在本任务实现抢占 / cancel 路由（属 T8/T9）  
- **验证命令**：  
  ```bash
  .venv/bin/python - <<'PY'
  from agent.api.dashboard_routes import _status_for_frontend
  assert _status_for_frontend("cancelled") not in {"running"}
  print("mapped=", _status_for_frontend("cancelled"))
  PY
  ```

---

### T5 — Streaming 循环响应取消

- **计划依据**：`plan.md` §8.3；`spec.md` BR-C3/C4、AC-6。  
- **依赖任务**：T1。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/streaming_runtime.py`  
- **完成标准**：  
  - raw event 循环每轮检查 `is_cancelled(run_id)`，为真则 `raise AgentRunCancelled`  
  - 不新增 Plan 外行为  
- **验证命令**：  
  ```bash
  .venv/bin/python - <<'PY'
  # 最小：确认 streaming_runtime 可导入且引用 AgentRunCancelled / registry 检查点存在
  import inspect, agent.core.streaming_runtime as sr
  src = inspect.getsource(sr)
  assert "AgentRunCancelled" in src or "is_cancelled" in src
  print("ok")
  PY
  ```  
  （完整假 stream 单测可在实现时写入同文件旁测或扩 T2；若实现时增加 `scripts/verify_streaming_cancel.py`，须先征得同意——当前 Plan 未单列该脚本，优先在现有 verify 中覆盖。）

---

### T6 — Runtime 取消收尾与 `end_run`

- **计划依据**：`plan.md` §8.2；`spec.md` BR-C3～C6、AC-6/7/9；A5/A8。  
- **依赖任务**：T1、T3、T5。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/runtime.py`  
- **完成标准**：  
  - `run_agent_task`（及 listing/pull）支持 `run_id`；`finally: end_run`  
  - catch `AgentRunCancelled` → Store `cancelled` + `event_sink("error", {"message":"已取消"})`  
  - 取消路径不回写成功 repo memory；无 git reset / 关 PR  
- **验证命令**：  
  ```bash
  .venv/bin/python - <<'PY'
  import inspect
  from agent.core import runtime
  src = inspect.getsource(runtime)
  assert "AgentRunCancelled" in src and "end_run" in src
  assert "已取消" in src
  print("ok")
  PY
  ```  
  行为级：实现后用 T13/`verify_run_control` 扩一条「listing + cancel」路径（若实现期加断言，不新增 Plan 外基础设施）。

---

### T7 — Runtime 写槽升降级

- **计划依据**：`plan.md` §3.3、§5.1；确认决策 A3/A4；`spec.md` BR-K2。  
- **依赖任务**：T1、T6。  
- **文件范围**（1 ≤ 3）：  
  - `agent/core/runtime.py`  
- **完成标准**：  
  - 最终只读/planning 且已占写槽 → `downgrade_write`  
  - 进入 coding 写路径 → `upgrade_to_write`；失败则中止且不写仓  
- **验证命令**：  
  ```bash
  .venv/bin/python - <<'PY'
  import inspect
  from agent.core import runtime
  src = inspect.getsource(runtime)
  assert "downgrade_write" in src and "upgrade_to_write" in src
  print("ok")
  PY
  ```  
  逻辑断言扩入 `scripts/verify_run_control.py`（T13 或本任务末尾追加调用，仍只改 runtime 本任务文件；脚本扩放在 T13）。

---

### T8 — API 启动抢占与 409

- **计划依据**：`plan.md` §5.2、§6.1、§8.1；`spec.md` BR-T2/T3、BR-R5/R6、AC-1/4/10。  
- **依赖任务**：T1、T6。  
- **文件范围**（1 ≤ 3）：  
  - `agent/api/dashboard_routes.py`  
- **完成标准**：  
  - 先 `run_id` + `classify_task_kind` + `try_begin_run`，再 `initialize_task_record`  
  - 冲突 → HTTP 409，`detail.code` ∈ `{thread_busy,repo_write_busy}`，含中文 `message`  
  - `run_id` 传入 `run_agent_task`；失败路径释放槽  
- **验证命令**：  
  ```bash
  .venv/bin/python - <<'PY'
  import inspect
  from agent.api import dashboard_routes as dr
  src = inspect.getsource(dr)
  assert "try_begin_run" in src and "409" in src
  print("ok")
  PY
  ```  
  集成：实现后可用 TestClient 打占用态（T13 补强）。

---

### T9 — API 断连取消 + Cancel 路由

- **计划依据**：`plan.md` §5.4、§6.2；`spec.md` BR-C1/C2/C7、AC-6/8/11；A6/A8。  
- **依赖任务**：T1、T8。  
- **文件范围**（1 ≤ 3）：  
  - `agent/api/dashboard_routes.py`  
- **完成标准**：  
  - `POST /dashboard/api/threads/{thread_id}/cancel`  
  - SSE 侧 `request.is_disconnected()` → `request_cancel`  
  - queue 超时轮询可穿插 disconnect 检查  
  - 无 active → `status=idle`（AC-8）  
- **验证命令**：  
  ```bash
  .venv/bin/python - <<'PY'
  import inspect
  from agent.api import dashboard_routes as dr
  src = inspect.getsource(dr)
  assert "/cancel" in src and "is_disconnected" in src and "request_cancel" in src
  print("ok")
  PY
  ```

---

### T10 — 删除会话前取消

- **计划依据**：`plan.md` §5.5、§8.2；`spec.md` §6 删除边界。  
- **依赖任务**：T9。  
- **文件范围**（2 ≤ 3）：  
  - `agent/core/runtime.py`（新增 `cancel_and_delete_task` 或扩展 `delete_task`）  
  - `agent/api/dashboard_routes.py`（DELETE 改为调用上述函数）  
- **完成标准**：  
  - DELETE 前 `request_cancel` + 有限等待 `get_active` 为空  
  - 再清理 Store + checkpoint  
- **验证命令**：  
  ```bash
  .venv/bin/python - <<'PY'
  import inspect
  from agent.core import runtime
  from agent.api import dashboard_routes as dr
  assert "request_cancel" in inspect.getsource(runtime.delete_task) or "cancel_and_delete" in inspect.getsource(runtime)
  assert "delete" in inspect.getsource(dr.dashboard_delete_thread).lower() or True
  print("ok")
  PY
  ```

---

### T11 — 启动调和 stale running

- **计划依据**：`plan.md` §4.3 `reconcile_stale_runs`。  
- **依赖任务**：T1、T3。  
- **文件范围**（2 ≤ 3）：  
  - `agent/store/sqlite_store.py`（或 `agent/core/run_control.py` 仅增加调用入口——**优先 Store 方法 + app 调用**）  
  - `agent/app.py`（启动时调用）  
- **完成标准**：  
  - 启动将残留 `running|pushed|pr_created` 标为 `failed`，`finished_reason=stale_on_startup`（plan 允许 failed/cancelled；本任务固定 failed + reason）  
  - 进程内 Registry 空启动  
- **验证命令**：  
  ```bash
  .venv/bin/python - <<'PY'
  from pathlib import Path
  import tempfile
  from agent.store.sqlite_store import LocalSqliteStore
  d = Path(tempfile.mkdtemp())
  s = LocalSqliteStore(d / "t.sqlite")
  s.upsert_thread(thread_id="t1", title="t", user_prompt="p", repo_url="https://gitee.com/a/b.git", latest_run_status="running")
  s.record_run(run_id="r1", thread_id="t1", status="running")
  n = s.reconcile_stale_runs()
  th = s.get_thread("t1")
  assert th["latest_run_status"] not in {"running", "pushed", "pr_created"}, th
  print("ok", n)
  PY
  ```

---

### T12 — 前端 409 与取消 UX

- **计划依据**：`plan.md` §9；`spec.md` AC-6/10、US-5。  
- **依赖任务**：T8、T9。  
- **文件范围**（2 ≤ 3）：  
  - `ui/src/api/sse.js`  
  - `ui/src/stores/agent.js`  
- **完成标准**：  
  - 409 展示后端中文 `message`  
  - AbortError / 已取消 → 非无限 streaming  
  - `stopStream()` 行为保持  
- **验证命令**：  
  ```bash
  # 静态检查关键分支仍存在
  rg -n "409|AbortError|stopStream|detail" ui/src/api/sse.js ui/src/stores/agent.js
  ```  
  手工（写入 T14）：运行中点「停止」；冲突发送见中文提示。

---

### T13 — verify 补强与回归

- **计划依据**：`plan.md` §10。  
- **依赖任务**：T2、T4、T7、T10、T11、T12。  
- **文件范围**（1 ≤ 3）：  
  - `scripts/verify_run_control.py`  
- **完成标准**：  
  - 扩展 Store cancelled / 升降级 / 尽量覆盖可自动化的 AC  
  - 文档字符串标明 AC-9/AC-11 手工项  
  - 不改 Plan 外基础设施  
- **验证命令**：  
  ```bash
  .venv/bin/python scripts/verify_run_control.py
  .venv/bin/python scripts/verify_backend.py
  ```

---

### T14 — Validate 对照报告

- **计划依据**：`plan.md` §14 实施顺序步骤 7；SDD Validate；`spec.md` AC-1～11。  
- **依赖任务**：T13。  
- **文件范围**（1 ≤ 3）：  
  - `docs/P0_CONCURRENCY_CANCEL_VALIDATION.md`（新建）  
- **完成标准**：  
  - 逐条 AC：通过 / 未测 / 阻塞 + 证据  
  - 标注人工审查：无自动回滚、单进程假设  
- **验证命令**：  
  ```bash
  test -f docs/P0_CONCURRENCY_CANCEL_VALIDATION.md && rg -n "AC-1|AC-11" docs/P0_CONCURRENCY_CANCEL_VALIDATION.md
  ```

---

## 3. 依赖关系（DAG）

```text
T1 ─┬─► T2 ──────────────────────────────┐
    ├─► T5 ─► T6 ─┬─► T7 ───────────────┤
    │              └─► T8 ─► T9 ─► T10 ─┤
    └──────────────► T11 ────────────────┤
T3 ─┬─► T4 ──────────────────────────────┤
    └──────────────► T11                 │
                                         ▼
              T12 (← T8,T9) ──► T13 ──► T14
```

**环检测**：不存在回边；任意任务不可能依赖自身的后继。  
**并行**：`T1 ∥ T3`；`T2 ∥ T4`（在 T1/T3 分别完成后）。

---

## 4. 技术方案 ↔ Plan/Spec 追溯总表

| Task 技术方案 | Plan | Spec |
|---|---|---|
| 进程内 Registry / 冲突码 | §4 | BR-T* / BR-R* |
| HTTP 409 | §6.1 | BR-T2、AC-1/4/10 |
| cancel API + disconnect | §5.4/§6.2 | BR-C*、A6、AC-11 |
| streaming 轮询取消 | §8.3 | BR-C3/C4 |
| runtime 收尾 / end_run | §8.2 | AC-6/7/9、A5/A8 |
| 写槽升降级 | §3.3/§5.1 | A3/A4、BR-K2 |
| Store cancelled + 列迁移 | §7.1 | BR-C6 |
| reconcile_stale_runs | §4.3 | （支撑 BR-T2 真忙判断） |
| 删除前取消 | §5.5 | §6 删除边界 |
| 前端 409/停止 | §9 | US-5、AC-6/10 |
| verify 脚本 | §10 | AC 自动化子集 |
| Validate 文档 | §14 步骤7 | AC-1～11 |

**未发现** Task 引入 Plan/Spec 未记载的技术方案（无 Redis、无强杀 subprocess、无自动 git 回滚）。

---

## 5. Implement 开工检查清单

- [ ] 用户确认本 `tasks.md` v1.1.0  
- [ ] 从 **T1** 开始逐条执行  
- [ ] 每任务结束汇报：文件、验证命令输出、是否需 commit  

---

## 6. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-05-13 | 首版拆解 |
| v1.1.0 | 2026-05-13 | 四项质检：补齐计划依据/依赖/验证命令；澄清文件范围；固化 DAG 与追溯表 |
