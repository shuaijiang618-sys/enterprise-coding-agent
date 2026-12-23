# P0 并发保护 + 可取消 · 合并记录

> 关联验证报告：`docs/P0_CONCURRENCY_CANCEL_VALIDATION.md` v1.0  
> 关联规格：`spec.md` v1.0.0-clarified  
> 日期：2026-12-13  

---

## 1. 合并裁决

| 项 | 内容 |
|---|---|
| **裁决** | **有条件允许合并**（Conditional Merge） |
| **不得对外宣称** | 「Spec AC-1～AC-11 全部端到端通过」 |
| **允许宣称** | 「进程内互斥/取消契约与 Store/API 接线已实现并通过 `verify_run_control`；E2E 人工项见待办」 |
| **阻塞全绿的项** | AC-6、AC-10、AC-11（及建议 L5/L7/L8/L10）未完成联调勾选 |
| **SDD 回流** | 无需回 Clarify / Plan / Tasks；剩余工作属联调与环境 |

---

## 2. 变更范围（相对本功能）

| 类别 | 路径 |
|---|---|
| 核心 | `agent/core/run_control.py`（新增） |
| Runtime / Streaming | `agent/core/runtime.py`、`agent/core/streaming_runtime.py` |
| Store | `agent/store/sqlite_store.py`（`cancelled`、`reconcile_stale_runs`） |
| API | `agent/api/dashboard_routes.py`（409、cancel、disconnect、删除前取消） |
| 启动 | `agent/app.py`（stale reconcile） |
| 前端 | `ui/src/stores/agent.js`、`ui/src/api/sse.js`（及停止按钮既有 UI） |
| 验证 | `scripts/verify_run_control.py`、`docs/P0_CONCURRENCY_CANCEL_*.md` |
| SDD | `spec.md`、`plan.md`、`tasks.md`、`constitution.md`（既有） |

---

## 3. 验收摘要（合并前勾选）

| Spec 项 | 合并前状态 |
|---|---|
| AC-1～5、7、8（Registry/Store） | ☑ 自动通过 |
| AC-9（不远程回滚） | ☑ 源码审查通过 |
| AC-6 停止→已取消 | ☐ 待联调 L3 |
| AC-10 409 不转圈 | ☐ 待联调 L1 |
| AC-11 断连按取消 | ☐ 待联调 L9 |
| BR-T4 / A7 等待确认 | ☐ 建议联调 L8 |
| 删除中会话 | ☐ 建议联调 L10 |

联调步骤：`docs/P0_CONCURRENCY_CANCEL_LOCAL_CHECKLIST.md`。

---

## 4. 测试门禁执行情况

| 门禁 | 结果 |
|---|---|
| `python3 scripts/verify_run_control.py` | **PASS**（2026-12-13） |
| 仓库全量 `scripts/verify_*.py` | 本机 **1 PASS / 1 FAIL(skills 无关) / 23 SKIP(缺依赖)** |
| 人工联调签字 | **未完成** |

**建议合并后 CI/本地 Windows 课程环境补跑**：全量 verify + 清单 P0 必须项。

---

## 5. 已知限制（写入发布说明）

1. **单进程**互斥；多 Worker / 多机不在本规格范围。  
2. 取消为**协作式**：已发起的外部命令可能跑完当前步，但不会再开下一步。  
3. 取消**不**自动 `git reset`、**不**关远程 PR（A5 / AC-9）。  
4. 前端 `streaming` 为辅助；**权威互斥在后端 409**。  
5. 进程崩溃后残留 `running` 由启动时 `reconcile_stale_runs` 标为 `failed`（非 `cancelled`）。

---

## 6. 合并检查单（执行人填写）

- [ ] 已阅读验证报告 v1.0 结论  
- [ ] `verify_run_control.py` 在目标环境 PASS  
- [ ] 无误提交 `.env` / token / 密钥  
- [ ] PR/提交说明引用本合并记录与「有条件」裁决  
- [ ] （推荐）联调 L1/L3/L5/L9 勾选后更新验证报告为「全绿」再去掉条件  

| 字段 | 填写 |
|---|---|
| 目标分支 | |
| 合并人 | |
| 合并时间 | |
| Commit / PR | |
| 是否已去条件化 | ☐ 是 / ☑ 否（当前） |

---

## 7. 签字

| 角色 | 姓名 | 日期 | 意见 |
|---|---|---|---|
| Implement | | | T1–T14 已落地 |
| Validate | Auto / 代理 | 2026-12-13 | 有条件通过，见报告 |
| 合并审批 | | | |
