# TASKS：Docker 隔离沙箱 + 统一 Egress Proxy

> 文档类型：SDD · 第 5 步 Tasks  
> 功能代号：P3-Sandbox-Egress  
> 版本：v1.0.0  
> 更新日期：2026-12-13  
> 依据：`plan.md` v1.1.0、`spec.md` v1.0.0-clarified、`constitution.md`  
> 状态：待 Implement  
> 上一功能 Tasks：`docs/P2_WORKER_EXTERNAL_STATE_TASKS.md`

---

## 0. 执行红线

1. 只实现 `plan.md` v1.1.0（D1–D25）；禁止 IAM、全站代理、改前端 SSE 事件名、改 `local_shell.py` 行为语义。  
2. **单任务修改文件数 ≤ 3**。  
3. 依赖为 **DAG**，无环。  
4. 未要求则不擅自 commit。  
5. 有歧义先问，严禁猜测。  
6. 默认 `SANDBOX_MODE=local`；契约以替身为门禁（D22）。

### 0.1 质检

| 检查项 | 结论 |
|---|---|
| 每项含名称/依据/依赖/允许修改的文件/实施/完成标准/验证/禁止扩展 | **通过**（T1–T14） |
| 单任务 ≤3 文件 | **通过** |
| 依赖有向无环 | **通过**（§0.2） |
| 可追溯 plan | **通过**（§2） |

### 0.2 任务总览（DAG）

```text
T1 settings ──┬──► T3 allowlist ──► T4 client ──► T5 proxy ──► T12 app
              ├──► T6 health ──────────────────────────────────┐
T2 pyproject ─┤                                                ├──► T8 factory ──► T11 server
              └──► T7 docker ← T1,T4 ──────────────────────────┘
T4 ──► T9 safe_http
T4 ──► T10 web_search+gitee
T3…T12 ──► T13 verify
```

| ID | 任务名称 | 文件数 | 依赖 |
|---|---|---|---|
| T1 | settings 沙箱/出口配置 | 1 | — |
| T2 | pyproject sandbox 可选依赖 | 1 | — |
| T3 | egress 允许集 | 2 | T1 |
| T4 | egress 客户端 URL | 1 | T1, T3 |
| T5 | egress 正向代理 | 1 | T3, T4 |
| T6 | 沙箱健康与熔断 | 1 | T1 |
| T7 | DockerSandboxBackend | 1 | T1, T4 |
| T8 | Backend 工厂 | 1 | T1, T2, T6, T7 |
| T9 | safe_http 强制代理 | 1 | T4 |
| T10 | web_search / gitee_api 强制代理 | 2 | T4 |
| T11 | server 改经 factory | 1 | T8 |
| T12 | app 按条件启动 egress | 1 | T1, T5 |
| T13 | verify_sandbox_egress 契约 | 1 | T3–T12 |

---

## 1. 任务明细

### T1

**任务名称：** settings 沙箱/出口配置  

**计划依据：** `plan.md` D1、D5、D8、D10、D11、D20  

**依赖任务：** 无  

**允许修改的文件：**  
- `agent/core/settings.py`  

**实施内容：**  
1. 新增并导出：`SANDBOX_MODE`（默认 `local`，仅 `local`/`isolated`）、`SANDBOX_IMAGE`（默认 `lx-aicoding-sandbox:local`）、`EGRESS_PROXY_HOST`（默认 `127.0.0.1`）、`EGRESS_PROXY_PORT`（默认 `18080`）、`EGRESS_FORCE`（默认 `false`）、`EGRESS_ALLOWLIST`（默认空字符串）、`EGRESS_ALLOWLIST_REPLACE`（默认 `false`）、`SANDBOX_CIRCUIT_THRESHOLD=3`、`SANDBOX_CIRCUIT_COOLDOWN_SEC=300`、`SANDBOX_MEM_LIMIT`（默认 `2g`）、`SANDBOX_CPU_LIMIT`（默认 `2`）、`SANDBOX_EXEC_TIMEOUT_SEC=300`。  

**完成标准：**  
- 默认 `SANDBOX_MODE=="local"`；镜像默认 tag 正确；熔断/超时默认 3/300/300。  

