# P3 容器沙箱 + 统一 Egress · 验证报告（Validate）

> **对照原始规格**：`spec.md` v1.0.0-clarified（P3-Sandbox-Egress）  
> **方案 / 任务**：`plan.md` v1.1.0 · `tasks.md` v1.0.0 · `constitution.md` §3.4 / §4 / §8  
> **归档副本**：`docs/P3_SANDBOX_EGRESS_{SPEC,PLAN,TASKS}.md`  
> **验证日期**：2026-12-13  
> **环境**：macOS · 系统 `python3`（已装 deepagents；无强制真 Docker 联调）· 契约以替身 + 源码门禁为主  

---

## 0. Validate 结论（先看）

| 维度 | 结论 |
|---|---|
| 是否仅「能启动」 | **否**：按 Spec AC-1～12 建验收表并附契约/源码证据 |
| Spec AC（契约 + 源码） | **通过**（替身门禁）；真 Docker 容器 E2E **未跑** |
| 回归（P0/P1/P2 + P3） | **通过**（见 §4） |
| 回流 Clarify / Plan / Tasks | **否** |
| 回流 Implement | **是（已完成）**：补 `destroy_backend_for_thread` 接线（AC-10 / D5/D19） |
| **合并建议** | **有条件合并**（Conditional） |

---

## 1. 验收表（Spec AC × 证据）

| 验收标准 | 实现证据 | 自动化测试 | 人工审查结果 |
|---|---|---|---|
| **AC-1** 隔离模式下命令在隔离环境执行 | `SANDBOX_MODE=isolated` → `DockerSandboxBackend`；`execute`→`exec_run`；`in_sandbox=True`；工厂唯一入口 | `verify_sandbox_egress` PASS 1/2；源码含 `exec_run` | ☑ 替身/源码；☐ 真容器跑命令 |
| **AC-2** 虚拟工作视图不暴露平台源码可写面 | 仅挂 `projects/<repo>` + skills/policies 只读；拒 `.secrets` / 路径逃逸 | PASS 3 path escape | ☑ |
| **AC-3** 只读任务不因隔离抬权 | `is_read_only_task` → `read_only_projects`；write 在只读下 `PermissionError`；FilesystemPermission 仍挂 | PASS 6 readonly | ☑ 标志路径；☐ 真 HITL 写副作用 E2E |
| **AC-4** 默认拒绝未允许出站 | `is_host_allowed`；proxy 403 + `egress_denied` | PASS 4 | ☑ |
| **AC-5** 允许集内外联可成功 / 失败可区分 | 默认 gitee/模型/智谱；`egress_upstream_error` ≠ denied | PASS 4/5 | ☑ 码区分；☐ 真上游连通冒烟 |
| **AC-6** 抓取/搜索走统一出口 | `safe_http`/`web_search`/`gitee_api` 在 `egress_required` 时强制 proxy | PASS 10 | ☑ 源码装配；☐ 真流量抓包 |
| **AC-7** 凭证不默认明文可见 | 不挂载 `.secrets`；env 注入；token 不写 `/projects` | PASS 3 + docker 源码 | ☑ |
| **AC-8** 环境不健康不伪造成功 | probe 失败 → `SandboxUnavailableError(sandbox_unavailable)`；**不**回退 LocalShell | PASS 1/7 | ☑ |
| **AC-9** 连续失败熔断/重建 | 阈值 3 / 冷却 300s；`sandbox_circuit_open`；`rebuild()` | PASS 8 | ☑ 计数熔断；☐ 真 prune 容器 |
| **AC-10** 取消可达隔离执行 | `destroy`/`cancel`=kill+remove；`destroy_backend_for_thread` 接 cancel 路由 / disconnect / runtime finally / 删除会话 | PASS 11；`verify_run_control` | ☑ 接线；☐ 容器内长命令真人机取消 |
| **AC-11** 本地退化可跑通 | 默认 `SANDBOX_MODE=local` → `LocalShellBackend`；app 默认不启 egress | PASS 1/9；settings 默认 | ☑ 契约；☐ 真人机一轮问答（需模型） |
| **AC-12** 契约可测 | `scripts/verify_sandbox_egress.py` | **`verify_sandbox_egress: ok`** | ☑ |

### 1.1 Clarify S1–S8

| 条目 | 结果 | 证据 |
|---|---|---|
| S1 MVP 范围 | **通过** | 无 IAM/全站代理代码 |
| S2 默认 local | **通过** | `SANDBOX_MODE` 默认 local |
| S3 不静默回退 | **通过** | factory isolated 抛 `SandboxUnavailableError` |
| S4 允许集最小集 | **通过** | allowlist 默认 gitee/模型/智谱 |
| S5 先熔断再重建 | **通过** | threshold=3、cooldown=300、`rebuild` |
| S6 需 execute 进隔离 | **通过** | D16 短路径例外 + 否则 Docker |
| S7 SSE 不改 | **通过** | 无新事件名；拒绝走 error |
| S8 替身门禁 | **通过** | AC-12 |

