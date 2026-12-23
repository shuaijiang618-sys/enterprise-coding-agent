# PLAN：Docker 隔离沙箱 + 统一 Egress Proxy（企业安全基线）

> 文档类型：SDD · 第 4 步 Plan  
> 功能代号：P3-Sandbox-Egress  
> 版本：v1.1.0  
> 更新日期：2026-12-13  
> 依据：`spec.md`（v1.0.0-clarified）、Clarify S1–S8、`constitution.md` §3.4 / §4 / §8、`docs/项目改进方向.md` §5  
> 状态：**设计已拍板** · 待 Tasks / Implement  
> 上一功能 Plan：`docs/P2_WORKER_EXTERNAL_STATE_PLAN.md`

### 审查摘要（≤30 分钟）

1. **默认 `SANDBOX_MODE=local`**：`LocalShellBackend`；**`isolated`**：每 `run_id` 一 Docker 容器 + 统一 egress。  
2. **出站**：默认拒绝；允许集 = Gitee + 模型 API 主机 + 智谱检索主机；`fetch_url` / `web_search` / `gitee_api` / 容器 HTTP **在 isolated 下强制**经 egress。  
3. **凭证**：容器内 **仅 env 注入**；**不挂载** `.secrets`，不写 `/projects` 明文。  
4. **失败**：isolated 不可用 **不**回退 local；连续失败 **3** 次 → 熔断 **300s** → **自动 rebuild**。  
5. **AC-1～12** 均有落点；契约 `verify_sandbox_egress.py`。

### Plan 通过标准自检（复检后）

| 标准 | 结论 |
|---|---|
| Spec 每条 AC 有对应设计 | **通过**（§5；AC-5 补错误码区分） |
| 无待定 / 无双轨可选方案 | **通过**（v1.1 消除 D8/D15/D17/文件清单「或/可选/必要时」） |
| 设计决策无矛盾 | **通过**（§3.0；egress 启停与 D13 对齐；凭证与 D6 对齐） |
| 30 分钟可审完 | **通过** |
| 符合 Constitution | **通过** |

---

## 0. 约束

1. 不改 `spec.md` 范围、AC、S1–S8。  
2. 服从 `constitution.md`：Prompt 非边界；Backend/Permissions/工具网关/脱敏；工作区与平台源码分离。  
3. **唯一**实现路径；禁止 isolated 下本机 `execute` 旁路。  
4. 不纳入：多租户 IAM、任意站点全站代理、完整二进制白名单大盘、改前端 SSE 事件名。

---

## 1. 一句话方案

用 **`SANDBOX_MODE`** 切换 Backend：`local`=`LocalShellBackend`；`isolated`=`DockerSandboxBackend`（每 run 一容器、工作区 bind、只读任务只读挂载）+ **Allowlist Egress Proxy** 强制收敛出站；凭证 **仅 env 注入**；健康连续失败熔断并自动重建。

---

## 2. 已拍板决策一览

