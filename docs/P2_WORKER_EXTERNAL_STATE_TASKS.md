# TASKS：Web/Worker 分离 + Redis/PostgreSQL 外置（高并发前提）

> 文档类型：SDD · 第 5 步 Tasks  
> 功能代号：P2-Worker-External-State  
> 版本：v1.0.1  
> 更新日期：2026-12-13  
> 依据：`plan.md` v1.1.0、`spec.md` v1.0.0-clarified、`constitution.md`  
> 状态：Implement 已完成（T1–T19 验证通过）  
> 上一功能 Tasks：`docs/P2_MIDDLEWARE_ASSEMBLY_TASKS.md`

---

## 0. 执行红线

1. 只实现 `plan.md` v1.1.0（D1–D25）；禁止轻/重分队列、限流大盘、沙箱、改前端 SSE 事件名。  
2. **单任务修改文件数 ≤ 3**。  
3. 依赖为 **DAG**，无环。  
4. 未要求则不擅自 commit。  
5. 有歧义先问，严禁猜测。  
6. 默认 `RUNTIME_MODE=local`；契约以替身为门禁（D20）。

### 0.1 三项质检结论（v1.0.1）

| 检查项 | 结论 | 说明 |
|---|---|---|
| 每项含计划依据、依赖任务、文件范围、完成标准、验证命令 | **通过** | T1–T19 字段已统一为「文件范围」；另含任务名称/实施内容/禁止扩展 |
| 依赖有向无环 | **通过** | 拓扑序 T1→…→T19；T17 补依赖 T15 后仍无环 |
| 技术方案可追溯 spec/plan | **通过** | 技术选型仅引用 `plan.md` D1–D25/§6；行为对齐 `spec.md` AC（见 §2）；已消 T2/T13/T14「或」双轨 |

### 0.2 任务总览（DAG）

```text
T1 ──► T10 ──┐
T2 ──► T4/T5/T6/T7 ──┐
T3 ──► T5,T6 ─────────┼──► T11 wiring ──┬──► T12 graph
T8 ──► T9 ────────────┘                 ├──► T13 orchestrator ──► T16 dashboard ──┐
                                        ├──► T14 stream ──► T15 runtime ──► T17 worker ──► T18 app ──► T19 verify
                                        └───────────────────────────────（T16 亦依赖 T14；T19 依赖 T11/T13/T16/T17/T18）
```

| ID | 任务名称 | 文件数 | 依赖 |
|---|---|---|---|
| T1 | settings 运行时外置配置 | 1 | — |
| T2 | execution 端口 Protocol | 2 | — |
| T3 | pyproject external 可选依赖 | 1 | — |
| T4 | local 队列与事件总线 | 2 | T2 |
| T5 | Redis 队列与 Stream 事件 | 2 | T2, T3 |
| T6 | Redis RunControl | 1 | T2, T3 |
| T7 | local RunControl 对齐端口 | 1 | T2 |
| T8 | SQLite Store 支持 queued 与收割规则 | 1 | — |
| T9 | Postgres Business Store | 1 | T8 |
| T10 | Checkpoint 工厂支持 Postgres | 1 | T1 |
| T11 | build_runtime 装配 | 1 | T1, T2, T4, T5, T6, T7, T8, T9, T10 |
| T12 | graph 改为从 wiring 取 Store/Checkpointer | 1 | T11 |
| T13 | accept_and_dispatch 编排 | 1 | T11 |
| T14 | streaming sink 改 EventBus | 1 | T11 |
| T15 | runtime 消费侧接 EventBus/RunControl | 1 | T11, T14 |
| T16 | dashboard 改走编排与 EventBus SSE | 1 | T13, T14 |
| T17 | Worker 进程入口与周期收割 | 2 | T11, T15 |
| T18 | app 启动按 MODE 启停消费者 | 1 | T11, T17 |
| T19 | verify_worker_runtime 契约 | 1 | T11, T13, T16, T17, T18 |

---