**验证命令：**  
```bash
python3 -c "from agent.core.settings import SANDBOX_MODE,SANDBOX_IMAGE,SANDBOX_CIRCUIT_THRESHOLD,SANDBOX_CIRCUIT_COOLDOWN_SEC,SANDBOX_EXEC_TIMEOUT_SEC,EGRESS_FORCE; assert SANDBOX_MODE=='local'; assert SANDBOX_IMAGE=='lx-aicoding-sandbox:local'; assert (SANDBOX_CIRCUIT_THRESHOLD,SANDBOX_CIRCUIT_COOLDOWN_SEC,SANDBOX_EXEC_TIMEOUT_SEC)==(3,300,300); assert EGRESS_FORCE is False; print('T1 ok')"
```

**禁止扩展范围：** 不改 RUNTIME_MODE/Worker 配置语义；不在本任务启 Docker。  

---

### T2

**任务名称：** pyproject sandbox 可选依赖  

**计划依据：** `plan.md` D21  

**依赖任务：** 无  

**允许修改的文件：**  
- `pyproject.toml`  

**实施内容：**  
1. 增加或合并 optional-dependencies：`sandbox = ["docker"]`（可与既有 `external` 并存）。  

**完成标准：**  
- `pyproject.toml` 含 `sandbox` 与 `docker`。  

**验证命令：**  
```bash
python3 -c "import pathlib; t=pathlib.Path('pyproject.toml').read_text(); assert 'sandbox' in t and 'docker' in t; print('T2 ok')"
```

**禁止扩展范围：** 不把 docker 写入主 dependencies。  

---

### T3

**任务名称：** egress 允许集  

**计划依据：** `plan.md` D11、D12  

**依赖任务：** T1  

**允许修改的文件：**  
- `agent/core/egress/__init__.py`（新建）  
- `agent/core/egress/allowlist.py`（新建）  

**实施内容：**  
1. 实现 `is_host_allowed(host: str) -> bool`：默认允许 `gitee.com`、`*.gitee.com`、模型 base_url host、智谱检索 host；`EGRESS_ALLOWLIST` CSV 追加；`EGRESS_ALLOWLIST_REPLACE=true` 时仅用 CSV。  
2. 导出错误码常量字符串：`egress_denied`、`egress_upstream_error`。  

**完成标准：**  
- `gitee.com` 允许；明显无关域名拒绝。  

**验证命令：**  
```bash
python3 -c "
from agent.core.egress.allowlist import is_host_allowed, EGRESS_DENIED, EGRESS_UPSTREAM_ERROR
assert is_host_allowed('gitee.com') is True
assert is_host_allowed('evil.example') is False
assert EGRESS_DENIED=='egress_denied' and EGRESS_UPSTREAM_ERROR=='egress_upstream_error'
print('T3 ok')
"
```

**禁止扩展范围：** 不实现代理监听；不改 safe_http。  

---

### T4

**任务名称：** egress 客户端 URL  

**计划依据：** `plan.md` D10、D13  

**依赖任务：** T1, T3  

**允许修改的文件：**  
- `agent/core/egress/client.py`（新建）  

**实施内容：**  
1. `egress_required() -> bool`：`SANDBOX_MODE=='isolated' or EGRESS_FORCE`。  
2. `proxy_url() -> str | None`：需要时返回 `http://{HOST}:{PORT}`，否则 `None`。  

**完成标准：**  
- 默认 local 且未 force → `egress_required() is False` 且 `proxy_url() is None`。  

**验证命令：**  
```bash
python3 -c "
from agent.core.egress.client import egress_required, proxy_url
assert egress_required() is False
assert proxy_url() is None
print('T4 ok')
"
```

**禁止扩展范围：** 不启动代理进程。  

---

### T5

**任务名称：** egress 正向代理  

**计划依据：** `plan.md` D10、D12、D23  

**依赖任务：** T3, T4  

**允许修改的文件：**  
- `agent/core/egress/proxy.py`（新建）  

**实施内容：**  
1. 实现可在线程中启动的 HTTP 正向代理（支持普通代理 + CONNECT）。  
2. 未允许 host → HTTP 403，body/日志含 `egress_denied`；上游失败可标记 `egress_upstream_error`。  
3. `start_egress_proxy()` / `stop_egress_proxy()`（或等价）供 app 调用。  

**完成标准：**  
- 模块可 import；源码含 `egress_denied` 与 CONNECT/proxy 逻辑关键词。  

**验证命令：**  
```bash
python3 -c "
import inspect
from agent.core.egress import proxy as p
s=inspect.getsource(p)
assert 'egress_denied' in s and ('CONNECT' in s or 'connect' in s.lower())
assert hasattr(p,'start_egress_proxy') or 'start' in s.lower()
print('T5 ok')
"
```