---

## 2. 模板焦点项映射

> 通用模板「计划修改 / 多轮研究…」偏研究 Agent；本 Spec 为 **沙箱 + egress**。按下表做等价审查。

| 模板焦点 | 本 Spec 等价 | 结论 |
|---|---|---|
| 计划修改 | 未改 HITL/方案确认业务含义；Backend 仅经 factory 切换 | **N/A（不破坏）** |
| 多轮研究 | Out of Scope | **N/A** |
| 资料去重 | 同 run 一容器；终态 destroy 防残留 | **通过（接线后）** |
| 证据追溯 | `egress_denied` / `egress_upstream_error` / `sandbox_unavailable` / `sandbox_circuit_open`；日志字段 | **通过** |
| 冲突处理 | 只读挂载 vs 写任务；越权路径拒绝 | **通过** |
| 证据不足 | isolated 不可用明确失败，不静默当成功 | **通过** |
| 中断恢复 | 取消→destroy；熔断冷却后 rebuild | **通过（边界）**；☐ 真容器长跑取消 |
| 过程留痕 | sandbox_exec / egress_* / circuit 日志；既有 SSE | **通过** |

---

## 3. 人工专项审查

### 3.1 状态转移

| 转移 | 审查 |
|---|---|
| local：既有 queued/running/终态不变 | ☑ 默认 MODE 不改编排 |
| isolated 启动失败 / probe 失败 → 明确错误码 | ☑ |
| 熔断 open → 新任务拒绝 `sandbox_circuit_open` | ☑ |
| 取消 → registry cancelling + Backend destroy | ☑ Validate 中补齐接线 |
| run 终态 → `destroy_backend_for_thread`（finally） | ☑ |

### 3.2 并发边界

| 项 | 审查 |
|---|---|
| 同会话/仓写互斥（P0） | ☑ `verify_run_control` 回归 |
| 同 run 一容器（D5） | ☑ 工厂按 `run_id` 建；☐ 真并发双 run 冒烟 |
| 取消与 finally 双调 destroy | ☑ 幂等 pop |

### 3.3 循环上限

| 项 | 审查 |
|---|---|
| `MODEL_CALL_RECURSION_LIMIT` / Agent 限额 | **未改语义** |
| `SANDBOX_EXEC_TIMEOUT_SEC=300` | ☑ settings/docker 源码 |

### 3.4 报告生成条件

本功能不新增业务报告生成器；本文件为 SDD Validate 产物。

### 3.5 安全控制

| 项 | 审查 |
|---|---|
| Prompt 非边界；Backend/egress/permissions | ☑ Constitution 对齐 |
| 不挂 `.secrets`；env 凭证 | ☑ AC-7 |
| SSRF/私网拒绝在 safe_http 保留 | ☑ D13；未删防护 |
| 取消不自动远程回滚 | ☑ P0 既有；本功能只停本地/容器执行 |

---

## 4. 全量/回归测试门禁（2026-12-13 · 本轮重跑）

| 脚本 | 结果 |
|---|---|
| `verify_sandbox_egress.py` | **PASS**（含 PASS 11 cancel→destroy） |
| `verify_worker_runtime.py` | **PASS** |
| `verify_run_control.py` | **PASS** |
| `verify_middleware_assembly.py` | **PASS** |
| `verify_memory_middleware.py` | **PASS** |
| `verify_context_budget.py` | **PASS** |
| `verify_intent_gate.py` | **PASS** |
| `verify_task_intent.py` | **PASS** |
| `verify_intent_eval.py` | **PASS** |
| `verify_langfuse_trace.py` | **PASS** |

未作为门禁：真 Docker Engine 起容器 + egress 抓包 E2E（Clarify S8 / Plan D22）。

---

## 5. Validate 中发现的问题与处置

| 问题 | 分类 | 处置 |
|---|---|---|
| `DockerSandboxBackend.destroy` 存在但取消/终态未调用 | **Implement**（相对 Plan D5/D19 / AC-10） | 新增 `destroy_backend_for_thread`；接线 dashboard cancel、disconnect、runtime finally、删除会话；契约 PASS 11 |
| 真 Docker/egress 流量 E2E 未跑 | **环境限制**（非 Spec 回退） | 记入合并条件；不阻塞 AC-12 替身门禁 |

**未发现需回 Clarify / Plan / Tasks 的需求或设计错误。**

---

## 6. 已知限制（发布说明）

1. 默认 `SANDBOX_MODE=local`；`isolated` 需 Docker + `.[sandbox]`，不可用则拒绝启动/run 失败，**不**静默回退。  
2. 真容器联调为增强证据，非 AC-12 门禁。  
3. 取消对隔离执行的可达性以 destroy 接线 + 既有协作取消为准；容器内阻塞命令的真人机证据仍待补。  
4. 不宣称「已通过形式化宿主机逃逸证明」或「任意站点全站代理」。  

---

## 7. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-13 | 首版 Validate；AC 表 + 回归；Implement 补 destroy 接线；Conditional Merge |