| ID | 决策 |
|---|---|
| **D1** | `SANDBOX_MODE ∈ {local, isolated}`，**默认 `local`**。若 `isolated`：进程启动时 Docker/`docker` 包不可用 → **拒绝启动**；运行中 probe 失败 → **该 run 失败**（`sandbox_unavailable`），**不**改 MODE、**不**回退 LocalShell |
| **D2** | Backend **唯一**入口：`agent/backends/factory.py`::`build_backend(task_kind, run_id, ...)`；`server.get_agent` / 需要 Backend 的 runtime 路径只经工厂 |
| **D3** | `local` → `LocalShellBackend`；行为与现网一致（permissions + 虚拟路径） |
| **D4** | `isolated` → `DockerSandboxBackend`，方法面与 Local 对齐（`execute`/`read`/`write`/`edit`/…）；引擎 = **Docker Engine** + Python 包 **`docker`** |
| **D5** | 每 `run_id` **一个**容器；run 终态 **必须** destroy；默认镜像 tag 锁定 **`lx-aicoding-sandbox:local`**（`SANDBOX_IMAGE` 可覆盖） |
| **D6** | 挂载仅：`WORKSPACE_ROOT/projects/<repo>`→`/projects/...`；`skills`、`policies` **只读**；**禁止**挂载平台源码树；**禁止**挂载 `.secrets` 到容器内 Agent 可见路径 |
| **D7** | `is_read_only(task_kind)=True` → projects **只读**挂载；写任务可写；FilesystemPermission 仍生效 |
| **D8** | 限额：CPU **2**、内存 **2g**；单次 `execute` 超时固定 **300s**（不另设第二套超时来源） |
| **D9** | 容器无直连公网；仅达宿主 egress；强制 env：`HTTP_PROXY`/`HTTPS_PROXY`/`NO_PROXY=127.0.0.1,localhost,<EGRESS_PROXY_HOST>` |
| **D10** | Egress 实现：`agent/core/egress/proxy.py`（HTTP 正向代理，支持 CONNECT）；**仅当** `SANDBOX_MODE=isolated` **或** `EGRESS_FORCE=true` 时由 `app`/Worker 启动；默认监听 `127.0.0.1:18080` |
| **D11** | 允许集默认：**`gitee.com`、`*.gitee.com`**、从模型 `base_url` 解析出的 host、智谱检索 API host；其余拒绝。`EGRESS_ALLOWLIST` CSV **追加**（不清空默认，除非显式 `EGRESS_ALLOWLIST_REPLACE=true`） |
| **D12** | 未允许：代理 **HTTP 403**，应用错误码 **`egress_denied`**。网络/上游失败：码 **`egress_upstream_error`**（与「未允许」可区分，满足 AC-5） |
| **D13** | `safe_http`：当 `SANDBOX_MODE=isolated` 或 `EGRESS_FORCE=true` 时 **必须**经 egress；并保留 SSRF/私网拒绝。`local` 且未 force → 保持现网 `safe_http`（无强制代理） |
| **D14** | `web_search`、`gitee_api`：与 D13 **同一条件**强制代理；禁止旁路 |
| **D15** | 凭证：容器内 **仅**通过 env（及 Git `GIT_ASKPASS` 指向容器内只含脚本、不含 token 明文文件的注入方式）提供；token 本体不落 `/projects`；**不**把宿主 `.secrets` 目录 bind 进容器 |
| **D16** | 短路径：`sync`/`inspect` **且**本轮不调用 `execute`、不写工作区 → 可本机直达；否则 isolated 下 **必须** DockerBackend |
| **D17** | `SandboxHealth.probe()` = **`docker ping` 成功**（不另做可选试跑）；失败 → run `failed` + `finished_reason=sandbox_unavailable` |
| **D18** | 连续失败 ≥ **3** → 熔断 **300s**（新 run：`sandbox_circuit_open`）→ 冷却结束 **自动** rebuild（prune 本项目残留容器 + probe）→ 成功则计数清零 |
| **D19** | 取消 → `DockerSandboxBackend.destroy`（`kill`+remove）；终态 `cancelled`；已销毁则幂等 |
| **D20** | settings：`SANDBOX_MODE`、`SANDBOX_IMAGE`（默认见 D5）、`EGRESS_PROXY_HOST`、`EGRESS_PROXY_PORT`、`EGRESS_FORCE`（默认 false）、`EGRESS_ALLOWLIST`、`EGRESS_ALLOWLIST_REPLACE`（默认 false）、`SANDBOX_CIRCUIT_THRESHOLD=3`、`SANDBOX_CIRCUIT_COOLDOWN_SEC=300`、`SANDBOX_MEM_LIMIT=2g`、`SANDBOX_CPU_LIMIT=2`、`SANDBOX_EXEC_TIMEOUT_SEC=300` |
| **D21** | `pyproject.toml` → `[project.optional-dependencies] sandbox = ["docker"]`；isolated 缺依赖 → 启动失败明文提示装 `.[sandbox]` |
| **D22** | `scripts/verify_sandbox_egress.py`（FakeSandbox/FakeProxy）；真 Docker 非门禁 |
| **D23** | 日志字段：`sandbox_exec` / `egress_denied` / `egress_upstream_error` / `sandbox_circuit`；不做独立审计库 |
| **D24** | 前端事件名不变；拒绝类走既有 `error`/工具失败 |
| **D25** | `local_shell.py`：**本 P3 不改行为语义**；仅 `factory`/`server` 切换实现类。越权拒绝逻辑复用既有 `permissions` / backend 校验 |

---

## 3. 设计

### 3.0 一致性（防矛盾）

| 主题 | 唯一约定 |
|---|---|
| Backend | 只经 factory；isolated 禁用本机 execute |
| 凭证 vs 挂载 | D6 不挂 `.secrets` + D15 仅 env → 一致 |
| Egress 启停 | D10 与 D13/D14 同条件（isolated ∨ EGRESS_FORCE） |
| 超时 | 仅 D8/D20 的 300s |
| 健康探测 | 仅 docker ping（D17） |
| 熔断 | 先拒绝，冷却后自动重建（D18）；非二选一并行策略 |
| 短路径 | 无 execute/写才本机；有则 Docker（D16） |

