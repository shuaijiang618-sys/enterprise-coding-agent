# PLAN：同会话 / 同仓库并发保护 + 任务可取消

> 文档类型：SDD · 第 4 步 Plan  
> 功能代号：P0-Concurrency-Cancel  
> 版本：v1.0.0  
> 更新日期：2026-05-13  
> 依据：`spec.md`（v1.0.0-clarified）、`constitution.md`、`AGENTS_副本2.md`  
> 状态：待 Tasks / Implement  

## 0. 计划约束

1. **禁止**修改 `spec.md` 的功能范围、验收标准与已确认决策 A1–A8。  
2. 必须符合 `constitution.md`：API / Runtime / Streaming 分层；Checkpoint 与 Business Store 分家；单机基线优先；不引入多机队列基础设施（属 Out of Scope）。  
3. 本 Plan 覆盖 `spec.md` 全部 AC-1～AC-11 与 BR-*。  
4. P0 部署假设：**单进程** FastAPI/Uvicorn 教学/本地运行；跨进程互斥不在本 Plan。

---

## 1. 目标与方案摘要

在现有「Dashboard POST SSE → 后台线程跑 `run_agent_task`」链路上，增加：

1. **会话执行槽**：同一 `thread_id` 同时仅 1 个 active run。冲突 → **HTTP 409**，不启动 Agent。  
2. **仓库写槽**：同一规范化 Gitee 仓库同时仅 1 个 **写任务** active run。冲突 → **HTTP 409**。只读可并行（A3）。`sync` 算写（A4）。  
3. **取消**：显式取消 API + 前端「停止」/连接断开（A6）→ 协作式停止 → Store/`run` 状态 **`cancelled`**，SSE 正常 `error`/`thread_done`/`done` 收尾；不回滚本地改动（A5）。  
4. **删除会话**：若仍有 active run，先取消再删。

核心新增模块：`agent/core/run_control.py`（进程内注册表 + 取消旗标），由 API 在启动前抢占、由 Streaming/Runtime 在循环中轮询。

---

## 2. 现状与差距

| 点 | 现状 | 缺口 |
|---|---|---|
| 同会话互斥 | 前端 `streaming` 防连点；后端无硬互斥 | 多标签/双客户端可并行打同一 thread |
| 同仓写互斥 | 无 | 多 thread 可同时改同一 `projects/<repo>` |
| 取消 | 前端 `AbortController` +「停止」；后端不协作停止 | abort 后 worker 仍跑到限额/自然结束 |
| 状态 | `running`/`completed`/`failed`/`awaiting_approval` 等 | 缺 `cancelled`；`initialize_task_record` 过早标 running |
| 删除会话 | 直接删 Store/checkpoint | 可能留下孤儿执行继续写仓 |

---

## 3. 架构设计

### 3.1 组件职责

```text
Vue (停止按钮 / AbortController)
  -> Dashboard API
       ├─ 启动前：classify 粗判写/只读 → try_acquire(thread[, repo_write])
       │         失败 → 409 Conflict（不建 SSE、不跑 Agent）
       ├─ POST SSE：Request.is_disconnected 侦测 → request_cancel
       ├─ POST /cancel：request_cancel
       └─ DELETE thread：request_cancel → 等待释放 → delete_task
  -> run_control.RunRegistry（进程内）
  -> runtime.run_agent_task（持有 run_id，结束时 release）
  -> streaming_runtime 事件循环：每事件检查 is_cancelled → 抛 AgentRunCancelled
  -> LocalSqliteStore：runs.status / threads.latest_run_status = cancelled|running|...
```

| 模块 | 职责 | 禁止 |
|---|---|---|
| `dashboard_routes.py` | 抢占/冲突 HTTP、SSE 断连取消、cancel API、删除前取消 | 实现意图分类细节、工具执行 |
| `run_control.py` | 进程内 thread/repo 槽、cancel Event、active 映射 | 持久化聊天正文 |
| `runtime.py` | 启动后登记 run、结束/取消时更新 Store 并 release；delete 前协调取消 | 解析 raw token |
| `streaming_runtime.py` | 循环内响应取消 | 改业务规则 |
| `task_intent.py` | 复用 `is_read_only_task`；`sync`/`coding` 为写 | — |
| `sqlite_store.py` | 支持 `cancelled` 状态读写 | 当分布式锁 |
| `ui` | 409 提示、停止、展示已取消 | 自建互斥逻辑代替后端 |