**禁止扩展范围：** 不改 Docker；不做完整 MITM 解密。  

---

### T6

**任务名称：** 沙箱健康与熔断  

**计划依据：** `plan.md` D17、D18、D23  

**依赖任务：** T1  

**允许修改的文件：**  
- `agent/core/sandbox_health.py`（新建）  

**实施内容：**  
1. `SandboxHealth`：`probe()` = docker ping（无 docker 则失败）；`record_failure` / `record_success`；`is_circuit_open`；冷却后 `rebuild()`（prune 标签/前缀残留 + probe）。  
2. 阈值读 settings：3 / 300s。  
3. 失败原因常量：`sandbox_unavailable`、`sandbox_circuit_open`。  

**完成标准：**  
- 可人为 `record_failure` 三次后 `is_circuit_open()` 为 True（可用假时钟或直接设计数）。  

**验证命令：**  
```bash
python3 -c "
from agent.core.sandbox_health import SandboxHealth
h=SandboxHealth()
for _ in range(3): h.record_failure()
assert h.is_circuit_open() is True
assert 'sandbox_circuit_open' in open('agent/core/sandbox_health.py').read()
print('T6 ok')
"
```

**禁止扩展范围：** 不创建真实容器业务 Backend。  

---

### T7

**任务名称：** DockerSandboxBackend  

**计划依据：** `plan.md` D4–D9、D15、D19  

**依赖任务：** T1, T4  

**允许修改的文件：**  
- `agent/backends/docker_sandbox.py`（新建）  

**实施内容：**  
1. 实现 `DockerSandboxBackend`：每 `run_id` 一容器；挂载 projects（按只读标志）、skills/policies 只读；不挂平台源码、不挂 `.secrets`；资源限额与 300s execute 超时；强制代理 env。  
2. `execute` 走 `docker exec`；`destroy`/`cancel` = kill+remove（幂等）。  
3. 无 docker 包时类可定义，实例化/start 抛明确错误。  
4. 凭证仅 env / askpass 脚本注入，token 不写 `/projects`。  

**完成标准：**  
- 可 import；源码含 `docker`、`destroy`、禁止 `.secrets` 挂载的断言或注释+逻辑。  

**验证命令：**  
```bash
python3 -c "
import inspect
from agent.backends.docker_sandbox import DockerSandboxBackend
s=inspect.getsource(DockerSandboxBackend)
assert 'destroy' in s.lower() and '.secrets' in s
assert 'HTTP_PROXY' in s or 'http_proxy' in s.lower()
print('T7 ok')
"
```

**禁止扩展范围：** 不改 `local_shell.py`；不在本任务改 server。  

---

### T8

**任务名称：** Backend 工厂  

**计划依据：** `plan.md` D1、D2、D3、D16、D25  

**依赖任务：** T1, T2, T6, T7  

**允许修改的文件：**  
- `agent/backends/factory.py`（新建）  

**实施内容：**  
1. `build_backend(task_kind, run_id, ...)`：`local` → `LocalShellBackend`；`isolated` → 先查熔断/probe，再 `DockerSandboxBackend`（只读挂载按 `is_read_only`）。  
2. isolated 缺 docker → 明确错误，不回退 LocalShell。  

**完成标准：**  
- 默认 MODE 下 `build_backend` 返回 LocalShell 实例类型名含 `LocalShell`。  

**验证命令：**  
```bash
python3 -c "
from agent.backends.factory import build_backend
b=build_backend(task_kind='qa', run_id='t8')
assert 'LocalShell' in type(b).__name__
print('T8 ok')
"
```

**禁止扩展范围：** 不改 HITL；不改前端。  

---

### T9

**任务名称：** safe_http 强制代理  

**计划依据：** `plan.md` D13  

**依赖任务：** T4  

**允许修改的文件：**  
- `agent/tools/safe_http.py`  

**实施内容：**  
1. 当 `egress_required()` 时，请求必须经 `proxy_url()`；保留既有 SSRF/私网拒绝。  

**完成标准：**  
- 源码出现 `egress_required` 或 `proxy_url` 或 `EGRESS` 装配点。  

**验证命令：**  
```bash
python3 -c "
from pathlib import Path
s=Path('agent/tools/safe_http.py').read_text()
assert 'egress' in s.lower() or 'proxy_url' in s or 'EGRESS' in s
print('T9 ok')
"
```

