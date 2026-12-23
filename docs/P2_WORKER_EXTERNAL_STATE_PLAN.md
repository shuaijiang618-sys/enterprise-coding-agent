# PLAN：Web/Worker 分离 + Redis 队列/事件/锁 + PostgreSQL 状态（高并发前提）

> 文档类型：SDD · 第 4 步 Plan  
> 功能代号：P2-Worker-External-State  
> 版本：v1.1.0  
> 更新日期：2026-12-13  
> 依据：`spec.md`（v1.0.0-clarified）、Clarify W1–W8、`constitution.md` §3 / §8、`AGENTS_副本2.md`、`docs/项目改进方向.md` §1  
> 状态：**设计已拍板** · 待 Tasks / Implement  
> 上一功能 Plan：`docs/P2_MIDDLEWARE_ASSEMBLY_PLAN.md`

### 审查摘要（≤30 分钟）

1. **默认 local**：进程内队列 + 单消费者线程 + SQLite；**external**：Redis + PG（Store/Checkpoint **分 database 名**）+ `python -m agent.worker`。  
2. **唯一编排** `accept_and_dispatch`：锁 → 落 Store →（长任务入队 / sync·inspect 短线程）→ SSE 只读 EventBus。  
3. **状态机**：长任务 `queued → running → completed|failed|cancelled`；未领取超时 / 租约过期 → `failed` + 固定 `finished_reason`；**不**自动重入队。  
4. **HTTP**：锁冲突 **409**（既有码）；入队失败 **503** `queue_unavailable`。  
5. **AC-1～11** 均落在 D1–D25 + §6 契约；无第二套业务入口。

### Plan 通过标准自检（复检后）

| 标准 | 结论 |
|---|---|
| Spec 每条 AC 有对应设计 | **通过**（§5） |
| 无待定 / 无双轨可选方案 | **通过**（v1.1 消除「或入口/或状态/或分 schema/可选收割」；见 §2） |
| 设计决策无矛盾 | **通过**（§3.0 状态机与 HTTP；时序与 D23 对齐为先 `queued`） |
| 30 分钟可审完 | **通过**（文首审查摘要 + D 表 + AC 映射；正文无开放选项） |
| 符合 Constitution | **通过**（分家、默认可本地、SSE 协议不改） |

---

## 0. 约束

1. 不改 `spec.md` 范围、AC、W1–W8。  
2. 服从 `constitution.md`：分层、状态分家、HITL、只读安全、可教学可本地。  
3. **唯一**实现路径：接入层只走编排；禁止路由内长期保留「直 `Thread(run_agent_task)`」与 Worker 双入口。  
4. 不纳入：轻/重分队列、限流大盘、按 `run_id` 整仓隔离、远程沙箱、改前端 SSE 事件名/形状。

---

## 1. 一句话方案

**Runtime 端口**（TaskQueue / EventBus / RunControl / Store / Checkpointer）按 `RUNTIME_MODE` 换适配器：默认 **local**；**external** = Redis（List 队列 + Stream 事件 + 锁/取消）+ PostgreSQL（Business Store 与 Checkpoint **两个 database**）+ 独立 Worker；SSE **只读 EventBus**，对外事件名不变。

---

## 2. 已拍板决策一览

