# LX-AICODING 产品需求文档（PRD）大纲

> 文档类型：PRD Outline  
> 产品名称：LX-AICODING  
> 产品形态：基于 Harness 架构的 Gitee Coding Agent（教学可交付 + 可私有化扩展）  
> 版本：v0.2.0  
> 更新日期：2026-12-13
> 主要依据：当前仓库实现 +《基于Harness架构的AI Coding项目》课程讲义  

---

## 1. 文档说明

### 1.1 目的

明确 LX-AICODING 的产品定位、Harness 工程边界、核心链路、功能/非功能要求、验收标准与演进路线，作为产品、研发、教学与面试表达的共同基线。

### 1.2 产品原则（来自课程总论）

本产品**不是**「如何调用一次大模型」，而是：

> 一个真实 Agent Coding 项目的工程化搭建与可运行交付。

核心交付是 **Agent Harness**（工程外壳），而不是单轮聊天 Demo。

### 1.3 适用范围

- DeepAgents Harness：Model / Tools / Prompt / Middleware / Backend / Permissions / Skills / Memory / SubAgents / Streaming / Persistence
- FastAPI 服务外壳 + Vue Dashboard
- Gitee 仓库协作、PR、Review 闭环
- 本地受控工作区（可演进到沙箱 / Worker 集群）
- 课程教学、工程演示、后续中台化扩展

### 1.4 关联文档 / 资料

| 资料 | 用途 |
|---|---|
| 《基于Harness架构的AI Coding项目》PDF | Harness 架构、模块职责、亮点与面试口径 |
| `README.md` | 启动、接口、数据与验证入口 |
| `docs/LX_AICODING_COURSE_REBUILD_PLAN.md` | 课程版范围边界 |
| `docs/LX_AICODING_AGENT_CORE_COURSE.md` | Agent 核心教学主线 |
| `docs/LX_AICODING_CODE_REVIEWER_SUBAGENT.md` | Reviewer 子 Agent |
| `docs/LX_AICODING_AGENT_RUNTIME_STREAMING.md` | V3 流式与 SSE |
| `docs/LX_AICODING_*_DEPLOYMENT*.md` | 部署与运维 |

### 1.5 术语

| 术语 | 含义 |
|---|---|
| Agent | 模型在循环中调用工具直至任务完成 |
| Harness | 包在模型外的工程外壳：prompt、tools、middleware、memory、filesystem、streaming、permissions 等 |
| DeepAgents | 本项目选用的 Harness 框架（对比：Claude Agent SDK / OpenAI Agent SDK / AgentScope） |
| Runtime | 决定「本轮任务怎么跑」的调度层（`runtime.py`） |
| Backend | Agent 与本地文件系统/命令执行之间的受控代理（`LocalShellBackend`） |
| SubAgent | 主 Agent 委派的专业子智能体（`general_purpose` / `code_reviewer`） |
| Skill | 给 Agent 看的操作手册（非 Python 工具） |
| Checkpoint | LangGraph 会话状态恢复（聊天历史 / thread state） |
| Business Store | 产品业务库：任务、run、事件、PR、findings、repo mapping |
| Repo Memory | 仓库级长期工程记忆（跨会话） |
| Raw Event | DeepAgents/LangGraph 原生运行事件 |
| Run Event | 项目落库后供前端展示的业务步骤事件 |
| HITL | Human-in-the-loop：先方案、后确认、再编码 |

---

## 2. 产品概述

### 2.1 一句话定位

LX-AICODING 是一个围绕 Gitee 仓库构建的工程化 AI Coding Harness：通过多层意图识别、受控文件后端、非单例动态装配、仓库记忆、SubAgent 分工与 DeepAgents V3 + SSE 可观测链路，完成「方案 → 确认 → 编码 → 测试 → PR → 审查 → 修复」闭环。

### 2.2 产品愿景

把 AI Coding 从「会调工具的聊天机器人」升级为：

- **入口可控**：任务类型分流 + HITL 确认门控  
- **执行可治理**：权限、中间件、运行限额、错误恢复  
- **过程可观测**：todo / 文本 / 子 Agent / 错误事件实时可见  
- **状态可恢复**：checkpoint（会话）+ store（业务）+ repo memory（仓库）  
- **架构可扩展**：本地 SQLite → Redis/PostgreSQL/Worker 集群  

### 2.3 解决的问题