### 3.1 模块

| 路径 | 职责 |
|---|---|
| `settings.py` | D20 |
| `backends/factory.py` | D2 |
| `backends/docker_sandbox.py` | D4–D9、D15、D19 |
| `backends/local_shell.py` | D3/D25 不改语义 |
| `core/egress/allowlist.py` | D11 |
| `core/egress/proxy.py` | D10/D12 |
| `core/egress/client.py` | proxy URL |
| `core/sandbox_health.py` | D17/D18 |
| `tools/safe_http.py` | D13 |
| `tools/web_search.py`、`gitee_api.py` | D14 |
| `server.py` | factory |
| `app.py` | 按 D10 启代理 |
| `verify_sandbox_egress.py` | D22 |
| `pyproject.toml` | D21 |

### 3.2 时序（isolated · 需 execute）

```text
accept → circuit open? → fail(sandbox_circuit_open)
      → probe fail? → fail(sandbox_unavailable)
      → docker run (mount D6/D7, net D9)
      → tools → DockerSandboxBackend / egress
      → cancel → destroy (D19)
      → finally destroy
```

### 3.3 出站

1. 解析 host → allowlist；否 → 403 + `egress_denied`。  
2. 是 → 转发；上游失败 → `egress_upstream_error`。  
3. `safe_http` 叠加私网拒绝。

### 3.4 短路径

| 条件 | local | isolated |
|---|---|---|
| sync/inspect 且无 execute/写 | 本机 | 本机（D16） |
| 任意 execute 或写 projects | LocalShell | **Docker** |

---

## 4. 文件变更清单

| 动作 | 文件 |
|---|---|
| 新 | `factory.py`、`docker_sandbox.py`、`egress/allowlist.py`、`egress/proxy.py`、`egress/client.py`、`sandbox_health.py`、`verify_sandbox_egress.py` |
| 改 | `settings.py`、`safe_http.py`、`web_search.py`、`gitee_api.py`、`server.py`、`app.py`、`pyproject.toml` |
| 不改 | `local_shell.py` 行为语义（D25）；前端事件名 |

---

## 5. AC → 设计映射

| AC | Spec 要点 | 落点 |
|---|---|---|
| **AC-1** | 命令在隔离环境 | D4/D5；`execute`→`docker exec`；禁止本机旁路 |
| **AC-2** | 不暴露平台源码可写 | D6；越权走 permissions |
| **AC-3** | 只读不抬权 | D7 + 既有 Permissions |
| **AC-4** | 未允许出站拒绝 | D11/D12 `egress_denied` |
| **AC-5** | 允许可通；失败可区分 | D11；成功路径；失败 `egress_upstream_error` ≠ denied |
| **AC-6** | 抓取/搜索统一出口 | D13/D14（isolated 强制） |
| **AC-7** | 凭证不可默认明文可见 | D6/D15 |
| **AC-8** | 不健康不成功 | D17 |
| **AC-9** | 熔断与重建 | D18（先熔断，后自动重建） |
| **AC-10** | 取消达隔离执行 | D19 |
| **AC-11** | 本地退化 | D1/D3 |
| **AC-12** | 契约 | D22、§6 |

---

## 6. 验证设计

`scripts/verify_sandbox_egress.py`：

1. `local` → LocalShell；`isolated` 无 docker → 明确错误。  
2. FakeSandbox `execute` 带隔离标记；无本机旁路。  
3. 越权路径拒绝。  
4. 非允许 host → `egress_denied`；允许 host 通过。  
5. 上游失败码为 `egress_upstream_error`（与 denied 不同）。  
6. 只读 task_kind → 只读挂载标志。  
7. probe 失败 → `sandbox_unavailable`。  
8. 连续 3 次 → circuit open。  
9. `local` 可 build_backend。  
10. `safe_http`/`web_search`/`gitee_api` 源码含 egress 装配点。

---

## 7. 风险

| 风险 | 处置 |
|---|---|
| Docker 权限 | 只挂 WORKSPACE 子树 |
| SDK 忽略代理 | 统一 `egress.client`；契约强制 |
| Windows | 默认 local；isolated 需 Docker Desktop |

---

## 8. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 D1–D24；AC 映射 |
| v1.1.0 | 2026-12-13 | **质检**：锁超时/凭证/probe/镜像默认 tag；egress 启停与强制条件一致；AC-5 错误码；D25 明确不改 local_shell 语义；消「必要时/可选」 |