## 1. 任务明细

### T1

**任务名称：** settings 运行时外置配置  

**计划依据：** `plan.md` D1、D18  

**依赖任务：** 无  

**文件范围：**  
- `agent/core/settings.py`  

**实施内容：**  
1. 新增并导出：`RUNTIME_MODE`（默认 `"local"`，仅允许 `local`/`external`，非法回退 `local`）、`REDIS_URL`、`STORE_DATABASE_URL`、`CHECKPOINT_DATABASE_URL`（缺省空字符串）、`WORKER_CLAIM_TTL_SEC=90`、`WORKER_HEARTBEAT_SEC=30`、`JOB_UNCLAIMED_TIMEOUT_SEC=120`（正整数解析，非法回退默认）。  

**完成标准：**  
- 默认 `RUNTIME_MODE=="local"`；三 TTL 默认分别为 90/30/120。  

**验证命令：**  
```bash
python3 -c "from agent.core.settings import RUNTIME_MODE,WORKER_CLAIM_TTL_SEC,WORKER_HEARTBEAT_SEC,JOB_UNCLAIMED_TIMEOUT_SEC; assert RUNTIME_MODE=='local'; assert (WORKER_CLAIM_TTL_SEC,WORKER_HEARTBEAT_SEC,JOB_UNCLAIMED_TIMEOUT_SEC)==(90,30,120); print('T1 ok')"
```

**禁止扩展范围：** 不改意图/Langfuse/中间件限额等既有常量语义；不在本任务做启动校验。  

---

### T2

**任务名称：** execution 端口 Protocol  

**计划依据：** `plan.md` D4、D5、D6、D11、D19、§3.1  

**依赖任务：** 无（可与 T1 并行）  

**文件范围：**  
- `agent/core/execution/__init__.py`（新建）  
- `agent/core/execution/ports.py`（新建）  

**实施内容：**  
1. 用 `typing.Protocol` 定义：`TaskQueue`（`enqueue`/`claim`/`ack`/`fail`）、`EventBus`（`publish`/`subscribe`）、`RunControlPort`（至少 `try_begin_run`/`end_run`/`request_cancel`/`is_cancelled`，签名与现 `RunRegistry` 对齐）。  
2. 用 `@dataclass(frozen=True)` 定义 `JobPayload`：字段仅 `run_id, thread_id, task_kind, repo_key, is_write`（D21）。  
3. `__init__.py` 导出上述符号（本任务不导出 wiring）。  

**完成标准：**  
- 可 import `TaskQueue`、`EventBus`、`RunControlPort`、`JobPayload`。  

**验证命令：**  
```bash
python3 -c "from agent.core.execution.ports import TaskQueue, EventBus, RunControlPort, JobPayload; print('T2 ok')"
```

**禁止扩展范围：** 不实现 Redis/local 适配器；不写 orchestrator。  

---

### T3

**任务名称：** pyproject external 可选依赖  

**计划依据：** `plan.md` D25  

**依赖任务：** 无  

**文件范围：**  
- `pyproject.toml`  

**实施内容：**  
1. 增加 `[project.optional-dependencies] external = ["redis", "psycopg[binary]"]`（若需与 LangGraph PostgresSaver 对齐的额外包名，仅加 Plan 已点名的传递所需项，不加无关库）。  

**完成标准：**  
- `pyproject.toml` 中存在名为 `external` 的 optional-dependencies，且含 `redis` 与 `psycopg`。  

**验证命令：**  
```bash
python3 -c "import pathlib,re; t=pathlib.Path('pyproject.toml').read_text(); assert 'external' in t and 'redis' in t and 'psycopg' in t; print('T3 ok')"
```

**禁止扩展范围：** 不改项目其它依赖版本策略；不安装/不强制把 redis 写入主 dependencies。  

---

### T4

**任务名称：** local 队列与事件总线  

**计划依据：** `plan.md` D4、D5、D6、D12（local 消费者能力可先具备队列 API）  