### 3.2 执行中 vs 终态（实现口径）

**占用会话执行槽 / 可被取消的 active 状态**（Store `latest_run_status` 或 runs.status）：

- `running`
- `pushed`
- `pr_created`

**不占用执行槽（A7）**：

- `awaiting_approval`
- `completed`
- `failed`
- `cancelled`

### 3.3 写任务判定

启动前调用现有 `classify_task_kind(prompt)`，再用：

```text
needs_repo_write_slot = not is_read_only_task(task_kind)
```

即：`coding`、`sync` 占仓库写槽；`analysis`/`planning`/`qa`/`inspect`/`review` 不占。  
（与现有 `is_read_only_task` 一致，满足 A3/A4。）

> HITL：coding 无方案时 runtime 会先走 planning；**抢占写槽应以「本轮最终将执行的 task_kind」为准**。  
> 实现约定：在 `run_agent_task` **完成分流、得到本轮实际 task_kind 之后、产生写副作用之前** 再确认/升级写槽；API 层可先按初步分类尝试抢占，若 runtime 将 coding 降为 planning，则 **释放写槽、仅保留会话槽**（避免方案阶段误占写槽）。详见 §5 时序。

### 3.4 仓库身份键

复用 `parse_gitee_repo_url` / 现有规范化：

```text
repo_key = "{owner}/{repo}".lower()
```

输入支持完整 URL 与 `owner/repo`（已有 `_normalize_dashboard_repo_url`）。

---

## 4. 模块设计：`agent/core/run_control.py`

### 4.1 类型

```python
class RunConflictError(Exception):
    code: Literal["thread_busy", "repo_write_busy"]
    message: str  # 中文用户可见

class AgentRunCancelled(Exception):
    """协作式取消；由 streaming/runtime 抛出并转为 cancelled 终态。"""

@dataclass
class ActiveRun:
    run_id: str
    thread_id: str
    repo_key: str | None
    is_write: bool
    cancel_event: threading.Event
```

### 4.2 RunRegistry（进程内单例）

| 方法 | 行为 |
|---|---|
| `try_begin_run(thread_id, run_id, *, repo_key, is_write) -> ActiveRun` | 若 thread 已有 active → `RunConflictError(thread_busy)`；若 `is_write` 且 repo 已被其他 write active 占用 → `repo_write_busy`；否则登记 |
| `upgrade_to_write(run_id, repo_key)` | planning→coding 确认实施时升级占写槽；若仓已被占则失败并应中止本轮（极少见，跨会话） |
| `downgrade_write(run_id)` | coding 入口被改走 planning 时释放写槽，保留会话槽 |
| `request_cancel(thread_id) -> bool` | 对该 thread 当前 active run 的 `cancel_event.set()`；无 active 返回 False |
| `is_cancelled(run_id\|thread_id) -> bool` | 供 streaming 轮询 |
| `end_run(run_id)` | 移除登记，释放 thread 槽与写槽 |
| `get_active(thread_id) -> ActiveRun \| None` | 查询 |

实现：`threading.RLock` 保护 `dict[thread_id]` / `dict[repo_key -> run_id]`。  
**不引入 Redis/外部锁**（符合 Out of Scope 与单机 Constitution 基线）。

### 4.3 与 Store 双写

| 时机 | Store |
|---|---|
| begin 成功 | `record_run(..., status=running)`；`update_thread_status(running)` |
| 取消接受 | `status=cancelled`，`finished_at`；thread `latest_run_status=cancelled` |
| 正常结束 | 维持现有 completed / awaiting_approval / failed |
| end_run | 必须在 finally 调用，防止槽泄漏 |