**禁止扩展范围：** 不删除 SSRF 防护。  

---

### T10

**任务名称：** web_search / gitee_api 强制代理  

**计划依据：** `plan.md` D14  

**依赖任务：** T4  

**允许修改的文件：**  
- `agent/tools/web_search.py`  
- `agent/tools/gitee_api.py`  

**实施内容：**  
1. 与 D13 相同条件：`egress_required()` 时 HTTP 客户端走同一 proxy；禁止旁路。  

**完成标准：**  
- 两文件源码均含 egress/proxy 装配点。  

**验证命令：**  
```bash
python3 -c "
from pathlib import Path
a=Path('agent/tools/web_search.py').read_text().lower()
b=Path('agent/tools/gitee_api.py').read_text().lower()
assert 'egress' in a or 'proxy' in a
assert 'egress' in b or 'proxy' in b
print('T10 ok')
"
```

**禁止扩展范围：** 不改搜索业务语义；不改 Gitee API 字段。  

---

### T11

**任务名称：** server 改经 factory  

**计划依据：** `plan.md` D2、D16  

**依赖任务：** T8  

**允许修改的文件：**  
- `agent/server.py`  

**实施内容：**  
1. `get_agent`（及创建 Backend 处）改为 `build_backend(...)`；删除直接 `LocalShellBackend(...)` 作为唯一硬编码路径（允许 import 工厂）。  

**完成标准：**  
- 源码含 `build_backend`；不再单独以「仅 LocalShellBackend(」作为唯一创建点（可保留类型引用）。  

**验证命令：**  
```bash
python3 -c "
from pathlib import Path
s=Path('agent/server.py').read_text()
assert 'build_backend' in s
print('T11 ok')
"
```

**禁止扩展范围：** 不改中间件装配表；不改模型选择。  

---

### T12

**任务名称：** app 按条件启动 egress  

**计划依据：** `plan.md` D10  

**依赖任务：** T1, T5  

**允许修改的文件：**  
- `agent/app.py`  

**实施内容：**  
1. 当 `SANDBOX_MODE=='isolated' or EGRESS_FORCE` 时启动 egress 代理；否则不启。  
2. isolated 且 Docker 不可用时的启动失败策略与 D1 一致（拒绝启动或明确日志+退出——与 `build_runtime`/工厂错误对齐，**明文失败**）。  

**完成标准：**  
- 源码含 `EGRESS`/`egress`/`SANDBOX_MODE` 分支。  

**验证命令：**  
```bash
python3 -c "
from pathlib import Path
s=Path('agent/app.py').read_text()
assert 'SANDBOX_MODE' in s or 'EGRESS_FORCE' in s or 'egress' in s.lower()
print('T12 ok')
"
```

**禁止扩展范围：** 不改 Worker 队列语义；不改前端。  

---

### T13

**任务名称：** verify_sandbox_egress 契约  

**计划依据：** `plan.md` D22、§6；Spec AC-12  

**依赖任务：** T3, T4, T5, T6, T7, T8, T9, T10, T11, T12  

**允许修改的文件：**  
- `scripts/verify_sandbox_egress.py`（新建）  

**实施内容：**  
1. 覆盖 Plan §6 条目 1–10（工厂 local、isolated 缺依赖错误、FakeSandbox、越权、denied/upstream 码区分、只读标志、probe 失败、熔断、local build、三工具源码装配点）。  
2. 成功打印 `verify_sandbox_egress: ok`。  

**完成标准：**  
- 退出码 0；输出含 `verify_sandbox_egress: ok`。  

**验证命令：**  
```bash
python3 scripts/verify_sandbox_egress.py
```

**禁止扩展范围：** 不强制真 Docker；不改默认 MODE。  

---

## 2. AC / Plan 追溯

| AC | 任务 |
|---|---|
| AC-1 | T7, T8, T11, T13 |
| AC-2 | T7, T13 |
| AC-3 | T7, T8, T13 |
| AC-4 | T3, T5, T13 |
| AC-5 | T3, T5, T13 |
| AC-6 | T9, T10, T13 |
| AC-7 | T7, T13 |
| AC-8 | T6, T8, T13 |
| AC-9 | T6, T13 |
| AC-10 | T7, T13 |
| AC-11 | T1, T8, T13 |
| AC-12 | T13 |

---

## 3. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 T1–T13；字段「允许修改的文件」；对齐 plan v1.1.0 |