**依赖任务：** T2  

**文件范围：**  
- `agent/core/execution/local_queue.py`（新建）  
- `agent/core/execution/local_events.py`（新建）  

**实施内容：**  
1. `InProcessTaskQueue`：内存队列；实现 `enqueue`/`claim`/`ack`/`fail`；另提供 `try_acquire_run(run_id) -> bool`（D5：首次 True，同 run 再取 False；`claim` 成功路径须先拿到 acquire）。  
2. `InProcessEventBus`：按 `run_id` fanout；`publish`；`subscribe(run_id, last_id)` 返回可迭代事件（`last_id='0'` 表示从头）。  

**完成标准：**  
- `enqueue` 后 `claim` 得到该 `run_id`；队列空时 `claim` 返回 `None`。  
- 对同一 `run_id`：`try_acquire_run(run_id)` 首次 `True`、第二次 `False`。  
- `publish` 后，`subscribe(run_id, last_id='0')` 至少读到 1 条事件。  

**验证命令：**  
```bash
python3 -c "
from agent.core.execution.local_queue import InProcessTaskQueue
from agent.core.execution.local_events import InProcessEventBus
from agent.core.execution.ports import JobPayload
q=InProcessTaskQueue(); b=InProcessEventBus()
job=JobPayload(run_id='r1',thread_id='t1',task_kind='coding',repo_key='o/r',is_write=True)
q.enqueue(job)
j1=q.claim(timeout=0.5)
rid=j1['run_id'] if isinstance(j1, dict) else j1.run_id
assert rid=='r1'
assert q.claim(timeout=0.05) is None
# claim 已 acquire r1 → 再 try 必须 False；另测干净 run_id 的互斥
assert q.try_acquire_run('r1') is False
assert q.try_acquire_run('r2') is True
assert q.try_acquire_run('r2') is False
b.publish('r1', {'event':'text_delta','text':'x'})
got=list(b.subscribe('r1', last_id='0'))
assert len(got)>=1
print('T4 ok')
"
```

**禁止扩展范围：** 不写 Redis 实现；不接 dashboard。  

---

### T5

**任务名称：** Redis 队列与 Stream 事件  

**计划依据：** `plan.md` D4、D5、D6  

**依赖任务：** T2, T3  

**文件范围：**  
- `agent/core/execution/redis_queue.py`（新建）  
- `agent/core/execution/redis_events.py`（新建）  

**实施内容：**  
1. `RedisTaskQueue`：键 `agent:jobs` / `agent:jobs:processing`；领取用 **`BRPOPLPUSH`**；claim 后 `SET claim:{run_id} NX`；重复则 ack。  
2. `RedisEventBus`：Stream `agent:events:{run_id}`，`XADD`/`XREAD`。  
3. 无 Redis 客户端时：**类可定义**；连接失败错误明确（本任务不强制联机测）。  

**完成标准：**  
- 模块可 import；类名存在；源码含 `BRPOPLPUSH` 或等价调用名与 `agent:events:`。  

**验证命令：**  
```bash
python3 -c "
import inspect, agent.core.execution.redis_queue as rq, agent.core.execution.redis_events as re
assert hasattr(rq,'RedisTaskQueue') and hasattr(re,'RedisEventBus')
src=inspect.getsource(rq)+inspect.getsource(re)
assert 'BRPOPLPUSH' in src.upper() or 'brpoplpush' in src
assert 'agent:events:' in src
print('T5 ok')
"
```

**禁止扩展范围：** 不写 RunControl；不改 wiring；不做真 Redis 联调门禁。  

---

### T6

**任务名称：** Redis RunControl  

**计划依据：** `plan.md` D11、D13、D15  

**依赖任务：** T2, T3  

**文件范围：**  
- `agent/core/execution/redis_run_control.py`（新建）  