进程崩溃导致 Store 残留 `running`：P0 增加启动钩子（可选，建议做）`reconcile_stale_runs()`——进程启动时把所有 `running|pushed|pr_created` 标为 `failed`（或 `cancelled`）并清空 Registry。避免假性「会话忙」。

---

## 5. 关键时序

### 5.1 启动成功（AC-2 / AC-3）

```text
POST .../stream-message
  -> normalize repo_url
  -> 生成/校验 thread_id、run_id
  -> classify_task_kind(prompt) 得到 preliminary_kind
  -> registry.try_begin_run(thread, run, repo_key, is_write=not read_only(preliminary))
  -> 成功后 initialize_task_record / 开 SSE / worker: run_agent_task
  -> runtime 内最终 task_kind 确定：
       若最终为只读且 preliminary 为写：downgrade_write
       若最终为写且 preliminary 为只读：upgrade_to_write（失败则本轮失败，不写仓）
  -> 执行 ...
  -> finally: 更新 Store 终态; registry.end_run
  -> SSE: thread_done + done
```

### 5.2 会话冲突（AC-1 / AC-10）

```text
try_begin_run → RunConflictError(thread_busy)
  -> HTTP 409
  -> body.detail = "当前会话已有任务正在执行，请等待结束或先停止后再试"
  -> 不创建 worker、不调用工具
```

前端：`streaming` 保持 false；展示错误文案。

### 5.3 仓库写冲突（AC-4 / AC-5）

```text
S1 write active on repo R
S2 write try_begin → repo_write_busy → 409
S2 read try_begin(is_write=false) → 成功（不占 repo 写槽）
```

### 5.4 用户停止 / Abort（AC-6 / AC-7 / A8）

```text
UI stopStream() → fetch abort
  -> event_iter 侧：await request.is_disconnected() 或 wait_for(queue) 时检测 disconnect
  -> registry.request_cancel(thread_id)
  -> streaming 下一事件检查到 cancel → raise AgentRunCancelled
  -> runtime catch：Store=cancelled；record_event 已取消；event_sink error(message="已取消")
  -> thread_done + done；end_run
```

显式 API 同旗标路径（供删除会话、未来多端）：

```text
POST /dashboard/api/threads/{thread_id}/cancel
  -> request_cancel
  -> 200 { "ok": true, "status": "cancelling"|"cancelled"|"idle" }
```

### 5.5 删除会话（边界）

```text
DELETE /threads/{id}
  -> request_cancel
  -> 短等待 active 释放（例如最多 N 秒轮询 registry.get_active）
  -> delete_task（现有 Store+checkpoint 清理）
```

---

## 6. API 变更

### 6.1 现有

| 方法 | 路径 | 变更 |
|---|---|---|
| POST | `/dashboard/api/threads/stream-message` | 启动前抢占；409 冲突；SSE 支持取消收尾 |
| POST | `/dashboard/api/threads/{thread_id}/stream-message` | 同上 |
| DELETE | `/dashboard/api/threads/{thread_id}` | 先取消再删 |

