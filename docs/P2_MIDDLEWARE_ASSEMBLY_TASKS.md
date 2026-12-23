# TASKS：Middleware 可配置装配（按 task_kind）

> 文档类型：SDD · 第 5 步 Tasks  
> 功能代号：P2-Middleware-Configurable-Assembly  
> 版本：v1.0.1  
> 更新日期：2026-12-13  
> 依据：`plan.md` v1.1.0、`spec.md` v1.0.0-clarified、`constitution.md`  
> 状态：Implement 已完成（T1–T7 验证通过）  
> 上一功能 Tasks：`docs/P1_LANGFUSE_TRACE_TASKS.md`

---

## 0. 执行红线

1. 只实现 `plan.md` v1.1.0（D1–D17）；禁止 YAML 配置、禁止挂 Langfuse/streaming 限额进 REGISTRY。  
2. **单任务修改文件数 ≤ 3**。  
3. 依赖为 **DAG**，无环。  
4. 未要求则不擅自 commit。  
5. 有歧义先问，严禁猜测。  
6. 生产 `TASK_KIND_OVERRIDES` 保持 `{}`；差异化仅在 verify 中 monkeypatch。

### 0.1 三项质检结论（v1.0.1）

| 检查项 | 结论 | 说明 |
|---|---|---|
| 每项含计划依据、依赖、文件范围、完成标准、验证命令 | **通过** | T1–T7 齐全；字段统一为「文件范围」 |
| 依赖有向无环 | **通过** | T1→T3→T4→T5→T6→T7；T2→T4；T6 依赖 T5（包导出）；无环 |
| 技术方案可追溯 spec/plan | **通过** | 见 §2；已去掉 T5/T6「或」双轨措辞 |

### 0.2 任务总览（DAG）

```text
T1 settings ──► T3 registry ──┐
                               ├──► T4 assembly ──► T5 __init__ ──► T6 server ──► T7 verify
T2 registry_config ────────────┘         (T7 亦依赖 T4；T6 另依赖 T1)
```

| ID | 任务名称 | 文件数 | 依赖 |
|---|---|---|---|
| T1 | settings 迁入模型调用限额常量 | 1 | — |
| T2 | 默认装配声明表与空覆盖 | 1 | — |
| T3 | REGISTRY 工厂表 | 1 | T1 |
| T4 | resolve_entries / build_middleware_chain | 1 | T2, T3 |
| T5 | middleware 包导出装配 API | 1 | T4 |
| T6 | get_agent 改走装配入口 | 1 | T1, T4, T5 |
| T7 | verify_middleware_assembly 契约脚本 | 1 | T4, T5, T6 |

---

## 1. 任务明细

### T1

**任务名称：** settings 迁入模型调用限额常量  

**计划依据：** `plan.md` D11；§3.1  

**依赖任务：** 无  

**文件范围：**  
- `agent/core/settings.py`  

**实施内容：**  
1. 新增 `MODEL_CALL_RECURSION_LIMIT`，默认 **5000**（可用 `_parse_positive_int` 读同名环境变量，非法回退 5000）。  

**完成标准：**  
- `from agent.core.settings import MODEL_CALL_RECURSION_LIMIT` 且默认值为 5000。  

**验证命令：**  
```bash
python3 -c "from agent.core.settings import MODEL_CALL_RECURSION_LIMIT; assert MODEL_CALL_RECURSION_LIMIT==5000; print('T1 ok')"
```

**禁止扩展范围：** 不改 Langfuse/上下文预算等其它常量语义；不改 server（留给 T6）。  

---

### T2

**任务名称：** 默认装配声明表与空覆盖  

**计划依据：** `plan.md` D1、D2、D3、D8；§3.4  

**依赖任务：** 无（可与 T1 并行）  

**文件范围：**  
- `agent/core/middleware/registry_config.py`（新建）  

**实施内容：**  
1. 在本文件定义并导出：`ConfigEntry(name, enabled, order)`、`ConfigOverride(name, enabled=None, order=None)`（frozen dataclass）；`DEFAULT_ENTRIES` 为 D2 八项且全部 `enabled=True`；`TASK_KIND_OVERRIDES: dict[str, list[ConfigOverride]] = {}`。  
2. 文件顶部注释：Future tenant > task_kind > default（D14/§3.6）。  

**完成标准：**  
- 默认八项名称与 order 与 D2 一致；安全四件套 enabled=True；`TASK_KIND_OVERRIDES == {}`。  