| ID | 决策 |
|---|---|
| **D1** | `RUNTIME_MODE ∈ {local, external}`，**默认 `local`**。`external` 启动前必须具备 `REDIS_URL`、`STORE_DATABASE_URL`、`CHECKPOINT_DATABASE_URL`；缺任一 → **进程拒绝启动** |
| **D2** | 唯一编排入口：`agent/core/execution/orchestrator.py`::`accept_and_dispatch(...)`；`dashboard_routes` 不得再直接起执行线程跑 `run_agent_task` |
| **D3** | `task_kind ∈ {sync, inspect}`：**不入队**；在接入进程用**一条短生命周期线程**执行并经 EventBus 推送（保持 SSE 形态）。其余长任务：**必须入队** |
| **D4** | 队列 API：`enqueue` / `claim` / `ack` / `fail`。local=`InProcessTaskQueue`。external=Redis List 主队列 `agent:jobs` + processing 列表 `agent:jobs:processing`；领取原语固定为 **`BRPOPLPUSH`**（主→processing） |
| **D5** | 同 `run_id`：**claim 成功后** `SET claim:{run_id} NX`（local 等价内存）；失败则对消息 **`ack` 为重复**并返回，**禁止**第二执行者跑 Agent |
| **D6** | EventBus：`publish(run_id, event)` / `subscribe(run_id, last_id)`。local=进程内总线。external=Redis Stream 键 **`agent:events:{run_id}`**（`XADD` / `XREAD`） |
| **D7** | SSE 对外事件名与现 Dashboard **完全兼容**（含 `text_delta`、`done`、取消终态等）；只换 EventBus 来源 |
| **D8** | Business Store：保持现有方法面。local=`LocalSqliteStore`。external=`PostgresStore`（同名能力） |
| **D9** | Checkpoint：local=`SqliteSaver`；external=LangGraph **Postgres** saver。`STORE_DATABASE_URL` 与 `CHECKPOINT_DATABASE_URL` 的 **database 名必须不同**（可同主机）。**禁止**仅用同一 database 不同 schema 充数 |
| **D10** | Repo Memory（LangGraph Store）：**本 MVP 固定 SQLite**，不迁 PG |
| **D11** | RunControl：`try_begin_run` / `end_run` / `request_cancel` / `is_cancelled` / …。local=现有 `RunRegistry`。external=Redis：`lock:thread:{id}`、`lock:repo-write:{key}`、`cancel:{run_id}`，TTL+心跳。冲突响应：**HTTP 409**，body 码 `thread_busy` / `repo_write_busy`（与 P0 一致） |
| **D12** | Worker 入口**唯一**：`python -m agent.worker` → `agent/worker/__main__.py`。循环：`claim → 若已取消则终态 cancelled 且不调用 Agent → 否则 run_agent_task → 终态 → ack`。local：**API 进程内恰好一条**消费者线程；external：**独立进程**，API **不**启 Agent 消费者 |
| **D13** | 心跳 **30s**；claim/锁 TTL **90s**。收割到过期 → Store **`failed`**，`finished_reason=lease_expired`；**不**重新入队 |
| **D14** | `queued` 且超过 **120s** 无 claim 心跳 → Store **`failed`**，`finished_reason=unclaimed_timeout`；**不**使用独立 `expired` 状态值（避免前端多状态） |
| **D15** | 取消：写 `cancel:{run_id}`；执行中协作停止 → **`cancelled`**。队列中未跑：claim 后见取消 → **`cancelled`**，**不调用** `run_agent_task` 主体 |
| **D16** | `enqueue` 失败：将已建 run 标 **`failed`**（`finished_reason=enqueue_failed`）、`end_run` 释放锁，API 返回 **HTTP 503**，JSON `code=queue_unavailable`；**禁止**留下无人消费的活跃态 |
| **D17** | 单条 EventBus 写失败：日志，**不中断** Agent 主循环。终态写 Store 失败：日志 + 不得向用户伪造成功（SSE 发错误类结束） |
| **D18** | `settings`：`RUNTIME_MODE`、`REDIS_URL`、`STORE_DATABASE_URL`、`CHECKPOINT_DATABASE_URL`、`WORKER_CLAIM_TTL_SEC=90`、`WORKER_HEARTBEAT_SEC=30`、`JOB_UNCLAIMED_TIMEOUT_SEC=120` |
| **D19** | **唯一工厂** `agent/core/execution/wiring.py`::`build_runtime()`；**不**另建 `store/factory.py`。`graph.get_store` / `get_checkpointer` / RunControl 只从 wiring 取 |
| **D20** | 门禁契约：`scripts/verify_worker_runtime.py`（替身）。真 Redis/PG 冒烟**不**作为 AC-11 门禁 |
| **D21** | Job 载荷**仅** JSON：`run_id`、`thread_id`、`task_kind`、`repo_key`、`is_write`。用户正文与运行细节在入队前已写入 Store/Checkpoint；Worker **只按 id 加载** |
| **D22** | 启动：local = 消费者线程 + 启动时 `reconcile_stale_runs` 一次。external = API **仅**启动时调和一次；**周期收割只在 Worker**；API **不**启 job 消费者 |
| **D23** | Run **status** 枚举（Store）：`queued` \| `running` \| `completed` \| `failed` \| `cancelled`（保留既有 `pushed`/`pr_created` 若编码路径仍写入，本 P2 不新增值）。长任务受理成功后为 **`queued`**；Worker/短路径开始执行时改为 **`running`**；成功终态 **`completed`**（与现网一致，不用 `succeeded`） |
| **D24** | 受理顺序（长任务）：①`try_begin_run` ②Store 建 run=`queued` ③`enqueue` ④返回 SSE 订阅。任一步失败按 D16/D11 回滚 |
| **D25** | 依赖：`pyproject.toml` → `[project.optional-dependencies] external = ["redis", "psycopg[binary]"]`（及 PostgresSaver 所需传递依赖）。`RUNTIME_MODE=external` 且缺包 → 启动失败并提示安装 `.[external]` |