**实施内容：**  
1. 实现 `RedisRunControl`：`lock:thread:{id}`、`lock:repo-write:{key}`、`cancel:{run_id}`；TTL 用 settings 中 claim TTL；提供续约/心跳接口供 Worker 调用。  
2. 冲突语义与 `RunRegistry.try_begin_run` 一致（返回可映射到 409 的结果）。  

**完成标准：**  
- 可 import `RedisRunControl`；源码含上述键前缀。  

**验证命令：**  
```bash
python3 -c "
import inspect
from agent.core.execution.redis_run_control import RedisRunControl
s=inspect.getsource(RedisRunControl)
assert 'lock:thread:' in s and 'lock:repo-write:' in s and 'cancel:' in s
print('T6 ok')
"
```

**禁止扩展范围：** 不改 `dashboard_routes`；不改 local `RunRegistry` 行为（留给 T7）。  

---

### T7

**任务名称：** local RunControl 对齐端口  

**计划依据：** `plan.md` D11、D19；§3.1  

**依赖任务：** T2  

**文件范围：**  
- `agent/core/run_control.py`  

**实施内容：**  
1. 确认/微调 `RunRegistry`，使其可作为 `RunControlPort` 的 local 实现（方法名与端口一致；若缺方法则补齐薄封装，**不改变** P0 互斥/取消语义）。  

**完成标准：**  
- `RunRegistry` 仍可通过既有 `verify_run_control` 或等价断言；且满足端口所需方法。  

**验证命令：**  
```bash
python3 -c "from agent.core.run_control import RunRegistry; r=RunRegistry(); assert all(hasattr(r,m) for m in ('try_begin_run','end_run','request_cancel','is_cancelled')); print('T7 ok')"
```

**禁止扩展范围：** 不引入 Redis；不改锁冲突业务码含义。  

---

### T8

**任务名称：** SQLite Store 支持 queued 与收割规则  

**计划依据：** `plan.md` D13、D14、D16、D23  

**依赖任务：** 无（可与 T1–T7 并行）  

**文件范围：**  
- `agent/store/sqlite_store.py`  

**实施内容：**  
1. 允许/明确支持 run status=`queued`。  
2. **扩展**既有 `reconcile_stale_runs`：`queued` 超过 `JOB_UNCLAIMED_TIMEOUT_SEC` → `failed` + `finished_reason=unclaimed_timeout`；租约过期路径 → `failed` + `finished_reason=lease_expired`（无租约列则经 `finished_reason` 写入点落库，字符串与 D13/D14 **完全一致**）。  
3. 入队失败回滚所需：支持将 run 标为 `failed` + `finished_reason=enqueue_failed`。  

**完成标准：**  
- 源码或行为可写入上述三种 `finished_reason`；`queued` 可作为 status。  

**验证命令：**  
```bash
python3 -c "
import inspect, agent.store.sqlite_store as m
s=inspect.getsource(m)
assert 'unclaimed_timeout' in s and 'lease_expired' in s and 'enqueue_failed' in s
print('T8 ok')
"
```

**禁止扩展范围：** 不建 Postgres Store（T9）；不改 API 路由。  

---

### T9

**任务名称：** Postgres Business Store  

**计划依据：** `plan.md` D8、D9、D23  

**依赖任务：** T8  

**文件范围：**  
- `agent/store/postgres_store.py`（新建）  

**实施内容：**  
1. 实现与 `LocalSqliteStore` **同名关键业务方法面**（threads/runs/run_events/reconcile 等本 P2 编排所需子集至少齐全）。  
2. 收割 reason 字符串与 T8/D13/D14/D16 **一致**。  
3. 无 PG 时类可定义；连接用 `STORE_DATABASE_URL`。  

**完成标准：**  
- 可 import；关键方法名与 sqlite 侧编排所需对齐（至少含 `record_run`、`reconcile_stale_runs`、读 latest run）。  

**验证命令：**  
```bash
python3 -c "
from agent.store.postgres_store import PostgresStore
assert all(hasattr(PostgresStore,m) for m in ('record_run','reconcile_stale_runs'))
print('T9 ok')
"
```