| 问题 | 产品解法 |
|---|---|
| 只调一次模型解决不了真实研发 | Agent Loop + Harness（计划/工具/观察/修复/验证） |
| 模型直接改代码不安全 | 项目源码与 Agent 工作区分离 + Backend/Permissions |
| 任务类型混乱导致误改 | L1 意图分类 + coding 强制先 planning |
| 边写边审、自我放水 | 主 Agent 实现 + `code_reviewer` 只读审查 |
| 工具乱参/失败导致整轮崩 | Middleware 矩阵 + 可恢复 ToolMessage |
| Agent 长时间失控 | 按任务类型的工具次数/时长限额 |
| 过程黑盒 | Raw Event → 业务事件 → 队列 → POST SSE |
| 会话与业务状态纠缠 | Checkpoint / Business Store / Repo Memory 三分层 |
| 记忆断层（每轮从零分析仓库） | 仓库级记忆注入与成功后回写 |
| 单例 Agent 规则互相污染 | 非单例动态装配 + 外部持久化承载状态 |
| 教学与工程脱节 | 完整主链路可跑通，核心模块可课堂手写 |

### 2.4 非目标（当前课程 / MVP 明确弱化）

- 完整多租户 SaaS / 企业 IAM
- Slack / Linear 等外部协作入口
- 远程沙箱作为第一版必选项（架构预留）
- Gitee Webhook 自动触发（第一版网页触发）
- 完整 GitHub App 生产能力
- 生产级 cron / analyzer 全套流水线
- 前端 WebSocket 双向协作编辑

### 2.5 框架选型说明（产品决策）

可选 Harness 框架：DeepAgents / Claude Agent SDK / OpenAI Agent SDK / AgentScope。  

**本产品当前选型：DeepAgents**，原因是其内置 filesystem、task planning、subagent、memory、skills、streaming，更贴近 Coding Agent 工程需求。

---

## 3. 目标用户与场景

### 3.1 目标用户

| 角色 | 诉求 |
|---|---|
| 学员 / Agent 工程师 | 掌握 Harness 工程化：Loop、Backend、Middleware、Memory、Streaming、Persistence |
| 讲师 / 课程运营 | 可分章节讲解、可演示、可验收 |
| 个人开发者 / 小团队 | 对 Gitee 仓库做辅助开发、PR、Review |
| 平台 / 中台演进方 | 可从单机演进到 Worker + Redis + PostgreSQL |
| 面试表达场景 | 能讲清痛点、方案、工程价值（见第 15 章亮点） |

### 3.2 核心使用场景

1. **开发实现（coding）**：改代码 → 最小测试 → commit/push → 开/复用 Gitee PR  
2. **先方案后编码（HITL）**：coding 需求强制先 planning → 用户确认/修订 → 再实施  
3. **仓库分析 / 问答**：只读理解结构、回答问题  
4. **工作区查询 / 仅同步**：列出 projects、仅 git pull（可不调模型）  
5. **代码审查（review）**：PR/diff → findings → 中文报告 →（确认后）发 PR 评论  
6. **审查后修复闭环**：findings → 修复方案 → 确认 → coding  
7. **多轮续聊**：同 thread 恢复；换会话仍可借 repo memory 延续仓库上下文  

### 3.3 用户旅程（主路径）

```text
打开 Dashboard
  -> 填写/选择 Gitee 仓库
  -> 输入自然语言任务
  -> L1 意图分类 + runtime 分支决策
  -> coding 且无已确认方案：强制 planning，进入 awaiting_approval
  -> 用户确认实施 / 修订方案
  -> 动态装配 DeepAgent（Prompt/权限/SubAgent/Skill）
  -> 受控工作区读写与命令执行
  -> 测试验证 -> commit/push -> 开 PR
  -> （可选）委派 code_reviewer
  -> SSE 实时展示 todo / 文本 / 步骤 / 结果
  -> coding 成功后回写仓库记忆
  -> 会话历史可从 checkpoint 再次打开
```

---

## 4. 产品目标与成功指标

### 4.1 产品目标

1. 打通「网页任务 → 受控 Agent → Gitee PR」端到端主链路  
2. 落地多层意图识别与 HITL 门控  
3. 实现与审查职责分离，findings 可结构化落库与回流  
4. 过程可观测：DeepAgents V3 raw events → 业务 SSE  
5. 状态三分层清晰：Checkpoint / Business Store / Repo Memory  
6. 适合课程交付，并为 Worker 化高并发预留架构  