---

## 3. 设计

### 3.0 一致性（防矛盾）

| 主题 | 唯一约定 |
|---|---|
| 模式 | D1；默认 local |
| 执行入口 | 仅编排 + 队列消费者 / 短路径线程（D2/D3/D12） |
| 双跑 | D5 禁止 |
| 崩溃/未领 | D13/D14 → `failed` + 固定 reason；不重入队 |
| 成功终态 | `completed`（D23） |
| 取消终态 | `cancelled`（D15） |
| 锁冲突 | HTTP **409**（D11） |
| 队列失败 | HTTP **503** + 回滚（D16） |
| 分家 | 两 database 名（D9）；Memory 仍 SQLite（D10） |
| Worker 入口 | 仅 `python -m agent.worker`（D12） |
| Store 装配 | 仅 wiring（D19） |
| 收割 | 周期只在 Worker；API 仅启动一次（D22） |

#### 状态机 × HTTP

```text
[accept long]
  try_begin_run --冲突--> HTTP 409
  insert queued --> enqueue --失败--> failed(enqueue_failed), end_run, HTTP 503
                  \-成功--> SSE 200 + EventBus
  Worker claim --> running --> completed | failed | cancelled

[unclaimed >120s] --> failed(unclaimed_timeout)
[lease expired]   --> failed(lease_expired)
[cancel]          --> cancelled
```

### 3.1 模块

| 路径 | 职责 |
|---|---|
| `agent/core/settings.py` | D18 |
| `agent/core/execution/ports.py` | Protocol |
| `agent/core/execution/wiring.py` | `build_runtime()`（含 Store/Checkpointer 选择） |
| `agent/core/execution/orchestrator.py` | `accept_and_dispatch`（D24） |
| `agent/core/execution/local_queue.py` | 进程内队列 + 消费者 |
| `agent/core/execution/local_events.py` | 进程内 EventBus |
| `agent/core/execution/redis_queue.py` | BRPOPLPUSH 队列 |
| `agent/core/execution/redis_events.py` | Stream |
| `agent/core/execution/redis_run_control.py` | Redis 锁/取消 |
| `agent/core/run_control.py` | local 实现 = 现有 `RunRegistry`（实现同一端口） |
| `agent/store/postgres_store.py` | PG Business Store |
| `agent/core/persistence.py` | SqliteSaver + Postgres checkpointer |
| `agent/core/runtime.py` / `streaming_runtime.py` | 注入 EventBus；sink→publish |
| `agent/api/dashboard_routes.py` | 调编排；SSE←EventBus |
| `agent/worker/__main__.py` | external 消费者 + 周期收割 |
| `agent/app.py` | D22 启动行为 |
| `scripts/verify_worker_runtime.py` | §6 |
| `pyproject.toml` | D25 |

### 3.2 时序（external · 长任务）

