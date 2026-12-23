# P2 Worker + 外置状态（Redis/PG）· 合并记录

> 关联验证报告：`docs/P2_WORKER_EXTERNAL_STATE_VALIDATION.md` v1.0  
> 关联规格：`spec.md` v1.0.0-clarified（P2-Worker-External-State）  
> 归档：`docs/P2_WORKER_EXTERNAL_STATE_{SPEC,PLAN,TASKS,VALIDATION}.md`  
> 日期：2026-12-13  

---

## 1. 合并裁决

| 项 | 内容 |
|---|---|
| **裁决** | **有条件允许合并**（Conditional Merge） |
| **不得对外宣称** | 「已在生产 Redis/PostgreSQL + 多 API/多 Worker 上完成端到端高并发联调」 |
| **允许宣称** | 「接入与执行已按编排分离；local 默认可跑；external 适配器与 Worker 入口已落地；替身契约覆盖 AC-11 关键边界；P0 互斥/取消回归通过」 |
| **阻塞全绿的项** | docker/真机：Redis+双 database PG + `python -m agent.worker` + 双 API SSE 续看冒烟；可选：执行中取消真人机 |
| **SDD 回流** | 无需 Clarify/Plan/Tasks；Implement 已修 `verify_run_control` 契约 |

---

## 2. 变更范围

| 类别 | 路径 |
|---|---|
| 配置 | `settings.py`（RUNTIME_MODE / Redis / PG URL / TTL）；`pyproject.toml` optional `external` |
| 端口与适配 | `agent/core/execution/*`（ports/wiring/orchestrator/local&redis 适配） |
| Store/Checkpoint | `postgres_store.py`；`sqlite_store.py` 收割；`persistence.py`；`graph.py` |
| 接入/运行 | `dashboard_routes.py`；`streaming_runtime.py`；`runtime.py`；`app.py` |
| Worker | `agent/worker/__main__.py` |
| 验证 | `scripts/verify_worker_runtime.py`；`verify_run_control.py`（适配） |
| SDD/验收 | `spec.md` / `plan.md` / `tasks.md` + 本记录与验证报告 |

**无前端事件协议改动。**

---

## 3. 验收摘要

| 项 | 状态 |
|---|---|
| AC-1～11（替身/源码） | ☑ |
| W1–W8 | ☑ |
| 真 external E2E | ☐ 合并条件 |
| 回归 9 脚本 | ☑ PASS |

---

## 4. 测试门禁（2026-12-13）

| 门禁 | 结果 |
|---|---|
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

1. 默认 `RUNTIME_MODE=local`；external 半开配置会拒绝启动。  
2. Store/Checkpoint database 名必须不同。  
3. 轻/重分队列、限流大盘、沙箱不在本 P2。  
4. AC-11 不强制真 Redis/PG。  

---

## 6. 合并检查单

- [ ] 已读验证报告 v1.0  
- [ ] 上述 verify 在目标环境 PASS  
- [ ] 无密钥误提交  
- [ ] PR 注明 Conditional Merge  
- [ ] （推荐）Redis+PG+Worker 冒烟后去条件化  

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