### 4.2 建议成功指标

| 指标 | 说明 |
|---|---|
| E2E 成功率 | 测试仓「改代码 + 测试 + PR」可重复跑通 |
| 误改率 | 只读任务不产生 unintended commit/push |
| HITL 合规率 | coding 无确认方案时必须先 planning |
| Review 质量 | findings 文件/行号可校验；报告可发 PR 评论 |
| 会话可恢复性 | 刷新后历史从 checkpoint 正确展示 |
| 过程可见性 | todo_delta / text_delta / done 正常收尾 |
| 运行可控性 | 超限任务被限额器中断并返回可读错误 |
| 教学可交付性 | health / verify / 日志 / 文档齐全 |

---

## 5. 功能需求大纲

### 5.1 会话与 Dashboard

- [ ] `/me`、`/options` 初始化用户与模型配置
- [ ] threads 列表 / 详情 / 删除（同步清理 store + checkpoint）
- [ ] 新建会话流式发送；已有会话追加一轮
- [ ] 仓库支持完整 URL 与 `owner/repo` 简写；默认演示仓兜底
- [ ] 实时流中只推 thread 元信息，不覆盖前端本轮消息列表
- [ ] 用户消息尽早 `user_message` 回显；`done` 结束本轮 streaming

### 5.2 多层意图识别与 Runtime 调度

#### 5.2.1 四层决策（产品核心能力）

| 层级 | 职责 | 产物 |
|---|---|---|
| L1 用户输入分类 | planning/coding/review/qa/sync/inspect 等 | `task_kind` |
| L2 主 Agent 转交 | 是否委派 SubAgent / 走 Skill / 走工具 | 委派决策 |
| L3 任务计划拆解 | `write_todos` 结构化清单 | 前端 todo |
| L4 步骤级动作决策 | 读哪些文件、是否补测、何时提交 PR | 工具调用序列 |

#### 5.2.2 L1 分类方案

- [ ] 小规模 LLM 语义分类 + 规则兜底/强约束
- [ ] 高确定性场景规则优先：确认实施、pull、workspace 列表、PR 审查链接等
- [ ] 分类失败/非法结果回退规则，避免误入 coding

#### 5.2.3 Runtime 分支

- [ ] `inspect`：工作区 projects 列表（可不调模型）
- [ ] `sync`：仅 git pull（可不调模型；含 FETCH_HEAD 重试等本地兼容）
- [ ] `planning`：只读生成可确认技术方案，并归档到 `data/plans/`
- [ ] `coding`：无已确认方案时强制转 planning
- [ ] 确认实施：从 checkpoint 取上一版可确认方案，恢复原始需求后进入 coding
- [ ] 方案修订：基于上一版方案生成完整新版方案
- [ ] `review` / `qa` / `analysis`：只读链路与对应权限

### 5.3 Prompt / Skills / 用户输入分工

Prompt 是**运行规约**，不是文案：

| 信息源 | 负责内容 |
|---|---|
| `prompt.py` | 稳定规则：中文输出、Gitee 限制、虚拟路径、任务类型规则 |
| Middleware | 运行时上下文：仓库记忆注入等 |
| Skills | 专项流程手册：实施 / 审查 / 冷启动分析 |
| 用户输入 | 本轮目标 |

要求：

- [ ] 四类信息不要混进一个超长系统提示词
- [ ] planning 必须输出可读、完整、可确认方案，不直接改代码
- [ ] coding 强调闭环：定位 → 记忆 → 任务清单 → 最小改动 → 测试 → 修复 → 提交/PR → 总结

### 5.4 AI Coding 主链路

- [ ] clone/定位仓库到受控 `projects/`
- [ ] 虚拟路径文件读写 + `execute`（git/测试/构建）
- [ ] 按 skill 小步修改，避免全仓反复扫描
- [ ] 最小相关测试优先；失败后围绕堆栈修复
- [ ] commit / push / `open_gitee_pull_request`（可复用已有 PR）
- [ ] 最终总结：修改清单、测试结果、分支、PR 地址

### 5.5 SubAgent 与专业分工

#### 5.5.1 主 Agent

- 流程编排、任务分类衔接、用户确认、编码实施、修复闭环

#### 5.5.2 `general_purpose` 子 Agent

- [ ] 作为只读分析助手，降低主 Agent 上下文压力
- [ ] 显式覆盖默认 general-purpose，并加权限控制
- [ ] 不作为可随意写代码的第二开发者