### 6.2 新增

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/dashboard/api/threads/{thread_id}/cancel` | 取消该会话当前 active run |

#### 409 响应（冲突未启动）

```json
{
  "detail": {
    "code": "thread_busy",
    "message": "当前会话已有任务正在执行，请等待结束或先停止后再试"
  }
}
```

或 `code: "repo_write_busy"`，`message` 说明仓库正被其他任务写入。

> FastAPI 可用 `HTTPException(409, detail={...})`；前端解析 `detail.message` 或字符串兜底。

#### Cancel 200

```json
{
  "thread_id": "...",
  "ok": true,
  "status": "cancelling"
}
```

无 active：`status: "idle"`，`ok: true`（AC-8：明确无可取消，不报 500；可同时 `detail` 文案「当前没有执行中的任务」）。

### 6.3 SSE 事件（取消路径）

保持现有事件名，增加约定：

| 事件 | 约定 |
|---|---|
| `error` | `message`: **「已取消」**（A8，含断连） |
| `thread_done` | 元信息中 `status` 映射为前端可识别的取消/结束态 |
| `done` | 必须发送，结束流 |

可选（非必须）：`run_status` 事件 `{"status":"cancelled"}`——若不加，前端以 `error` 文案 + thread 状态为准。

### 6.4 前端状态映射

`_status_for_frontend` / UI：

| Store | 前端展示 |
|---|---|
| `cancelled` | 已取消（非 error 恐吓态；可用 `finished` + 文案或独立 `cancelled`） |
| 409 | 不进入 streaming；toast/错误条显示 message |

`ChatComposer` 已有「停止」→ `stopStream()`；保持。补充：AbortError 时若后端已推「已取消」，优先显示已取消而非空白。

---

## 7. 数据模型（Business Store）

### 7.1 状态枚举扩展

`runs.status` / `threads.latest_run_status` 增加：

- `cancelled`

无需新表。可选列（P0 建议加，便于排障）：

```text
runs.cancel_requested_at TEXT NULL
runs.finished_reason TEXT NULL  -- completed|failed|cancelled|disconnected
```

用 `ALTER TABLE` / 启动迁移兼容旧库。

### 7.2 不把锁状态只放 SQLite

SQLite 状态用于展示与崩溃调和；**互斥权威在进程内 Registry**（单机 P0）。避免「只改 Store 仍双 worker」的竞态。

---

## 8. Runtime / Streaming 改动要点

### 8.1 `dashboard_routes._post_streaming_response`

1. **先** `run_id = uuid4()`，classify，`try_begin_run`；失败 → 409。  
2. **再** `initialize_task_record`（避免拒绝请求也标 running）。  
3. `event_iter` 内：  
   - `asyncio.create_task` 轮询 `request.is_disconnected()`，断开则 `request_cancel`；  
   - `queue.get` 使用超时循环，便于穿插 disconnect 检查。  
4. worker `finally` 保证 `end_run`（亦可放 runtime finally，但 API 层需防 run_agent_task 未进入时的泄漏）。

### 8.2 `runtime.run_agent_task`

1. 接受可选 `run_id`（与 Registry 一致）或内部生成并登记（优先 API 传入）。  
2. 最终 task_kind 确定后 `downgrade_write` / `upgrade_to_write`。  
3. catch `AgentRunCancelled`：Store=`cancelled`；`record_event(..., title="已取消")`；向 `event_sink("error", {"message":"已取消"})`；**不**走成功记忆回写。  
4. `finally: registry.end_run(run_id)`。  
5. `delete_task`：先 `request_cancel` + 等待结束再删。

### 8.3 `streaming_runtime._consume_raw_event_stream`

在 `for event in stream:` 顶部：

```text
if registry.is_cancelled(run_id):
    raise AgentRunCancelled(...)