**验证命令：**  
```bash
python3 -c "from agent.core.middleware.registry_config import DEFAULT_ENTRIES, TASK_KIND_OVERRIDES; assert TASK_KIND_OVERRIDES=={}; names=[e.name for e in DEFAULT_ENTRIES]; assert names==['context_injection','message_sanitize','tool_sanitize','context_budget','summarization','model_call_limit','tool_error','memory_update']; assert all(e.enabled for e in DEFAULT_ENTRIES); print('T2 ok')"
```

**禁止扩展范围：** 不写 resolve/build；不往 overrides 塞生产差异。  

---

### T3

**任务名称：** REGISTRY 工厂表  

**计划依据：** `plan.md` D11、D12、§3.3  

**依赖任务：** T1  

**文件范围：**  
- `agent/core/middleware/registry.py`（新建）  

**实施内容：**  
1. 实现 `REGISTRY: dict[str, Callable]`，键为 D1 八名；值签名 `(ctx: Any) -> middleware实例`，行为严格按 plan §3.3；从 `ctx.backend` / `ctx.main_model` / `ctx.agent_backend` 取值。  
2. `model_call_limit` 使用 `from agent.core.settings import MODEL_CALL_RECURSION_LIMIT`。  
3. **禁止** `import agent.server`。  
4. 提供 `get_factory(name: str)`：未知名抛 `KeyError`（由 T4 转为 `MiddlewareAssemblyError`）。  
5. **不**在本文件定义 `BuildContext`（留给 T4 `assembly.py`）。  

**完成标准：**  
- `REGISTRY` 含且仅含 D1 八键；模块可 import；不 import server。  

**验证命令：**  
```bash
python3 -c "from agent.core.middleware.registry import REGISTRY; assert set(REGISTRY)=={'context_injection','message_sanitize','tool_sanitize','context_budget','summarization','model_call_limit','tool_error','memory_update'}; import inspect; assert 'agent.server' not in inspect.getsource(__import__('agent.core.middleware.registry', fromlist=['x'])); print('T3 ok')"
```

**禁止扩展范围：** 不实现 resolve；不注册 Langfuse/streaming。  

---

### T4

**任务名称：** resolve_entries / build_middleware_chain  

**计划依据：** `plan.md` D4–D9、D14、D16；§3.2  

**依赖任务：** T2、T3  

**文件范围：**  
- `agent/core/middleware/assembly.py`（新建）  

**实施内容：**  
1. 定义 `BuildContext`、`MiddlewareAssemblyError`；`MiddlewareEntry = ConfigEntry`（别名，不另建字段）。  
2. `resolve_entries(task_kind, *, tenant_id=None) -> list[MiddlewareEntry]`：tenant_id 非空 → debug 忽略；默认表禁重名；覆盖后者胜 + warning；未知名（相对 REGISTRY）→ `MiddlewareAssemblyError`；排序 order 升序 + name 字典序。  
3. `build_middleware_chain(*, task_kind, backend, main_model, agent_backend) -> list`：resolve → 对 disabled 打 D8 `middleware_disabled` 日志 → 对 enabled 调工厂 → info 清单日志 D9。  
4. 导出上述公共符号供 T5。  

**完成标准：**  
- 默认 `resolve_entries("coding")` 名序列 == D2；未知名抛错；可关闭某项后启用列表变短。  

**验证命令：**  
```bash
python3 -c "from agent.core.middleware.assembly import resolve_entries, MiddlewareAssemblyError; n=[e.name for e in resolve_entries('coding') if e.enabled]; assert n==['context_injection','message_sanitize','tool_sanitize','context_budget','summarization','model_call_limit','tool_error','memory_update'];
import agent.core.middleware.registry_config as cfg
from agent.core.middleware.registry_config import ConfigOverride
cfg.TASK_KIND_OVERRIDES['qa']=[ConfigOverride('context_budget', enabled=False)];
n2=[e.name for e in resolve_entries('qa') if e.enabled]; assert 'context_budget' not in n2; cfg.TASK_KIND_OVERRIDES.clear();
try:
  cfg.TASK_KIND_OVERRIDES['x']=[ConfigOverride('no_such_mw', enabled=True)]; resolve_entries('x'); raise SystemExit('should fail')
except MiddlewareAssemblyError: cfg.TASK_KIND_OVERRIDES.clear(); print('T4 ok')"
```

**禁止扩展范围：** 不改 server；不写 verify 脚本。  