#### 5.5.3 `code_reviewer` 子 Agent

- [ ] 读取 PR 上下文 / 审查规则 / 本地 diff
- [ ] 只记录真实风险；校验 finding 文件与行号
- [ ] `add_review_finding` / `list_review_findings`
- [ ] 输出中文审查报告；默认不改文件、不 commit/push/开 PR
- [ ] 用户确认后，可由主 Agent `publish_gitee_pr_comment`
- [ ] findings 落业务 Store（非 checkpoint）
- [ ] 支持「实现 → PR → 审查 → findings → 修复方案 → 再 coding」闭环

共享与隔离：

| 共享 | 独立 |
|---|---|
| 文件后端、checkpointer、store、config | 工具、中间件、权限、state、skills、提示词、模型 |

### 5.6 自定义工具

DeepAgents 已提供文件/命令工具；自定义工具补齐业务能力：

| 工具/模块 | 产品能力 |
|---|---|
| `open_gitee_pull_request` | 创建/复用 Gitee PR |
| `publish_gitee_pr_comment` | 发布审查评论 |
| `web_search` | 智谱搜索：第三方文档/外部资料/错误背景 |
| `fetch_url` | 读取公开 URL；HTML→Markdown/文本 |
| Reviewer 工具集 | PR 上下文、diff 摘要、finding 位置校验、增删查 findings |
| `runtime_context` | 工具读取 thread_id / task_kind / 只读状态 |

安全要求：

- [ ] `fetch_url` 必须经 `safe_http`：防 SSRF、内网、DNS rebinding、重定向校验
- [ ] Gitee token 脱敏；错误信息脱敏
- [ ] 工具通过 `get_config()` 拿运行上下文，禁止靠全局变量猜线程

### 5.7 本地工作区与 LocalShellBackend

#### 5.7.1 源码与工作区分离

| 路径角色 | 说明 |
|---|---|
| 项目源码目录（如 `LX_AICoding`） | Agent 项目本身，禁止被 Agent 误改 |
| `AI_WORKSPACE_ROOT`（如 `E:\ai_workspace`） | Agent 操作用户代码的唯一工作区 |

#### 5.7.2 虚拟目录语义

- `/projects`：克隆的业务仓库  
- `/skills`：运行时 skills  
- `/policies`：规范  
- `/reviews`：审查产物  
- `/memories`：仓库记忆虚拟入口  
- `/tmp`、`/runtimes`、`.secrets` 等  

#### 5.7.3 Backend 产品要求

- [ ] Backend 是安全代理，不是裸 `subprocess.run`
- [ ] 路径不可逃逸 `WORKSPACE_ROOT`
- [ ] 命令白名单 / Git 分支与 commit message 安全校验可配置
- [ ] Permissions（声明式文件权限）与 Backend（最终路径/命令安全）职责分离、不可互相替代
- [ ] planning / review 默认偏只读；coding 才放开写 `projects`

### 5.8 中间件矩阵与运行保护

中间件解决三类问题：**调用前安全**、**失败后恢复**、**运行规模可控**。

| 组件 | 层级 | 作用 |
|---|---|---|
| `SanitizeToolInputsMiddleware` | LangChain middleware | 清洗路径/URL/offset；危险参数拒绝为可恢复观察 |
| `ToolErrorMiddleware` | LangChain middleware | 异常→结构化 ToolMessage；脱敏；回写步骤 error 状态 |
| `ModelCallLimitMiddleware` | LangChain middleware | 模型调用/递归上限 |
| `ContextInjectionMiddleware` | LangChain middleware | 运行前注入仓库记忆 |
| `MemoryUpdateMiddleware` | LangChain middleware | 完成后兜底更新记忆 |
| `AgentRunLimitTracker` | 流式事件层（非 middleware 列表） | 整轮工具次数 + 总时长保险丝 |

按任务类型限额示例（可配置）：

| task_kind | 工具次数 | 秒数 |
|---|---:|---:|
| qa | 60 | 600 |
| inspect | 30 | 300 |
| sync | 40 | 300 |
| analysis / planning | 120 | 900 |
| coding | 300 | 1800 |

工程原则顺序：

1. 先纠正/拒绝错误参数  
2. 再执行真实工具  
3. 失败转成可恢复反馈，并修正前端步骤状态  
4. 流式层持续观察，防止长时间失控  

### 5.9 长期记忆与 Skills