```

对 `AgentRunLimitTracker` 同等级：取消优先于继续消费。

### 8.4 工具/命令进行中（BR-C4）

P0 **不**强杀 subprocess；取消后不再调度下一工具/下一模型步。  
LocalShellBackend 可选后续：超时或 cancel 旗标中断——**本 Plan 不强制**，属增强。

### 8.5 非模型分支

`run_workspace_listing_task` / `run_pull_only_task`：同样经 Registry；pull 占写槽；循环或步骤边界检查取消。

---

## 9. 前端改动要点

| 文件 | 改动 |
|---|---|
| `ui/src/api/sse.js` | 409 时解析 `detail.message`/`detail` 抛出可读 Error |
| `ui/src/stores/agent.js` | AbortError：状态「已取消」；409：展示冲突文案；`refreshThreads` 识别 `cancelled` |
| `ui/src/components/*` | 状态点/文案支持已取消；停止按钮保持 |

不在前端做仓库锁。

---

## 10. 验证计划（对照 AC）

| AC | 验证方式 |
|---|---|
| AC-1 | 脚本/测试：同 thread 连续两次 `try_begin_run`，第二次 `thread_busy`；或双请求第二 409 |
| AC-2 | 第一次 `end_run` 后第二次 begin 成功 |
| AC-3 | 不同 `repo_key` 两个 write begin 皆成功 |
| AC-4 | 同 `repo_key` 两 write，第二 `repo_write_busy` |
| AC-5 | write active 时 read begin 成功；read active 时 write begin 成功 |
| AC-6 | begin 后 `request_cancel`，streaming mock 循环抛出 cancelled；Store=`cancelled` |
| AC-7 | cancel/`end_run` 后再 begin 成功 |
| AC-8 | 无 active 时 cancel → idle；不改已有终态 |
| AC-9 | 手工/文档确认：取消路径无 git reset / 关 PR 逻辑（代码审查） |
| AC-10 | 409 无 SSE streaming 长连接；前端不转圈 |
| AC-11 | 单测 disconnect 回调触发 `request_cancel`；或集成：abort fetch 后 Store 终态 cancelled |

新增脚本建议：`scripts/verify_run_control.py`（不调模型）：Registry 互斥 + cancel 旗标 + Store 状态。

回归：`scripts/verify_backend.py` 仍通过。

---

## 11. AC / BR 追溯矩阵

| Spec 条目 | Plan 落点 |
|---|---|
| BR-T1/T2/T3 | `try_begin_run` thread 槽 + 409 |
| BR-T4 / A7 | active 集合不含 `awaiting_approval` |
| BR-R1 | `repo_key=owner/repo` 规范化 |
| BR-R2/R4/R5/R6 | repo 写槽 + 409 |
| BR-R3 / A3 / AC-5 | `is_write=false` 不占写槽 |
| BR-C1–C6 / A5/A8 | cancel API + Event + Store cancelled + 文案「已取消」+ 无回滚 |
| BR-C7 / A6 / AC-11 | `is_disconnected` → `request_cancel` |
| BR-K1/K2 / A4 | `is_read_only_task`；sync 为写 |
| AC-9 | 取消路径禁止调用 reset/关 PR |
| 删除边界 | DELETE 前 cancel |
| Out of Scope | 不引入 Redis/Worker/沙箱/Langfuse |

---

## 12. 文件变更清单（预计）

| 文件 | 动作 |
|---|---|
| `agent/core/run_control.py` | **新增** Registry / 异常 / API |
| `agent/api/dashboard_routes.py` | 抢占、409、disconnect、cancel 路由、删除前取消 |
| `agent/core/runtime.py` | 登记/释放、取消收尾、delete 协调、kind 升降级写槽 |
| `agent/core/streaming_runtime.py` | 循环内取消检查 |
| `agent/store/sqlite_store.py` | `cancelled` + 可选列迁移；必要时查询 active |
| `agent/app.py` 或启动路径 | 可选 `reconcile_stale_runs` |
| `ui/src/api/sse.js` | 409 解析 |
| `ui/src/stores/agent.js` | 取消/冲突 UX |
| `scripts/verify_run_control.py` | **新增** 验证 |
| `README.md` | 简短说明取消与 409（可选） |

单任务实施时仍按 `tasks.md` 拆分为每次 ≤3 文件。

---

## 13. 风险与缓解

| 风险 | 缓解 |
|---|---|
| 取消后 subprocess 仍跑完改文件 | 接受 BR-C4；文档说明；后续可加命令中断 |
| preliminary kind 与最终 kind 不一致 | downgrade/upgrade 写槽协议 |
| 槽未 release 导致永久忙碌 | 全路径 finally + 启动 reconcile |
| 多 Worker 多进程 | 明确 P0 单进程；多进程需改 Constitution/后续 Plan |
| 前端 Abort 与后端竞态 | disconnect 与 cancel API 同旗标；幂等 end_run |

---

## 14. 实施顺序建议（供 Tasks 拆解）

1. `run_control.py` + 单测/verify（互斥与 cancel 旗标）  
2. Store 状态 `cancelled` + 映射  
3. Runtime/Streaming 接入取消与 finally release  
4. Dashboard 抢占、409、disconnect、cancel API、DELETE  
5. 前端 409 / 已取消 UX  
6. `verify_run_control.py` + 手工 AC 清单  
7. Validate：对照 spec AC 出验证报告  

---

## 15. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-05-13 | 首版 Plan：进程内 Registry、409 冲突、协作式取消、Store cancelled、前端 Abort 对接；覆盖 AC-1～AC-11 |