**禁止扩展范围：** 不迁 Repo Memory；不合并 Checkpoint 到同一 database。  

---

### T10

**任务名称：** Checkpoint 工厂支持 Postgres  

**计划依据：** `plan.md` D9、D10  

**依赖任务：** T1  

**文件范围：**  
- `agent/core/persistence.py`  

**实施内容：**  
1. 保留 `SqliteSaver` 路径。  
2. **扩展**既有 `make_checkpointer`：在 external/`CHECKPOINT_DATABASE_URL` 非空时创建 LangGraph Postgres checkpointer；local 仍 SqliteSaver。  
3. **不**改 LangGraph Store（`/memories`）仍 SQLite（D10）。  

**完成标准：**  
- local 仍能 `make_checkpointer` 出 Sqlite；external 工厂分支存在且使用独立 URL 参数。  

**验证命令：**  
```bash
python3 -c "
import inspect, agent.core.persistence as p
s=inspect.getsource(p)
assert 'SqliteSaver' in s
assert 'CHECKPOINT' in s.upper() or 'postgres' in s.lower() or 'Postgres' in s
print('T10 ok')
"
```

**禁止扩展范围：** 不改 Business Store；不把 memories 迁 PG。  

---

### T11

**任务名称：** build_runtime 装配  

**计划依据：** `plan.md` D1、D19、D22、D25  

**依赖任务：** T1, T2, T4, T5, T6, T7, T8, T9, T10  

**文件范围：**  
- `agent/core/execution/wiring.py`（新建）  

**实施内容：**  
1. `build_runtime()`：按 `RUNTIME_MODE` 组装 Queue/EventBus/RunControl/Store/Checkpointer。  
2. `external`：校验三 URL 非空；校验 database 名不同（D9）；缺依赖包 → 明确错误（D25）。  
3. `local`：不要求 Redis/PG URL；Store=Sqlite；RunControl=`RunRegistry`；Queue/Event=InProcess。  
4. 返回可用的结构化 runtime 对象（命名自洽即可）。  

**完成标准：**  
- `RUNTIME_MODE=local` 时 `build_runtime()` 成功；store 与 checkpointer 标识不同。  

**验证命令：**  
```bash
python3 -c "
from agent.core.execution.wiring import build_runtime
rt=build_runtime()
assert rt.store is not None and rt.checkpointer is not None
print('T11 ok')
"
```

**禁止扩展范围：** 不改 dashboard；不启线程（留给 T18）。  

---

### T12

**任务名称：** graph 改为从 wiring 取 Store/Checkpointer  

**计划依据：** `plan.md` D19  

**依赖任务：** T11  

**文件范围：**  
- `agent/core/graph.py`  

**实施内容：**  
1. `get_store` / `get_checkpointer`（及如有）改为经 `build_runtime()`/wiring 单例获取，禁止旁路 new 与 MODE 不一致的 Store。  
2. Repo Memory / langgraph_store 路径保持 SQLite（D10）。  

**完成标准：**  
- `get_store()` 在 local 下仍可用；实现引用 wiring。  

**验证命令：**  
```bash
python3 -c "
import inspect, agent.core.graph as g
assert 'wiring' in inspect.getsource(g) or 'build_runtime' in inspect.getsource(g)
from agent.core.graph import get_store; get_store(); print('T12 ok')
"
```

**禁止扩展范围：** 不改 Agent 工厂业务；不改前端。  

---

### T13

**任务名称：** accept_and_dispatch 编排  

**计划依据：** `plan.md` D2、D3、D16、D21、D23、D24  

**依赖任务：** T11  

**文件范围：**  
- `agent/core/execution/orchestrator.py`（新建）  