#### 5.9.1 记忆分层

| 层 | 解决什么 | 不解决什么 |
|---|---|---|
| Checkpoint | 同 thread 会话连续 | 不等于把全部历史无裁剪塞进模型 |
| Repo Memory | 同仓库跨会话长期知识 | 不是聊天原文搬运 |
| Business Store | 任务/PR/findings/事件查询 | 不做 Agent 图状态恢复 |
| LangGraph Store | 记忆以虚拟文件暴露 | 不做关系型业务查询 |

Repo Memory 应写：项目结构、启动/测试方式、关键模块、已完成能力、最近分支/PR、技术决策、已知问题。  
不应写：大量工具噪声、临时推理、敏感密钥。

流程：

- [ ] 首次进入仓库：初始化记忆模板（不伪造事实）
- [ ] 运行前：ContextInjection 注入
- [ ] coding 成功后：runtime 主路径提炼回写；Middleware 兜底
- [ ] 回写前清洗压缩，避免污染长期记忆

#### 5.9.2 Skills（当前）

- [ ] `repo-bootstrap-analysis`：首次分析仓库方法论  
- [ ] `ai-coding-implementation`：复杂实施与 PR 收尾  
- [ ] `code-review`：审查方法论与禁止事项  
- [ ] 源码 skills 变更需同步到工作区 `skills/`，否则运行时读不到  

### 5.10 DeepAgent 工厂（非单例装配）

- [ ] 按请求/轮次 `get_agent(config)` 动态创建，不做全局单例 Agent 对象
- [ ] 可按 `task_kind` 装配不同 Prompt、permissions、tools、subagents、skills
- [ ] 状态外置：thread_id + checkpoint；repo_url + repo memory；统一工厂保证注入一致
- [ ] Agent 是轻生命周期执行器；backend / checkpoint / store 承载长期状态
- [ ] 合理设置 LangGraph `recursion_limit`，避免复杂任务中途被图步数切断

### 5.11 流式观测（DeepAgents V3 + POST SSE）

#### 5.11.1 为什么用 POST SSE 而不是 WebSocket

- 交互模式：用户提交一轮 → 服务端持续推送过程  
- SSE 基于 HTTP，与 FastAPI/Nginx 更易集成  
- 当前无强双向高频控制需求；取消可用 Abort/cancel 扩展  
- WebSocket 留作多人协作/实时终端等后续选项  

#### 5.11.2 事件链路

```text
DeepAgents stream_events(v3) raw events
  -> streaming_runtime 解析/合并/flush
  -> event_sink -> 队列（本地内存 / 未来 Redis Stream）
  -> FastAPI StreamingResponse (POST SSE)
  -> Vue 消费稳定业务事件
```

稳定业务事件（前端协议）：

- `user_message` / `message_start` / `text_delta`（常用 replace 模式）
- `todo_delta`（支持半截 JSON 提前解析）
- `run_event` / `thread_status` / `thread_done`
- `error` / `done`

要求：

- [ ] 前端不绑定 DeepAgents 原生协议  
- [ ] Agent 在后台线程跑，避免阻塞 async SSE  
- [ ] 文本按约 24 字符/换行 flush，兼顾实时与压力  
- [ ] raw event 与 run_events 分离：前者运行信号，后者产品步骤落库  

### 5.12 持久化与数据归属

原则：

> Checkpoint 服务 Agent 恢复；Store 服务产品展示与业务查询；聊天正文只认 checkpoint；运行中过程看 SSE；业务数据留 Store。

- [ ] `checkpoints.sqlite`：thread state / 可见历史  
- [ ] `store.sqlite`：threads、runs、run_events、PR、repo mapping、review_findings  
- [ ] `data/plans/`：技术方案 Markdown 归档  
- [ ] run_events 同 key 可重复写（in_progress → completed/error）  
- [ ] `record_event` 写失败不中断真实 Agent 任务  

### 5.13 配置、日志与验证

关键配置（大纲级）：

- 模型：`DEEPSEEK_*` / `MAIN_MODEL`
- Gitee：`GITEE_TOKEN` / API & Web Base
- 工作区：`AI_WORKSPACE_ROOT` / `LOCAL_SHELL_*`
- 数据与日志目录、Dashboard CORS/JWT（课程版）
- 运行保护：`AGENT_MAX_TOOL_CALLS` / `AGENT_MAX_SECONDS` 及 coding 专项
- 搜索：`ZHIPU_*`