```text
Client          API              Redis           PG              Worker
  |--stream-msg-->|                |              |                 |
  |               |--lock--------->|              |                 |
  |               |--insert queued-------------->|                 |
  |               |--enqueue------>|              |                 |
  |<--SSE 200-----|                |              |                 |
  |               |--XREAD---------|              |                 |
  |               |                |<-BRPOPLPUSH--|                 |
  |               |                |              |<-set running----|
  |               |                |<-XADD--------|<--agent---------|
  |<--deltas------|<--XREAD--------|              |                 |
  |               |                |              |<-completed------|
  |<--done--------|                |              |                 |
```

### 3.3 local

同编排；适配器换内存队列 + SQLite；消费者线程在 API 进程（D12/D22）。

### 3.4 SSE

1. 既有 stream 路由；`EventBus.subscribe(run_id, last_id)`。  
2. 实时权威 = EventBus；Store `run_events` 仍可作步骤补齐。

### 3.5 依赖

见 D25；契约测试只用假适配器，不强制装 Redis/PG。

---

## 4. 文件变更清单

| 动作 | 文件 |
|---|---|
| 新 | `execution/ports.py`、`wiring.py`、`orchestrator.py`、`local_queue.py`、`local_events.py`、`redis_queue.py`、`redis_events.py`、`redis_run_control.py`、`postgres_store.py`、`agent/worker/__main__.py`、`verify_worker_runtime.py` |
| 改 | `settings.py`、`persistence.py`、`graph.py`、`run_control.py`、`runtime.py`、`streaming_runtime.py`、`dashboard_routes.py`、`app.py`、`pyproject.toml` |
| 不改 | 前端事件协议；意图/中间件业务含义；Repo Memory 键模型 |

---

## 5. AC → 设计映射

| AC | 落点 |
|---|---|
| **AC-1** 受理/执行分离 | D2、D4、D12、D23/D24（先 queued；Worker→running→终态） |
| **AC-2** 同 run 不双跑 | D4、D5 |
| **AC-3** 跨实例查状态 | D8 PG Store |
| **AC-4** 跨实例续看 | D6、D7 |
| **AC-5** 取消达执行者 | D11、D15 |
| **AC-6** 同会话互斥 | D11 409 `thread_busy` |
| **AC-7** 同仓写互斥 | D11 409 `repo_write_busy` |
| **AC-8** 本地退化 | D1、D12 local、SQLite |
| **AC-9** Checkpoint≠Store | D9、D10、D19 |
| **AC-10** 协议兼容 | D7、D23 沿用 `completed` |
| **AC-11** 契约 | D20、§6 |

---

## 6. 验证设计

`scripts/verify_worker_runtime.py`：

1. 受理返回后 Agent 仅由 consumer 调用。  
2. 双 consumer 争 claim → 仅一成功。  
3. 共享 Store：一写一读状态一致。  
4. 第二订阅者收到 EventBus 事件。  
5. 取消后 **不调用** Agent 主体，终态 `cancelled`。  
6. `local` 无 Redis/PG URL 可 enqueue+consume。  
7. store 与 checkpointer 非同一 URL/对象。  
8. `sync`/`inspect` 不调用 `enqueue`。  
9. 入队失败路径：run 为 `failed` + reason `enqueue_failed`（可用 fake queue 抛错）。

---

## 7. 风险

| 风险 | 处置 |
|---|---|
| PG DDL 与 SQLite 漂移 | PostgresStore 对齐方法面；Tasks 列迁移 |
| SSE 回归 | D7 事件名冻结；先换 sink 再拆直跑 Thread |
| 租约误杀 | 30s/90s 可调 settings，语义不变 |
| optional 依赖未装 | D25 启动失败明文提示 |

---

## 8. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 D1–D22；AC 映射 |
| v1.1.0 | 2026-12-13 | **质检**：消双轨（Worker 入口、expired/failed、分 schema、factory 归属、收割归属、短路径、依赖、取消是否调 Agent）；锁定状态机/HTTP；时序改为 queued；补 D23–D25；审查摘要 |