**实施内容：**  
1. 实现 `accept_and_dispatch(...)`：①`try_begin_run` ②长任务 `record_run(... queued)` ③`enqueue(JobPayload)` ④返回 `run_id` 供 SSE。  
2. `sync`/`inspect`：**不** `enqueue`；返回结构须含 `short_path=True`（由 **T16** 在接入进程起短生命周期线程执行）；**不得**对长任务直跑 Agent。  
3. `enqueue` 失败：`failed`+`enqueue_failed`、`end_run`，抛出可映射 **503** `queue_unavailable` 的错误类型（专用异常类，如 `QueueUnavailableError`）。  

**完成标准：**  
- 可 import；源码含 `queued`、`enqueue_failed`、`queue_unavailable`；对非 sync/inspect 调用 `enqueue`。  

**验证命令：**  
```bash
python3 -c "
import inspect
from agent.core.execution.orchestrator import accept_and_dispatch
s=inspect.getsource(accept_and_dispatch)
assert 'queued' in s and 'enqueue' in s
print('T13 ok')
"
```

**禁止扩展范围：** 不改 `dashboard_routes`（T16）；不实现 Redis 细节。  

---

### T14

**任务名称：** streaming sink 改 EventBus  

**计划依据：** `plan.md` D6、D7、D17  

**依赖任务：** T11  

**文件范围：**  
- `agent/core/streaming_runtime.py`  

**实施内容：**  
1. 将原进程内 Queue sink **替换为** `EventBus.publish`（不得再把进程内 Queue 当作生产唯一事件源）；**对外事件名不变**。  
2. 单条 publish 失败：日志，不中断主循环（D17）。  

**完成标准：**  
- 源码出现 EventBus/`publish` 使用点；既有事件名字符串（如 `text_delta`）仍存在。  

**验证命令：**  
```bash
python3 -c "
from pathlib import Path
src=Path('agent/core/streaming_runtime.py').read_text()
assert 'text_delta' in src and ('EventBus' in src or 'publish' in src or 'event_bus' in src)
print('T14 ok')
"
```

**禁止扩展范围：** 不改前端协议；不改意图逻辑。  

---

### T15

**任务名称：** runtime 消费侧接 EventBus/RunControl  

**计划依据：** `plan.md` D12、D15、D17、D23  

**依赖任务：** T11, T14  

**文件范围：**  
- `agent/core/runtime.py`  

**实施内容：**  
1. `run_agent_task`（及必要辅助）从 wiring/参数取得 EventBus、RunControl；开始执行时将 run 标为 **`running`**。  
2. 协作取消仍走 RunControl；终态 `completed`/`failed`/`cancelled` 与现网一致。  
3. 不在此文件实现队列 claim 循环（属 Worker/local consumer）。  

**完成标准：**  
- 源码含向 `running` 过渡；取消路径仍存在。  

**验证命令：**  
```bash
python3 -c "
from pathlib import Path
s=Path('agent/core/runtime.py').read_text()
assert 'running' in s and ('cancel' in s.lower() or 'cancelled' in s)
print('T15 ok')
"
```

**禁止扩展范围：** 不改 dashboard；不改中间件装配。  

---

### T16

**任务名称：** dashboard 改走编排与 EventBus SSE  

**计划依据：** `plan.md` D2、D7、D11、D16  

**依赖任务：** T13, T14  

**文件范围：**  
- `agent/api/dashboard_routes.py`  

**实施内容：**  
1. stream-message 路径改为调用 `accept_and_dispatch`；**删除**路由内直接 `Thread(run_agent_task)` 长任务直跑。  
2. SSE 从 EventBus 订阅推送；锁冲突保持 **409**；入队失败映射 **503** `queue_unavailable`。  
3. 取消 API 仍 `request_cancel`（经 RunControl）。  

**完成标准：**  
- 源码含 `accept_and_dispatch`；不再出现对长任务的路由内 `run_agent_task` 直绑 Thread 作为主路径（允许短路径/注释说明）。  

**验证命令：**  
```bash
python3 -c "
from pathlib import Path
s=Path('agent/api/dashboard_routes.py').read_text()
assert 'accept_and_dispatch' in s
assert 'queue_unavailable' in s or '503' in s
print('T16 ok')
"
```