运维能力：

- [ ] `backend-*.log` / `agent-runs-*.log` 轮转与保留天数  
- [ ] health 检查  
- [ ] verify：backend / streaming / middleware / gitee / plan workflow 等  
- [ ] E2E 仅允许测试仓  

### 5.14 部署形态（产品演进）

#### 5.14.1 本地 / 单机教学版

- FastAPI + 本地线程跑 Agent  
- SQLite + 内存队列 + LocalShellBackend  

#### 5.14.2 服务器集群版（To-Be，讲义已给出目标架构）

- Nginx → 多 ASGI（无状态）  
- Redis：任务队列 + 分布式锁 + 事件 Stream  
- PostgreSQL：统一业务状态  
- Agent Worker：长任务执行与横向扩展  
- 锁：`lock:thread:{id}`（会话串行）+ `lock:repo-write:{owner}/{repo}`（同仓写串行）  
- 容量参考（讲义口径）：约 3 Worker + 2 ASGI 时总并发约 170；同时 coding/review 约 20–30  

---

## 6. 信息架构与交互大纲

### 6.1 前端信息架构

```text
Dashboard
├─ 会话侧栏（threads）
├─ 仓库 / 模型等运行参数
├─ 对话与流式输出区（message_start / text_delta）
├─ 任务计划 / Todo（todo_delta）
├─ 运行步骤（run_event：工具/子Agent/错误）
└─ 结果区（分支、PR、审查摘要）
```

### 6.2 关键交互原则

1. 先回显用户消息，再流式展示过程  
2. 复杂开发必须 HITL：方案确认/修订后才改代码  
3. Review 与 Coding 文案、权限、输出形态可区分  
4. 错误可读中文；敏感信息脱敏；细节进日志  
5. 超限/失败必须能 `error` + `done` 正常收尾，避免前端一直转圈  

### 6.3 主要状态

| 状态 | 含义 |
|---|---|
| idle | 空闲 |
| running | 执行中 |
| awaiting_approval | 等待确认方案 |
| queued |（集群版）排队等待 Worker |
| finished / completed | 本轮完成 |
| error / failed | 失败 |
| pushed / pr_created | 后端阶段态（可映射前端 running/finished） |

---

## 7. 系统架构大纲

### 7.1 调用链（必须讲清的三件套）

```text
FastAPI Dashboard API
  -> runtime.py          # 决定本轮怎么跑
       -> server.py      # 装配 DeepAgent
       -> streaming_runtime.py  # 驱动运行并翻译 V3 事件
            -> event_sink
  -> SSE -> Vue
```

一句话：

> `runtime` 决策，`server` 装配，`streaming_runtime` 驱动与翻译。

### 7.2 Harness 组成

```text
create_deep_agent(...)
  ├─ Model（如 deepseek-v4-pro）
  ├─ Prompt（稳定规则）
  ├─ Tools（Gitee / search / fetch / reviewer...）
  ├─ LocalShellBackend + Permissions
  ├─ Middleware 矩阵
  ├─ Skills
  ├─ SubAgents
  ├─ Checkpoint
  └─ Store / Repo Memory（StoreBackend 虚拟文件）
```

### 7.3 关键边界

| 边界 | 约定 |
|---|---|
| `dashboard_routes` | 接住请求、推 SSE；不做任务策略与 Agent 装配 |
| `runtime` | 意图、HITL、分支、状态与记忆更新 |
| `server` | DeepAgent 工厂与权限/子 Agent 定义 |
| `streaming_runtime` | raw→业务事件、限额观察、flush |
| Backend vs Permissions | 最终执行安全 vs 声明式文件能力 |
| Checkpoint vs Store vs Repo Memory | 会话恢复 vs 业务查询 vs 仓库长期知识 |

---

## 8. 非功能需求大纲

### 8.1 安全（纵深防御）

- Prompt 只做行为引导，**不能**当唯一安全边界  
- 文件访问必须经受控 Backend；路径越界拒绝  
- 任务/SubAgent 差异化权限  
- SSRF 防护（fetch_url）  
- Secret / Token 脱敏；日志不落明文密钥  
- 可选演进：远程沙箱执行 + 健康检查/熔断  

### 8.2 可靠性

- 工具失败可恢复；前端步骤状态可收敛  
- 循环调用硬熔断（模型/工具次数、时长）  
- 事件写库失败不拖垮主任务  
- SSE 异常路径必须收尾  

