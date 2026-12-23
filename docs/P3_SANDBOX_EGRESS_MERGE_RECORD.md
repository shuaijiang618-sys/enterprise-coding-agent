# P3 容器沙箱 + 统一 Egress · 合并记录

> 关联验证报告：`docs/P3_SANDBOX_EGRESS_VALIDATION.md` v1.0  
> 关联规格：`spec.md` v1.0.0-clarified（P3-Sandbox-Egress）  
> 归档：`docs/P3_SANDBOX_EGRESS_{SPEC,PLAN,TASKS,VALIDATION}.md`  
> 日期：2026-12-13  

---

## 1. 合并裁决

| 项 | 内容 |
|---|---|
| **裁决** | **有条件允许合并**（Conditional Merge） |
| **不得对外宣称** | 「已在生产 Docker 集群上完成企业级逃逸证明 / 任意出站全站代理联调」 |
| **允许宣称** | 「默认 local 可教学；isolated + allowlist egress 已落地；替身契约覆盖 AC-12 关键边界；取消可达 destroy；P0–P2 回归通过」 |
| **阻塞全绿的项** | 真 Docker：起容器 execute + 非允许 host 403 抓证；可选：容器内长命令取消真人机 |
| **SDD 回流** | 无需 Clarify/Plan/Tasks；Validate 中 Implement 已补 `destroy_backend_for_thread` 接线 |

---

## 2. 变更范围

| 类别 | 路径 |
|---|---|
| 配置 | `settings.py`（SANDBOX_* / EGRESS_*）；`pyproject.toml` optional `sandbox` |
| Backend | `factory.py`；`docker_sandbox.py`；`server.py`（factory + destroy） |
| Egress | `agent/core/egress/{__init__,allowlist,client,proxy}.py` |
| 健康 | `sandbox_health.py` |
| 工具 | `safe_http.py`；`web_search.py`；`gitee_api.py` |
| 启停 | `app.py`（条件启 egress；isolated 无 Docker 拒绝启动） |
| 取消/终态 | `runtime.py`；`dashboard_routes.py`（destroy 接线） |
| 验证 | `scripts/verify_sandbox_egress.py` |
| SDD/验收 | `spec.md` / `plan.md` / `tasks.md` + 本记录与验证报告 |

**无前端 SSE 事件名改动。**

---

## 3. 验收摘要

| 项 | 状态 |
|---|---|
| AC-1～12（替身/源码） | ☑ |
| S1–S8 | ☑ |
| 真 Docker E2E | ☐ 合并条件 |
| 回归 10 脚本 | ☑ PASS |

---

## 4. 测试门禁（2026-12-13）

| 门禁 | 结果 |
|---|---|
| `verify_sandbox_egress.py` | **PASS** |
| `verify_worker_runtime.py` | **PASS** |
| `verify_run_control.py` | **PASS** |
| `verify_middleware_assembly.py` | **PASS** |
| `verify_memory_middleware.py` | **PASS** |
| `verify_context_budget.py` | **PASS** |
| `verify_intent_gate.py` | **PASS** |
| `verify_task_intent.py` | **PASS** |
| `verify_intent_eval.py` | **PASS** |
| `verify_langfuse_trace.py` | **PASS** |

---

## 5. 已知限制（发布说明）

1. 默认 `SANDBOX_MODE=local`；`isolated` 需显式配置 + Docker + `.[sandbox]`。  
2. isolated 失败不静默回退 local。  
3. AC-12 不强制真 Docker。  
4. 不纳入多租户 IAM / 任意站点全站代理。  

---

## 6. 合并检查单

- [ ] 已读验证报告 v1.0  
- [ ] 上述 verify 在目标环境 PASS  
- [ ] 无密钥误提交  
- [ ] PR 注明 Conditional Merge  
- [ ] （推荐）真 Docker + egress 冒烟后去条件化  

| 字段 | 填写 |
|---|---|
| 目标分支 | |
| PR / 合并提交 | |
| 审查人 | |
| 合并时间 | |

---

## 7. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-13 | Conditional Merge；对齐 Validate v1.0 |