---

### T5

**任务名称：** middleware 包导出装配 API  

**计划依据：** `plan.md` D17  

**依赖任务：** T4  

**文件范围：**  
- `agent/core/middleware/__init__.py`  

**实施内容：**  
1. 在现有惰性 `__getattr__` / `__all__` 模式上**增加**导出：`build_middleware_chain`、`resolve_entries`、`MiddlewareAssemblyError`（与现有六个 Middleware 类导出方式一致，不改为顶层 eager import 全量加载）。  
2. 保留既有六个 Middleware 类的惰性导出，避免破坏现有 import。  

**完成标准：**  
- `from agent.core.middleware import build_middleware_chain, resolve_entries, MiddlewareAssemblyError` 成功。  

**验证命令：**  
```bash
python3 -c "from agent.core.middleware import build_middleware_chain, resolve_entries, MiddlewareAssemblyError; print('T5 ok', build_middleware_chain, resolve_entries, MiddlewareAssemblyError)"
```

**禁止扩展范围：** 不改装配算法；不改 server。  

---

### T6

**任务名称：** get_agent 改走装配入口  

**计划依据：** `plan.md` D10、D11；§3.5；AC-10  

**依赖任务：** T1、T4、T5  

**文件范围：**  
- `agent/server.py`  

**实施内容：**  
1. `middleware=` 改为 `build_middleware_chain(task_kind=..., backend=..., main_model=..., agent_backend=...)`（从 `agent.core.middleware` 或 `assembly` 导入均可，**锁定：从 `agent.core.middleware` 导入**以覆盖 D17）。  
2. 删除 `create_deep_agent(...)` 内完整八件套字面量列表。  
3. 删除 `server.py` 内 `MODEL_CALL_RECURSION_LIMIT = 5000` 硬编码；改为 `from agent.core.settings import MODEL_CALL_RECURSION_LIMIT`（若本文件仍有引用）；**不得**再定义第二份默认值。  
4. 清理仅因字面量列表而多余的中间件类 import。  

**完成标准：**  
- 源码含 `build_middleware_chain`；`create_deep_agent` 调用处无八类中间件字面量并列构造 list。  
- server 使用 settings 的限额常量。  

**验证命令：**  
```bash
python3 -c "from pathlib import Path; t=Path('agent/server.py').read_text(); assert 'build_middleware_chain' in t; assert 'ContextInjectionMiddleware()' not in t.split('create_deep_agent')[-1].split('skills=')[0]; assert 'MODEL_CALL_RECURSION_LIMIT' in t; print('T6 ok')"
```

**禁止扩展范围：** 不改 permissions/skills/subagents；不改前端。  

---

### T7

**任务名称：** verify_middleware_assembly 契约脚本  

**计划依据：** `plan.md` §6；D15；AC-1～7、9、10  

**依赖任务：** T4、T5、T6  

**文件范围：**  
- `scripts/verify_middleware_assembly.py`（新建）  

**实施内容：**  
实现 plan §6 全部 6 条断言，失败非零退出：  
1. coding 默认名序列 == D2  
2. monkeypatch qa 关 `context_budget` → 启用清单无之  
3. 未知名 → `MiddlewareAssemblyError`  
4. planning 两次 resolve 序列相等  
5. 默认 build 实例数 == 8（假 ctx：SimpleNamespace）  
6. server 源码含 `build_middleware_chain` 且无硬编码八件套字面量块  

**完成标准：**  
- `python3 scripts/verify_middleware_assembly.py` 打印 ALL PASS。  

**验证命令：**  
```bash
python3 scripts/verify_middleware_assembly.py
```

**禁止扩展范围：** 不改生产 overrides；不要求真实模型。  

---

## 2. 覆盖追溯

| Plan / Spec | 任务 |
|---|---|
| D11 settings 限额 | T1 |
| D1–D3 声明表 | T2 |
| D11/§3.3 REGISTRY | T3 |
| D4–D9/D14/D16 assembly | T4 |
| D17 导出 | T5 |
| D10 server | T6 |
| D15 契约 | T7 |
| AC-1～10 | T7 + 上表 |

---

## 3. 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0.0 | 2026-12-13 | 首版 T1–T7；八项固定字段；单任务 ≤3 文件 |
| v1.0.1 | 2026-12-13 | 三项质检：字段改「文件范围」；去掉 T5/T6 双轨；T6 锁定从 middleware 包导入 |