### 8.3 性能与体验

- 文本与 todo 尽早流式出现（含半截 JSON 解析）  
- flush 策略平衡实时性与 SQLite/浏览器压力  
- 减少重复全仓分析（repo memory + skill）  

### 8.4 可维护性 / 可教学性

- 模块边界清晰，可按讲义章节讲解  
- 中间件横切，避免每个工具复制 try/except  
- 配置集中、文档与 verify 脚本齐全  

### 8.5 可扩展性

- 本地内存队列可替换 Redis Stream  
- SQLite 业务态可演进 PostgreSQL  
- ASGI 与 Agent Worker 可拆分扩容  
- 可持续增加安全审查 / 测试生成 / 部署检查等 SubAgent  

---

## 9. 数据与接口大纲

### 9.1 Dashboard API

```text
GET    /dashboard/api/me
GET    /dashboard/api/options
GET    /dashboard/api/threads
GET    /dashboard/api/threads/{thread_id}
POST   /dashboard/api/threads/stream-message
POST   /dashboard/api/threads/{thread_id}/stream-message
DELETE /dashboard/api/threads/{thread_id}
```

三类操作：读配置 / 读历史 / 跑任务（+ 删会话）。

### 9.2 核心数据实体

| 实体 | 存储 | 说明 |
|---|---|---|
| Thread / Messages | checkpoint | 可见聊天历史与会话恢复 |
| Thread / Run 元数据 | store | 仓库、状态、分支、PR 等 |
| Run Events | store | 产品步骤（可 upsert） |
| Review Findings | store | 结构化审查问题 |
| Repo Mapping | store | Gitee URL ↔ 本地 projects |
| Repo Memory | LangGraph Store（虚拟 `/memories`） | 仓库长期知识 |
| Plans | `data/plans/` | 技术方案归档 |

### 9.3 Store 记录层级

| API 概念 | 含义 |
|---|---|
| `upsert_thread` | 这个会话/任务是谁 |
| `record_run` | 这一次运行什么状态 |
| `record_event` | 运行中发生了哪些步骤 |

---

## 10. 里程碑与版本规划

### 10.1 As-Is（课程可交付）

- DeepAgents Harness 主链路 + 自定义 LocalShellBackend  
- 多层意图 / HITL planning→coding  
- Middleware 矩阵 + 运行限额  
- Gitee PR 工具链 + Reviewer SubAgent  
- Repo Memory + Skills  
- POST SSE + V3 raw event 翻译  
- SQLite checkpoint / business store  
- 本地启动、日志、verify、部署文档  

### 10.2 MVP 验收清单

1. 健康检查与前后端联通  
2. 测试仓 coding→测试→PR  
3. 无确认方案不得直接改代码  
4. 确认实施能衔接到上一版方案  
5. review 产出可校验 findings + 中文报告，且不误改代码  
6. 刷新后会话历史可恢复；业务步骤可追溯  
7. 工具失败/超限可恢复或可读中断  
8. verify 脚本与日志可定位问题  

### 10.3 To-Be

- P1：Redis Queue/Stream + thread/repo 锁 + Agent Worker  
- P1：PostgreSQL 统一业务态  
- P2：远程沙箱执行与熔断  
- P2：GitHub / Webhook  
- P2：Review 规则配置 UI / findings 专用面板  
- P3：Harness Eval、质量看板  
- P3：Agent 中台化（多插件 / FDE 交付方向）  

---

## 11. 风险与约束

| 风险 / 约束 | 影响 | 缓解 |
|---|---|---|
| L1 误判 task_kind | 误改或拒写 | LLM+规则；coding 强制 planning；只读权限 |
| 本地命令执行风险 | 主机受损 | Workspace 隔离 + permissions + sanitize |
| SSRF / 内网探测 | 安全事故 | safe_http 多层校验 |
| Agent 死循环 | 成本与卡死 | 限额器 + 错误恢复 + 前端 done |
| 单机 SQLite 多容器 | 状态不一致/锁冲突 | 集群版改 PG + Redis，禁止多容器共挂同一 SQLite 乱写 |
| 同仓并发写 | 冲突/脏工作区 | repo write lock（集群版） |
| 长上下文噪声 | 质量下降 | context engineering + repo memory 提炼 |
| 教学范围膨胀 | 主线失焦 | 非目标清单 + 分章节交付 |

---

## 12. 验收标准大纲

### 12.1 功能