**禁止扩展范围：** 不改前端；不改 Worker 文件。  

---

### T17

**任务名称：** Worker 进程入口与周期收割  

**计划依据：** `plan.md` D12、D13、D14、D15、D22  

**依赖任务：** T11, T15  

**文件范围：**  
- `agent/worker/__init__.py`（新建）  
- `agent/worker/__main__.py`（新建）  

**实施内容：**  
1. `python -m agent.worker` 可启动：循环 `claim → 若取消则 cancelled 且不调用 Agent → 否则 run_agent_task → ack`；心跳续约。  
2. **周期收割**（unclaimed/lease）在本进程执行。  

**完成标准：**  
- 模块可加载；`__main__` 源码含 `claim` 与 `run_agent_task`。  

**验证命令：**  
```bash
python3 -c "
import importlib, inspect
m=importlib.import_module('agent.worker.__main__')
s=inspect.getsource(m)
assert 'claim' in s.lower() and 'run_agent_task' in s
print('T17 ok')
"
```

**禁止扩展范围：** 不在 API 进程强制启 Worker；不做分队列。  

---

### T18

**任务名称：** app 启动按 MODE 启停消费者  

**计划依据：** `plan.md` D22  

**依赖任务：** T11, T17  

**文件范围：**  
- `agent/app.py`  

**实施内容：**  
1. `local`：启动**恰好一条**进程内队列消费者线程 + 启动时 `reconcile_stale_runs` 一次。  
2. `external`：启动时调和一次；**不**启 job 消费者；周期收割不在 API 侧跑。  

**完成标准：**  
- 源码按 `RUNTIME_MODE` 分支；local 有消费者启动逻辑。  

**验证命令：**  
```bash
python3 -c "
from pathlib import Path
s=Path('agent/app.py').read_text()
assert 'RUNTIME_MODE' in s or 'runtime_mode' in s.lower() or 'build_runtime' in s
print('T18 ok')
"
```

**禁止扩展范围：** 不改前端启动脚本以外的 UI；不改 Constitution。  

---

### T19

**任务名称：** verify_worker_runtime 契约  

**计划依据：** `plan.md` D20、§6；Spec AC-11  

**依赖任务：** T11, T13, T16, T17, T18  

**文件范围：**  
- `scripts/verify_worker_runtime.py`（新建）  

**实施内容：**  
1. 用替身覆盖 Plan §6 条目 1–9：分离、互斥 claim、共享 Store 读、EventBus 跨订阅、取消不调 Agent、local 无 URL、store≠checkpointer、短路径不入队、enqueue 失败 → `enqueue_failed`。  
2. 成功打印 `verify_worker_runtime: ok`。  

**完成标准：**  
- 命令退出码 0；输出含 `verify_worker_runtime: ok`。  

**验证命令：**  
```bash
python3 scripts/verify_worker_runtime.py
```

**禁止扩展范围：** 不强制真 Redis/PG；不改生产默认 MODE。  

---

## 2. AC / Plan 追溯

| AC | 任务 |
|---|---|
| AC-1 | T13, T16, T17, T18 |
| AC-2 | T4, T5, T19 |
| AC-3 | T9, T11, T19 |
| AC-4 | T5, T14, T16, T19 |
| AC-5 | T6, T7, T15, T17, T19 |
| AC-6 / AC-7 | T6, T7, T13, T16 |
| AC-8 | T1, T4, T11, T18, T19 |
| AC-9 | T9, T10, T11, T19 |
| AC-10 | T14, T16 |
| AC-11 | T19 |

---

## 3. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 T1–T19；对齐 plan v1.1.0 |
| v1.0.1 | 2026-12-13 | 质检：字段统一「文件范围」；消 T2/T13/T14 双轨；T17 依赖补 T15；三项结论表 |
| v1.0.2 | 2026-12-13 | Implement：T4 验证与 claim/acquire 语义对齐；T14–T16/T18 验证改为读源码（免 deepagents） |