- 自然语言开发任务可在测试仓产出可访问 PR  
- HITL：确认/修订方案流程正确  
- 只读任务无 unintended 提交  
- Review findings 可校验、可回流修复  
- SSE 事件协议稳定，异常可收尾  

### 12.2 质量

- 关键 verify 通过；E2E 仅测测试仓  
- 失败可在 `logs/` 定位到工具/Git/Gitee 步骤  

### 12.3 文档 / 教学

- README 可独立启动  
- PRD 与讲义模块映射一致（见附录）  
- 能按「痛点→方案→工程价值」讲清 8 大亮点  

---

## 13. 产品亮点大纲（对外/面试口径摘要）

1. **多层意图识别与分层任务决策**（入口可控、过程可追踪、易扩展）  
2. **L1：小模型语义分类 + 规则强约束**（智能与可控平衡）  
3. **仓库级记忆文件**（解决记忆断层，降低重复分析与 token）  
4. **写代码与审查拆成不同 SubAgent**（职责/权限/输出分离，形成闭环）  
5. **自定义 Backend 权限控制**（虚拟路径网关，不靠 Prompt 保安全）  
6. **中间件矩阵治理 Tool 调用**（参数预防、错误恢复、限额、可观测）  
7. **非单例 Agent 动态装配**（弹性装配 + checkpoint/repo memory 保连续）  
8. **消息队列 + SSE 流式输出**（解耦执行与传输，预留 Redis Stream）  

补充决策口径：

- 安全 = 纵深防御（Backend/权限/中间件/脱敏/可选沙箱）  
- SSE 优于当前阶段 WebSocket  
- 高并发 = Web 无状态 + Worker 队列化 + 锁 + 统一状态存储  

---

## 14. 待确认问题（Open Questions）

1. 主受众优先级：教学交付 vs 小团队日用 vs 中台化？  
2. 默认模型与多模型切换产品策略？  
3. 方案确认是否需要独立 Approve UI，还是继续聊天确认？  
4. findings 是否做前端专用面板？  
5. To-Be 优先顺序：Worker/Redis，还是沙箱，还是 GitHub/Webhook？  
6. 集群版容量目标与限流策略如何产品化呈现？  
7. 是否单独立项「Harness Agent 中台」（插件化 / FDE）？  

---

## 15. 附录

### 15.1 讲义章节 ↔ 产品模块映射

| 讲义章节 | PRD / 产品模块 |
|---|---|
| 项目总览与目录 | 架构边界、模块职责 |
| 全局配置与依赖 | 配置、日志、限额 |
| 本地工作区与 Backend | 安全工作区、虚拟路径 |
| 自定义工具 | Gitee / Search / Fetch / Reviewer |
| 中间件 | 中间件矩阵与运行保护 |
| Prompt 与任务分类 | HITL、L1–L4 意图 |
| Store 与 Checkpoint | 数据归属 |
| 长期记忆与 Skills | Repo Memory / Skills |
| DeepAgent 工厂 | 非单例装配、Permissions、SubAgent |
| Reviewer 子 Agent | 审查闭环 |
| FastAPI / SSE | 服务外壳与实时协议 |
| Runtime 调度 | 任务分支与确认门控 |
| V3 流式 | raw event 翻译与前端事件 |
| 并发方案 | 集群 To-Be |
| 经验模板与面试题 | 产品亮点与验收口径 |

### 15.2 推荐目录职责

```text
agent/app.py, server.py, prompt.py   入口 / 工厂 / 运行规约
agent/core/                          runtime、streaming、intent、middleware、memory
agent/backends/                      LocalShellBackend、workspace、permissions
agent/tools/                         Gitee / search / fetch / reviewer / safe_http
agent/api/                           FastAPI、Dashboard SSE 适配
agent/store/                         业务 SQLite Store
agent/skills/                        流程型 Skill 源
agent/memory/                        工作区记忆说明
ui/                                  Dashboard
data/                                checkpoint / store / plans
logs/                                backend / agent-runs
scripts/                             启动、停止、verify
```

### 15.3 修订记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v0.1 | 2026-05-13 | 基于仓库现状整理首版大纲 |
| v0.2 | 2026-05-13 | 依据《基于Harness架构的AI Coding项目》补充 Harness 定位、四层意图、HITL、中间件矩阵、Backend/Permissions、Repo Memory、V3/SSE、非单例工厂、集群演进与八大亮点 |
