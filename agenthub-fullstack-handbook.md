# AgentHub 全栈能力手册：从 Agent 编辑器理解 AI 应用后端

> 面向：熟悉 React / TypeScript、希望转向全栈与 AI 应用工程的资深前端。
>
> 核对基线：2026-12-07，仓库提交 `d3f522f3`，结合本地 Agent 管理页及用户提供的编辑、调用截图。本文是基于源码的学习手册，不是线上部署验收报告。
>
> 配套：[从零建设实战手册](./agenthub-build-workbook.md)。先读本文第 1～7 节，再完成配套实验，随后回到高级章节。

## 阅读导航

| 你当前的问题 | 建议章节 |
| --- | --- |
| Agent 到底由什么组成 | 1～3 |
| 编辑器表单为什么能控制后端行为 | 3～6 |
| 一句话怎样变成模型与工具的执行 | 7～10 |
| Harness、Middleware、确定性引擎是什么 | 11～13 |
| 历史、记忆、文件、子 Agent 怎么管理 | 14～15 |
| 怎么发布给别人用，怎么同步环境 | 16～17 |
| 怎么证明效果、排查问题、控制费用 | 18～19 |
| 服务器怎么部署，还有哪些不足 | 20～21 |
| 面试怎么讲、源码从哪读 | 22～24 |
| 我现在就要动手复刻 | [实战手册](./agenthub-build-workbook.md) |

## 1. 先建立整体认识

### 1.1 这个项目最值得学的是什么

这个项目的核心价值，是把模型、业务知识、外部工具和执行规则组织成一种**可以编辑、调试、发布、调用、追踪和评测的软件应用**。

你在编辑页看到的是配置；服务器需要把这些配置转换成执行行为。它必须回答：这次用哪个版本、允许哪些工具、属于哪个家庭、最多执行多久、什么时候停止、失败如何表示、结果怎样交付、事后凭什么认定做对了。

可以用下面的关系理解，但不要把它当作某个框架的正式数学定义：

```text
模型能力：理解输入、生成内容、提出工具调用或结构化计划
Agent：目标与规则 + 模型 + 上下文 + 可用工具 + 执行策略
Harness：让 Agent 持续、受控地执行的外围运行机制
Agent 平台：资产管理 + 发布 + Harness / Runtime + 服务接口 + 治理
```

这里没有把一个大模型训练成几十个小模型。大多数“细粒度能力”来自**软件边界的拆分**：把说明放进 Skill，把真实动作放进 Tool，把连接放进 MCP 适配，把统一执行约束放进 Middleware，把发布后的配置放进执行规格。

### 1.2 可以拿去面试的核心定位

> AgentHub 是以 Agent 配置和发布为中心的 AI 应用平台。控制面管理模型、技能包、工具和中间件，发布时组装执行规格；运行时管理会话、轮次、工具执行和事件，客户端通过 API、H5 或嵌入页消费同一套能力。项目进一步处理了上下文管理、执行预算、插件接管、端云工具协同、环境迁移与评测闭环。

这段话描述的是项目。只有你实际负责或复刻并验证过的部分，才适合改写成“我设计并实现”。

### 1.3 最重要的亮点清单

| 亮点 | 解决的问题 | 最值得掌握的知识 | 证据入口 |
| --- | --- | --- | --- |
| 编辑配置编译为执行规格 | 运行中读到正在变化的表单配置 | 编译边界、DTO、依赖解析 | [执行规格](../server/src/agenthub/contract/dto/agentspec.py) |
| 草稿与发布槽位分离 | 调试变更污染服务调用 | 配置生命周期、版本快照 | [发布服务](../server/src/agenthub/agent/application/service.py) |
| Runtime 与引擎解耦 | SDK 升级牵动全部 API 和日志 | 端口、适配器、能力声明 | [后端契约](../server/src/agenthub/runtime/backend/domain/execution.py) |
| 多种执行后端 | 按任务接入不同实现 | Python 宿主、Rust 子进程协议 | [后端工厂](../server/src/agenthub/runtime/backend/application/factory.py) |
| Skill 渐进加载 | 全量提示词膨胀、职责混杂 | 上下文工程、包版本、按需读取 | [DeepAgents 集成](../server/packages/agenthub-mw-deepagents/README.md) |
| MCP 与本地工具分工 | 云端不能直接操作客户端环境 | 工具发现、协议、回执、继续执行 | [服务 Turn 契约](./models/service-turn.md) |
| 执行预算统一管理 | 无限推理、工具拥塞、失控重试 | 绝对期限、信号量、取消传播 | [Loop Limits](../server/packages/agenthub-mw-loop-limits/README.md) |
| 可安装的中间件系统 | 每增加能力都改宿主代码 | wheel、manifest、制品隔离、兼容性 | [插件管理](../server/docs/areas/middleware/README.md) |
| 执行权仲裁 | 快路与主 Agent 重复控制设备 | 单一所有者、副作用边界 | [Run 执行器](../server/src/agenthub/runtime/backend/application/runner.py) |
| 执行结果与交付结果分开 | 静默成功被认成失败，停止后丢回复 | 控制通道、事件通道、终态归属 | [交付判定](../server/src/agenthub/runtime/backend/application/delivery.py) |
| Journal、SSE、UI 投影 | 前端展示与后台真实状态失联 | 事件模型、顺序、审计、投影 | [Turn 服务](../server/src/agenthub/runtime/turn/application/service.py) |
| 历史裁剪与会话摘要 | 长对话超过模型窗口 | 工具消息配对、预算、摘要失真 | [摘要中间件](../server/packages/agenthub-mw-summarization/README.md) |
| 同步及异步子 Agent | 复杂任务需要独立能力和上下文 | 委派、所有权、预算与清理 | [异步子 Agent](../server/docs/areas/runtime/turn/native-async-subagents.md) |
| 跨环境依赖图同步 | 只复制 Agent 导致目标环境缺资源 | 拓扑顺序、ID 重映射、部分失败 | [同步服务](../server/src/agenthub/agent/application/sync_service.py) |
| 灰度会话路由 | 新旧行为切换扰乱对话 | 入口身份与执行身份、会话粘性 | [路由解析](../server/src/agenthub/runtime/turn/application/route.py) |
| 评测与证据恢复 | Demo 看起来好但无法度量稳定性 | 数据集冻结、租约、评分恢复 | [评测执行](../server/docs/areas/eval/execution.md) |

这些亮点覆盖了当代 AI 应用工程的重要问题。是否“行业最先进”、是否达到特定吞吐或准确率，需要外部对比和测量；本手册不虚构此类结论。

## 2. 先把容易混淆的概念拆开

### 2.1 基础词典

| 概念 | 通俗解释 | 它不自动提供什么 |
| --- | --- | --- |
| LLM | 根据上下文生成下一段内容的模型 | 真实设备状态、业务权限、可靠事务 |
| Prompt | 交给模型的目标、规则与背景 | 强制执行保证 |
| Tool calling | 模型输出“调用哪个函数、参数是什么” | 函数已经执行成功 |
| Tool | 程序可执行的操作及其输入输出契约 | 模型知道何时使用的完整业务方法 |
| Skill | 可复用的业务指导包，包含说明和引用材料等 | 新模型权重、自动获得工具权限 |
| MCP | 工具与上下文服务的连接协议 | 业务正确性、统一事务、自动授权 |
| Agent | 在目标、上下文和工具环境中工作的应用执行单元 | 无限自治、自动准确 |
| Harness | 管住执行循环、状态、工具、预算和中断的运行设施 | 本身成为一个更聪明的模型 |
| Middleware | 插入构建或运行生命周期的能力扩展 | 天然安全沙箱 |
| Runtime | 接收一轮任务并管理其完整生命周期的系统 | 自动具备分布式恢复 |
| Backend | Runtime 使用的具体执行引擎实现 | 后端 HTTP 服务的全部职责 |
| Workflow | 明确表达节点与流转关系的过程 | 必须由模型自由规划 |
| DAG | 不含有向环的依赖图 | 整个 Agent 循环一定无环 |
| Session | 一段对话及其稳定身份 | 每一轮都是相同配置版本 |
| Turn | 一次用户输入引发的执行过程 | 只有一次模型调用 |
| Checkpoint | 引擎状态快照 | 完整审计、文件备份、外部动作回滚 |
| Journal | 已发生事件的记录 | 任意位置可安全重放副作用 |
| RAG | 检索相关资料后加入模型上下文 | 全部真实业务状态和授权判断 |
| Structured output | 要求模型输出符合某种结构 | 内容事实和语义必然正确 |
| Guardrail | 在输入、执行或输出边界实施限制 | 靠一句 Prompt 就不可绕过 |
| Artifact | 执行产物，如文件、结构化卡片、页面包 | 路径存在就表示产物符合要求 |

MCP 工具规范定义了工具发现、输入 Schema 和调用消息；平台仍需负责工具权限、生命周期与业务验证。[MCP Tools 规范](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

### 2.2 用前端经验理解后端，但保留差别

| 你的前端经验 | 对应的后端理解 | 需要补上的差别 |
| --- | --- | --- |
| 表单 values | Agent 草稿 | 草稿还要承担引用完整性和版本语义 |
| Vite 编译 | 发布时编译执行规格 | 输出包含外部能力绑定，不只是 JS |
| 构建产物 | `CompiledExecutionSpec` | 当前依赖并未全部按内容哈希永久锁定 |
| React reducer | 根据运行事件生成 UI 状态 | 服务端事实需持久化并可核对 |
| React Query | 读取远端资源、管理缓存 | 缓存不是数据库事务 |
| `AbortController` | 发起取消 | 远端工具可能已经产生副作用 |
| 插件机制 | Middleware | 插件代码可能拥有宿主进程权限 |
| 路由表 | 灰度执行路由 | 需要保存会话级执行身份 |
| Web Worker | 独立执行单元 | 服务进程重启、租约和存储故障更复杂 |
| TypeScript 类型 | Pydantic / JSON Schema | 网络输入在运行时仍须验证 |

最重要的思维转变是：前端通常消费状态，后端必须决定**谁拥有状态、状态何时成立、并发时谁可以改变它，以及失败后还能相信什么**。

## 3. Agent 编辑页逐项对应到后端

### 3.1 编辑页是一张应用装配表

页面将“应用定义”和“能力依赖”放在一起。最终提交的不是一段 Prompt，而是一组关系：

```text
Agent
├── 名称、描述、别名、开场白
├── 模型路由
├── 系统提示词
├── execution_control
├── skill_bindings[]
├── mcp_bindings[]
├── tool_bindings[]
├── subagent_bindings[]
├── middleware_bindings[]（有顺序、有 enabled、有 config）
└── metadata_fields[]
```

源码：[Agent 领域对象](../server/src/agenthub/agent/domain/model.py)、[编辑器入口](../web/src/features/agent-management/pages/AgentEditorPage.tsx)、[表单映射](../web/src/features/agent-management/utils/agent-form.ts)。

### 3.2 基本信息

| 页面项 | 后端含义 | 需要注意 |
| --- | --- | --- |
| Agent 名称 | 展示与管理信息 | 不替代稳定 ID |
| 别名 | 发布后解析到 Agent 的业务入口 | 保存后受约束；别名流式入口与普通认证入口语义不同 |
| 描述 | 管理摘要，也可帮助解释能力 | 不代表真实能力已装配 |
| 模型 | 带供应商前缀的模型调用标识 | 供应商凭据来自服务配置 |
| 深度思考 | 模型路由或请求参数的一部分 | 不等于任务规划，不保证效果更好 |
| 联网搜索 | 模型供应商对应能力配置 | 不等于 MCP 接入，不代表任意网页均可访问 |
| Prompt | 业务目标、规则和路由指导 | 强规则还需要代码边界落实 |
| 多语言开场白 | 首屏展示内容 | 页面先显示问候，不证明模型已运行 |
| metadata 展示字段 | 定义日志字段的显示名称及列 | 不会因此自动获得用户或家庭的访问权限 |

截图中存在“已配置但停用”的中间件，以及详情加载失败提示。因此只能确认配置项存在，不能据截图断言这轮一定运行了拒识或确定性控制。

### 3.3 六个执行参数到底控制什么

| 参数 | 实际语义 | 常见误解 |
| --- | --- | --- |
| 最大迭代次数 | 进入模型决策阶段的次数上限 | 不是所有图节点总数，也不是工具数量 |
| 最大上下文轮数 | 模型请求保留最近用户轮次，含当前轮 | 不是数据库只存这么多轮 |
| Agent 执行超时 | 一次执行的累积期限，包含模型、工具排队和重试 | 不是每进入一个步骤都重置 |
| 工具单次超时 | 获得并发名额后，一次工具尝试的执行期限 | 排队不占单次工具期限，但占总期限 |
| 工具最大并发数 | 同时执行的工具尝试数量上限 | 不是整个部署的全局 QPS 限制 |
| 工具失败重试次数 | 首次失败之后额外尝试次数 | 配置 2 最多是 3 次尝试 |

页面用秒显示，API 和冻结规格的超时值用毫秒，系统中间件内部转换成秒。这里的单位转换是很实际的全栈契约问题。

例如总预算 30 秒，工具排队已经等 12 秒，一次尝试又花 10 秒，则剩余只有约 8 秒；不能因为工具还允许重试 2 次，就再给每次完整的 10 秒并突破总期限。

当前默认值与截图里这个 Agent 的显式配置不同。学习时区分**页面实例值、后端缺省值、最终实际执行值**。具体计数、同步工具清理和重试语义见 [Loop Limits](../server/packages/agenthub-mw-loop-limits/README.md)。

### 3.4 高级开关

| 开关 | 对应机制 | 正确理解 |
| --- | --- | --- |
| 会话摘要 | 摘要中间件和 checkpoint 协作 | 产生额外模型调用；压缩可能丢语义 |
| 任务规划 | DeepAgents planning 构建路径 | 改变 Harness 装配，包含规划等能力，不只是 Prompt 加一句话 |
| Studio 数据注入 | 系统中间件准备业务上下文 | 数据存在不等于用户授权控制全部对象 |
| 积分用量投递 | 用量产生后对接外部积分服务 | 计量事实、费用估算、真正扣款是不同层 |
| 文件系统只读 | 普通路径过滤模型可用文件工具 | 不等于整个宿主处于 OS 沙箱；Planning 有自己的装配边界 |
| 工具思考 | 工具前的短进展表达与事件 | 是产品展示语义，不能当成模型内部推理真相 |
| Skill 预加载 | 首次模型调用前装入指定技能 | 更确定地提供知识，同时增加首轮上下文 |

### 3.5 为什么 Skill、MCP、Tool、子 Agent 要分四个配置区

以“查询客厅设备并把支持调光的灯设为 30%”为例：

- Skill 说明怎样理解空间、怎样核验设备、遇到不支持的能力如何回答。
- MCP 连接家庭设备服务，从那里发现查询与控制工具。
- Tool 表达可以执行的函数；此仓库原生 Tool 尤其涉及客户端本地执行与自动端云路由。
- 子 Agent 用独立模型、Prompt、工具和预算完成一类较完整的任务。

一个 Skill 可以指导多个工具；一个 MCP Server 可以提供多个工具；一个工具可以被多个 Agent 使用；一个子 Agent 又可以绑定自己的 Skills 和 MCP。它们不是一对一关系。

### 3.6 调试预览的价值

调试区不是孤立的聊天 Demo。它把编辑器和运行系统连接起来：保存草稿 → 使用草稿规格 → 传入本轮 metadata / 附件 / 强制技能 → 接收统一事件 → 展示回答及工具状态。

源码：[调试 Hook](../web/src/features/agent-management/hooks/use-agent-debug-run.ts)、[草稿工作流](../web/src/features/agent-management/hooks/use-agent-draft-workflow.ts)。

需要验证的是“保存后的草稿在运行”，而不是假设未保存的表单内容都会进入后端。调试成功也不等于发布槽位已更新。

## 4. 后端架构：先理解所有权，再看目录

### 4.1 当前技术组合

| 区域 | 当前可见实现 | 不要从旧架构草案推导出的结论 |
| --- | --- | --- |
| HTTP 服务 | Python 3.12、FastAPI、Uvicorn、Pydantic | 不是全部已拆成微服务 |
| 数据库 | MySQL、SQLAlchemy、asyncmy | 主业务库当前不是 PostgreSQL |
| 默认 Agent 执行路线 | LangChain / LangGraph，系统包集成 DeepAgents | 不是每轮都调用 planning harness |
| 可选引擎 | Rust Worker 后端及独立 Studio 实现 | Rust 不是自动性能最优，不能假设与 Python 全能力等价 |
| 辅助跨进程机制 | Redis 本地工具请求/结果等通道与执行决策存储 | 主 SSE 事件总线仍可在内存中 |
| 文件与制品 | 会话工作区、Skill 目录、对象存储适配 | DB 备份不等于文件备份 |
| 前端 | React、TypeScript、Vite、React Query、React Hook Form、Zod 等 | 管理端、消费端、Trace 页不是同一个壳 |
| 后台 worker | 日志告警与标签扫描等任务 | Compose 的 worker 不是所有 Agent Turn 的统一消息队列消费者 |

证据：[依赖声明](../server/pyproject.toml)、[数据库配置](../server/src/agenthub/platform/config/persistence.py)、[API 装配](../server/src/agenthub/entrypoint/api/composition.py)、[Worker 装配](../server/src/agenthub/entrypoint/worker/composition.py)。

### 4.2 控制面、运行面与适配层

```mermaid
flowchart TD
    UI[Agent 编辑与管理台] --> CP[控制面：Agent / Skill / MCP / Tool / Middleware]
    CP --> RELEASE[发布与依赖组装]
    RELEASE --> SPEC[CompiledExecutionSpec]
    CLIENT[API / H5 / 嵌入 / 业务客户端] --> HTTP[HTTP 认证与协议边界]
    HTTP --> TURN[Session / Turn Runtime]
    SPEC --> TURN
    TURN --> BACKEND[ExecutionBackend]
    BACKEND --> PY[LangGraph + 系统中间件]
    BACKEND --> RS[Rust Worker]
    PY --> ADAPTER[模型与工具适配]
    RS --> ADAPTER
    ADAPTER --> WORLD[模型供应商 / MCP / 客户端工具]
    TURN --> JOURNAL[事件记录与输出投影]
    JOURNAL --> STREAM[SSE / 日志 / 评测证据]
```

控制面回答“这个应用是什么、引用什么、发布什么”。运行面回答“这一次调用实际发生了什么”。适配层处理供应商和外部协议。

它们可以暂时处于同一个进程或仓库。逻辑分层与物理拆服务是两件事。先按变化源建立边界，能避免过早背上分布式事务、网络故障和部署复杂度。

### 4.3 五层结构怎么用

成熟业务模块采用：

```text
transport → application → domain
                 ↓
                port ← infra
```

| 层 | 在“发布 Agent”里的职责 | 不该放的东西 |
| --- | --- | --- |
| transport | 接收请求、校验输入形状、转换响应 | 发布版本如何决定的业务规则 |
| application | 加载 Agent、协调依赖、发布、处理一致性 | 直接散落具体 SDK 调用 |
| domain | Agent 状态、不变量、快照、启用资格 | FastAPI Request、数据库连接 |
| port | 描述需要的仓储与部署能力 | SQL 或供应商私有类型 |
| infra | MySQL 仓储、文件落盘、HTTP gateway | 决定用户业务授权 |

`entrypoint` 是组合根：选择哪些具体仓储、模型适配、Runtime 和插件加载器，并把它们接起来。依赖注入最实际的价值是：同一个用例能在真实 MySQL、内存替身或受控模型下运行。

仓库并非每个模块都建满五层。`release` 较轻；`runtime/backend` 按执行接缝组织；`platform` 提供共享技术底座。机械地套五层会产生大量空壳。

规范入口：[五层架构](../server/docs/areas/FIVE_LAYER_GUIDELINES.md)。规范是约束目标；例如跨环境同步服务当前直接引用具体 HTTP gateway，不能把所有文件都描述成已经严格遵循依赖倒置。

### 4.4 为什么不把所有代码放进一个 AgentService

如果一个类同时存草稿、连接模型、构造工具、跑循环、写日志、发 SSE、同步环境，任何变化都可能影响全部链路。

更合理的变化边界是：

- 换模型供应商：主要改模型适配与配置。
- 换引擎：主要改 Backend 及能力映射。
- 改 SSE 外形：主要改 transport 与前端协议解析。
- 改发布规则：主要改 Agent / Release。
- 新增业务拦截：优先写受控 Middleware。
- 新增知识方法：优先新增 Skill 及相关引用。

实际代码里仍有很大的运行时文件，例如 `backend.py` 和 `turn/application/service.py`。这是进一步拆分的空间，不能仅因目录分层清楚就宣称内部已经完美解耦。

## 5. 数据模型：学会区分“定义、运行、证据”

### 5.1 控制面对象

| 对象 | 保存什么 | 为什么独立 |
| --- | --- | --- |
| Agent | 当前编辑配置、状态、发布指针、绑定关系 | 应用定义是一个稳定业务对象 |
| AgentVersion | 发布序号、配置快照、发布时间、操作者 | 历史不能被当前表单覆盖 |
| AgentApiKey | 调用凭据身份、所属 Agent、备注、删除状态 | 可独立管理和撤销 |
| Skill / SkillVersion | 技能包、文件树、元数据、版本 | 共享知识资产有独立生命周期 |
| MCP | 连接、协议类型、工具发现结果、白名单 | 外部服务连接不是 Agent 私有代码 |
| Tool | 参数 Schema、执行模式、风险、返回策略 | 定义与调用实例分离 |
| Middleware 资源/制品/安装任务 | 插件身份、wheel、摘要、激活状态、任务事件 | 上传完成、安装成功、激活生效不是同一状态 |
| 模型与价格 | 模型目录、调用标识、计价信息 | 模型可用性与费用治理分开 |

当前数据库存在 `agenthub_control_agent`、`agenthub_control_agent_version`、`agenthub_control_agent_api_key` 等表；具体以 [迁移目录](../server/migrations) 为准。

### 5.2 运行面三类核心记录

```text
Session 1 ── N Turn 1 ── N RuntimeEvent
```

| 记录 | 关键问题 | 典型字段 |
| --- | --- | --- |
| Session | 这是哪段对话、从哪个入口进入 | session_id、agent_id、api_key_id、metadata、status |
| Turn | 这轮输入是什么、最后如何结束 | turn_id、session_id、input、output、status、comment |
| RuntimeEvent | 执行中确切发生过什么 | event_id、turn_id、sequence、event_type、payload、occurred_at |

来源：[运行表结构](./persistences/runtime/canonical-root-tables.md)、[事件实现](../server/src/agenthub/runtime/turn/domain/event.py)。

`Turn.output` 是便于读取的归一化输出投影；完整事件有更多身份和时序信息。展示投影与原始事实不能混成一份随意修改的 JSON。

### 5.3 四种 ID 不要混

- `session_id`：对话身份。
- `turn_id`：本次执行身份。
- `tool_call_id`：单次工具调用身份，连接请求、等待和回执。
- `tid / request_id`：HTTP 或日志关联标识；它不等于业务执行 ID，也不天然是幂等键。

子 Agent、模型调用、安装任务还会有自己的 ID。建立这些身份的目的是表达归属和因果，而不是“到处加 UUID”。

### 5.4 metadata 的正确位置

metadata 可以承载客户端来源、用户/Studio 标识、终端标识、日志检索字段及本轮展示偏好。但“请求里有 `userId`”不代表“这个请求已经认证为该用户”。

实际权限必须来自可信认证、网关或外部业务服务，并与请求对象归属核对。不要把模型生成的 metadata 当成授权，更不要让客户端通过 metadata 指定任意工作区路径。

### 5.5 冻结到底冻结了多少

`CompiledExecutionSpec` 使用 Pydantic 冻结模型，顶层禁止未知字段，工具、技能、子 Agent 等使用明确类型。这稳定了运行时输入契约，但不等于整个世界不可变：

1. 模型是远程服务，返回可能变化。
2. Skill 当前可能从可变 `published` 目录读取；在途读取不保证锁定历史文件字节。
3. 中间件绑定冻结 ID/config/enabled/顺序，但代码通常选取当前成功激活的制品。
4. MCP 背后的工具实现、数据和设备状态可能变化。
5. 冻结对象里的嵌套 `dict` 不是由 `frozen=True` 自动深度变成不可变结构。

因此准确表述应是：**发布形成执行配置快照，运行时消费明确规格；完整的字节级依赖锁定和外部行为复现还有边界。**

## 6. 从保存到发布：把应用定义变成运行输入

### 6.1 三种状态不要混在一起

```text
浏览器未保存的表单
       ↓ 保存
数据库当前配置 + draft/spec.json
       ↓ 发布
版本历史 + published/spec.json + 发布指针
       ↓ 运行
本轮解析出的 spec + 本轮上下文
```

保存草稿是编辑行为；发布是交付行为；执行是运行行为。它们使用不同的失败处理和审计语义。

### 6.2 发布链路的实际做法

从 `ControlAgentService._publish_agent()` 可看到主要步骤：

1. 读取有效 Agent 并形成当前快照。
2. 与最近发布快照比较；无变化且未强制发布时返回冲突。
3. 验证模型可用性。
4. 生成下一版本及发布信息。
5. 解析 Skill、Tool、MCP、子 Agent 和中间件绑定。
6. 组装 `CompiledExecutionSpec`，物料化发布槽位及必要别名映射。
7. 保存 Agent 发布状态与版本记录。
8. 出错时尝试恢复规格文件和原 Agent 状态。
9. 刷新关联引用并使运行规格缓存失效。

实现：[发布服务](../server/src/agenthub/agent/application/service.py)、[规格部署器](../server/src/agenthub/agent/infra/deployer.py)、[组装函数](../server/src/agenthub/release/assembler.py)。

数据库与文件系统不能通过一个普通 MySQL 事务自动一起提交。这里需要协调、原子文件替换和失败补偿。学习时不能把“用了事务”直接翻译为“所有外部状态绝对原子”。组件刷新还有专门的协调与变更实现：[coordination.py](../server/src/agenthub/agent/infra/coordination.py)、[mutation.py](../server/src/agenthub/agent/infra/mutation.py)。

### 6.3 执行规格的简化例子

以下只展示数据关系；ID 和模型名是占位符，不是可以直接发布的完整请求：

```json
{
  "agent_ref": {"agent_id": "agent.example", "version": "v3", "name": "家庭助手"},
  "provider": {"primary_model": "provider:model-name"},
  "prompt": {"system": "根据真实工具结果回答。"},
  "execution": {
    "planning": "disable",
    "recursion_limit": 12,
    "concurrency_limit": 3,
    "retry_limit": 0,
    "timeout": {"run": 60000, "tool_call": 10000},
    "config": {"context_rounds": 5}
  },
  "skills": [],
  "tools": [],
  "mcps": [],
  "middleware_bindings": [],
  "subagents": []
}
```

控制面字段名和发布规格不完全一致，例如 `execution_control` 变成 `execution`，原始绑定解析为执行时需要的信息。这正是编译层存在的意义。

### 6.4 组件更新为何会影响关联 Agent

Agent 引用共享能力。如果 Skill 发布了新版本，系统需要决定关联 Agent 的规格何时刷新；只更新 Skill 表会造成编辑页、文件和运行规格不一致。

当前实现包含组件依赖刷新；Skill 保存草稿不刷新线上，发布会通过共享刷新过程更新关联规格，并处理失败补偿。MCP、Tool 变化也应沿其实现边界理解。详见 [Agent 模块](../server/docs/areas/agent/README.md)。

面试可以进一步提出改进：为每次 Release 生成依赖清单，固定 Skill 内容摘要、插件制品摘要和工具协议版本；运行时保存实际使用的清单摘要。这个改进建议不等于当前已完全实现。

### 6.5 版本回退的准确表达

历史配置可用于恢复编辑内容并重新发布，但恢复配置不代表自动恢复旧插件代码、旧 MCP 服务、旧设备状态或旧模型输出。

一个真正完整的回退方案需要同时考虑：应用配置、运行制品、数据库兼容、技能文件、外部接口，以及已有会话如何继续。不要只用“有版本历史按钮”证明已经具备全链路回滚。

## 7. 一次请求怎样跑完整个系统

### 7.1 从用户输入追到设备结果

下面是便于理解的完整链路；具体请求可能不经过每个可选分支。

```mermaid
sequenceDiagram
    participant C as 客户端
    participant A as HTTP/API
    participant T as Turn Runtime
    participant B as Backend/Harness
    participant M as 模型
    participant X as MCP或本地工具
    participant J as Journal
    C->>A: POST turn/stream + input
    A->>A: 认证、输入校验、解析入口Agent
    A->>T: 解析或创建Session与Turn
    T->>T: 确定执行身份、规格、历史和工作区
    T->>B: compile + start
    B->>B: 准备工具、技能、中间件与预算
    B->>M: Prompt + 历史 + 工具Schema
    M-->>B: 结构化工具调用
    B->>X: 校验后执行
    X-->>B: 真实回执
    B->>M: tool result
    M-->>B: 回答或下一步调用
    B-->>T: 结构化步骤事件
    T->>J: 记录运行事实与最终投影
    T-->>A: 对外事件
    A-->>C: SSE增量与终态
```

图中的 Journal 与 SSE 在运行中持续处理，不是等所有模型步骤完成才一次返回。

### 7.2 Session 和 Turn 为什么分开

“把客厅灯打开”是一个 Turn；“再调暗一点”是同一 Session 的下一 Turn。后者需要前文，但仍有独立的输入、期限、工具调用和终态。

一个 Turn 可以包含：两次模型决策、三次工具调用、一次子 Agent 委派和多段可见消息。把 Turn 当成“一个 HTTP 请求”或“一个模型请求”都会让后续设计出问题。

`RuntimeTurnService.create_turn()` 先解析会话执行身份，再取规格，准备本轮覆盖与历史。`RuntimeTurnCoordinator` 管理执行任务及终态写回；Backend 把框架细节转成统一步骤事件。见 [Turn 服务](../server/src/agenthub/runtime/turn/application/service.py)。

### 7.3 Backend 负责什么

Backend 把通用规格转换为引擎自己的计划，再驱动执行。它可返回消息、工具、模型用量等结构化事实；最终 Journal、公共 SSE 和 Turn 终态由 Runtime 拥有。

好处是：改用不同引擎时，不必让每个前端页面理解 LangGraph 的 namespace 或某个 Rust 框架的事件类型。

但这个抽象有成本：事件适配、模型输出片段、取消、子 Agent 身份等都要保持一致。当前 `LangGraphExecutionBackend.describe_capabilities()` 明确支持流式与子 Agent 等能力，而较早 README 中仍有“不支持 streaming”的阶段性说明；读源码应优先看当前能力声明和测试。

### 7.4 运行状态、事件名称和业务状态是三件事

服务面 Turn 的公开状态包括 `pending / running / error / success / timeout / interrupted`；内部执行枚举还使用 `completed / failed` 等概念，并进行映射。事件终态则包括 `run.completed`、`run.failed`、`run.timeout`、`run.interrupted`、`run.cancelled`。

不要直接拿某一层的字符串跨层复用。更重要的是：

```text
HTTP 200：响应连接建立或协议返回正常
tool.call.completed：一次工具调用有了完成回包
run.completed：平台执行流程完成
业务成功：具体动作有符合业务协议的成功证据
```

例如设备接口可能返回“请求受理”，设备仍离线；某个批量操作可能部分失败。模型不能因为看见 `run.completed` 就宣称“全部设备已设置成功”。

### 7.5 事件是前后端共同语言

典型事件：

| 事件族 | 表达的事实 | 前端可以做什么 |
| --- | --- | --- |
| `run.started` | 开始本轮 | 建立运行状态 |
| `message.started / delta / completed` | 一段可见消息生命周期 | 流式拼接、结束消息段 |
| `tool.call.*` | 工具开始、请求、结果或失败 | 工具卡片、等待回执、失败提示 |
| `model.call.completed` | 单次模型调用用量事实 | 用量汇总、关联统计 |
| `trace.*` | 内部诊断链路 | 管理端单独查看，不默认混入公共聊天流 |
| `mw.*` | 中间件事实 | 按已知契约展示，未知扩展可忽略 |
| `run.heartbeat` | 长连接活性 | 保持连接及运行感知，不当成进度百分比 |
| `run.*` 终态 | 本轮结束的统一结论 | 停止等待并核对实际结果 |

规范 envelope 含 `event_id / sequence / event_type / occurred_at / session_id / turn_id / payload`。`sequence` 主要表达 Turn 内顺序；时间戳不替代顺序号。心跳是辅助信号，不应与持久化业务事件混算。

### 7.6 为什么 SSE 要自己解析

此项目用 `POST + fetch + ReadableStream`，因为要发送 JSON 输入、Authorization 和取消信号。浏览器原生 `EventSource` 的常规用法不适合直接承担同样的 POST 请求体和自定义请求头需求。

网络 chunk 不是事件边界：一个 JSON 可以被拆成三块，也可能三个事件在同一块中到达。因此前端需要：

1. 用流式 `TextDecoder` 处理跨 chunk UTF-8。
2. 用缓冲区按 SSE 帧边界切分。
3. 处理空行、`data:` 以及可选 `event:`。
4. 先检查 HTTP 与 Content-Type，避免把 JSON 业务错误当作“成功空流”。
5. reducer 根据事件更新消息与工具状态。
6. 连接结束但没有终态时，不能直接假定业务成功。

实际实现：[SSE 客户端](../web/src/shared/api/sse-stream.ts)、[聊天 reducer](../web/src/features/agent-runtime/model/agent-chat-reducer.ts)、[SSE 序列化](../server/src/agenthub/runtime/turn/transport/http.py)。

### 7.7 批量写事件与及时展示的取舍

`TurnEventJournalBuffer` 对文本增量和 trace 做有界缓冲，默认阈值包含 64 个事件、约 1 MiB 和 50 ms 到达间隔检查。工具、生命周期等非缓冲事件形成写入屏障。

注意这不是每 50 ms 必定触发的定时器，而是在新事件到达时检查经过时间；终态、失败和取消路径还必须 flush。写入已失败或结果不确定时，不隐式重试并假装没有风险。

价值：减少每个 token 一次数据库写入的开销，同时保留事件身份、顺序和终态边界。限制：展示出来的增量不应被理解为每个字节都已经耐久落盘；进程故障下的完整性要结合缓冲、事务和发布顺序评估。

来源：[事件缓冲器](../server/src/agenthub/runtime/turn/application/event_journal_buffer.py)。

## 8. 模型接入：比“把 URL 和 Key 填进去”多几层

### 8.1 分开模型目录、供应商配置与请求参数

- 模型目录管理哪些调用标识可选、是否启用，以及展示元数据。
- 供应商适配管理 base URL、鉴权和协议差异。
- 本次调用参数管理温度、工具 Schema、思考、输出约束等。
- Runtime 管理这次调用何时取消、怎样留痕、用量归谁。

本仓库 Python 路线可见 `bailian:`、`tokenhub:`、`inner:` 前缀路由及 OpenAI 兼容协议适配。模型目录里存在一条记录，不代表凭据齐全、模型可达或所有参数兼容。

### 8.2 Temperature、思考和规划不能互换

Temperature 调整采样行为，不是可靠性的单一旋钮；设为低值也不等于所有请求逐字确定。

“思考”由模型能力与供应商参数控制。“规划”是应用采用什么执行组织方式。你可以使用支持思考的普通 Agent，也可以使用没有深度思考的 planning 路径，具体还要看任务与模型支持面。

对结构化控制场景，仓库的 Studio 边界规范要求相关控制理解链关闭深度思考；不要把这个局部约束推广为所有 Agent 都该关闭。

### 8.3 有边界的模型回退

Python 后端有 `provider.fallback_models` 支持，但其可用性与配置入口需要逐条核对，不能看到契约字段就说编辑页已经提供完整回退配置器。

当前回退的关键约束：

| 情况 | 是否适合触发当前回退 |
| --- | --- |
| 尚未输出时连接失败、供应商超时、限流或 5xx | 可按候选顺序尝试 |
| 已出现 token、思考、工具参数或流事件 | 不拼接另一个模型继续冒充同一次输出 |
| 鉴权、权限、参数或上下文错误 | 不把配置错误伪装成临时故障 |
| 工具执行失败 | 不因此重跑模型整轮与工具副作用 |
| 用户取消或总预算耗尽 | 不启动下一候选 |

候选共用本次决策与原绝对期限；回退不是重新跑整个 Agent。实际模型用量与 trace 应记录真实尝试模型，缺失用量保持未知。

这是很有含金量的面试点：**容错边界必须位于尚未发生不可逆输出或副作用的位置**。

来源：[模型回退实现](../server/src/agenthub/runtime/backend/infra/model_fallback.py)、[回退集成测试](../server/tests/test_bounded_model_fallback_integration.py)。

## 9. Skill：把业务知识变成可维护资产

### 9.1 为什么大 Prompt 会失控

当一个提示词同时包含设备控制、天气、场景创建、音乐、闲聊和终端管理时，会出现：

- 首轮上下文很大，很多内容与当前任务无关。
- 业务规则互相覆盖，修复一处容易影响另一处。
- 不知道谁负责某条规则，也难以独立评测。
- 多个 Agent 复制同一知识，修改后发生漂移。

Skill 把一个业务的**适用范围、输入事实、处理方法、工具使用规则和退出条件**放在独立包里。

### 9.2 一个技能包可以长什么样

```text
device-control/
├── SKILL.md
├── references/
│   ├── capability-rules.md
│   ├── scope-rules.md
│   └── result-interpretation.md
├── scripts/                 # 有明确执行授权时才运行
└── assets/                  # 模板、固定资料或其他资源
```

包是知识与资源的组织形式，不意味着其中每个脚本都会被执行，也不意味着它可以自行扩大文件或工具权限。

当前平台支持 UTF-8 文本及 Base64 二进制文件树，Skill 发布后部署到运行工作区；`SKILL.md` 保持文本。见 [Skill 校验器](../server/src/agenthub/skill/infra/validator.py)。

### 9.3 渐进加载的三层

```text
第一层：模型先知道“有哪些技能，分别什么时候用”
第二层：命中任务后读取对应 SKILL.md
第三层：需要细节时才读取 references 或资源
```

它的优势是减少无关上下文，并把知识按职责维护。代价是增加读取步骤、选择错误和路径管理问题，所以要有预加载、引用有效性和调试能力。

本仓库通过系统 DeepAgents 包集成 Skill / Filesystem 中间件，而不是宿主把所有 Skill 文本机械拼成一个系统提示词。当前执行 DTO 也确实保留顶层 `skills`；旧文档中“Skill 不作为顶层原语”的阶段性描述不应覆盖现状。

### 9.4 如何写出好 Skill

按下面七个问题组织，比不断堆“必须”更有用：

1. 哪类任务使用它，哪些相邻任务不使用？
2. 依赖哪些真实上下文，缺失时怎么处理？
3. 模型需要理解哪些语义，程序会验证哪些条件？
4. 必须使用哪些真实工具回包作为事实？
5. 哪些动作有副作用，需要怎样的授权和确认？
6. 成功、失败、结果未知、需要澄清分别如何结束？
7. 哪些长说明放入 reference，何时读取？

例如“先过滤当前空间，再统计设备数量”是一条可复用原则；“用户说某句特定话时固定回答 6 台”是样本补丁，不能形成泛化能力。

### 9.5 Skill 与 RAG 的区别

Skill 更像操作指南与工作方法；RAG 更像按问题检索相关资料。两者都影响上下文，但资产形态、选择机制和验证方式不同。

这个项目有知识相关规划与字段，但不能因此认定已经具备完整的文档入库、向量检索、重排、引用评测和多租户知识权限系统。复刻时可以先做 Skills，后续确实需要大规模知识检索再加入 RAG。

## 10. Tool 与 MCP：把“理解”连接到真实系统

### 10.1 Tool calling 的真正过程

```text
程序向模型声明工具 Schema
→ 模型返回工具名 + JSON 参数
→ 程序校验名称、参数、权限、当前状态
→ 程序执行工具
→ 将带 tool_call_id 的结果回填
→ 模型继续决策或回答
```

模型并没有直接拥有数据库或设备控制权。权力来自服务器实际开放的执行函数以及它的授权边界。

输入 Schema 只能验证结构，例如 brightness 是整数且在 0～100；它不能单独证明这个设备属于该用户，也不能证明设备支持调光。

### 10.2 工具粒度怎么划分

| 粒度 | 示例 | 取舍 |
| --- | --- | --- |
| 太细 | 每个底层协议字段都是一个工具 | 模型要理解过多细节，循环多、容易出错 |
| 业务原子动作 | 查询状态、设置亮度、创建场景 | Schema 清楚、可以验证真实结果 |
| 有明确契约的业务复合操作 | 根据结构化计划生成并保存自动化 | 减少模型编排，但服务端必须承担校验与部分失败表达 |
| 太粗且无契约 | `do_everything(text)` | 难授权、难测试、难定位错误 |

好的工具不是越多越好，而是**动作有明确语义，边界可验证，结果足够可靠**。

### 10.3 MCP 在本项目里的位置

控制面 MCP 管理连接配置并探测可用工具；运行期根据已绑定服务加载工具，把它们转成引擎可用对象。平台还处理工具白名单、header 模板与本轮覆盖。

它至少涉及两层：

- `mcp/` 管理 MCP 资源及其生命周期。
- `adapter/mcp/` 处理协议客户端、连接配置与发现结果转换。

具体工具属于业务服务时，设备能力和执行结果的真实性由那个服务负责。MCP 本身不会保证“这个房间存在”或“这次设置真的成功”。来源：[MCP 适配器](../server/src/agenthub/adapter/mcp/adapter.py)。

### 10.4 为什么还需要本地工具

某些动作只能在客户端发生，例如开关麦克风、读取本地应用状态、调用宿主 App 能力。服务器不能把这些操作假装成普通云端函数。

典型流程是：

```mermaid
sequenceDiagram
    participant R as Runtime
    participant C as 客户端
    participant H as 本地Handler
    R->>R: 先登记pending调用与tool_call_id
    R-->>C: SSE工具请求
    C->>H: 按白名单与Schema执行
    H-->>C: result/error
    C->>R: turn/continue + 对应工具回执
    R->>R: 匹配调用、结算状态、推进执行
```

先登记再发送，是为了防止“客户端已经快速回执，服务器却还没准备等待”的竞态。重复、过期或不匹配的回执必须明确处理。

`LOCAL_APP` 明确要求本地；`AUTO` 按本轮可信端云路由决策处理。工具目录发现不等于当前 Agent 被允许执行该目录中的所有工具。

### 10.5 请求级动态工具与覆盖

服务请求支持本轮动态工具声明及 MCP 覆盖，但它们应在模型正文与普通持久化输入之前被解析、剥离并校验，只作用于当前 Turn。

这种能力让移动端、插件宿主或业务系统把当前可用操作带入执行，同时避免修改共享 Agent 发布配置。

风险也很具体：动态工具只是接口声明，不能让模型直接执行任意 shell；MCP URL 覆盖需要结合可信入口、网络访问约束和外部鉴权。权限校验必须发生在服务器或真正执行端。

### 10.6 幂等与结果未知

假设“创建场景”的请求超时：服务器不知道它没到达、已完成但回包丢失，还是还在执行。此时盲目重试可能创建两个场景。

成熟实现需要区分：

- 明确未执行：可以按策略重试。
- 明确执行成功：使用原回执，不重复下发。
- 明确执行失败：判断是否可重试。
- 结果未知：查询幂等记录或让用户看到真实不确定性，不能改说“肯定没做”。

仓库有本轮执行权仲裁，也有基于 Redis `HSETNX` 的 Studio 调用决策记录。它们防止部分重复下发，但不自动提供外部设备的 exactly-once。外部系统仍需支持调用 ID 幂等或结果查询。见 [执行决策存储](../server/src/agenthub/runtime/tool/infra/decision.py)。

## 11. Harness：Agent 真正跑起来的底盘

### 11.1 把模型放进循环之后，问题才开始

最简单的循环只有“模型 → 工具 → 模型”。真正上线还需要：

```text
构建模型请求
维护工具调用与结果配对
管理Skill与文件访问
限制模型迭代与工具并发
压缩历史
委派子Agent并回收
处理工具超时和取消
输出事件与用量
防止失败被伪装为成功
```

这些组合起来就是这里讨论的 Harness。DeepAgents 官方也把其定位为支持规划、文件系统上下文和子 Agent 的 harness；框架有这些能力，不代表宿主部署自动具备全部保障。[DeepAgents 概览](https://docs.langchain.com/oss/python/deepagents/overview)

### 11.2 本仓库的普通模式与 Planning 模式

| 方面 | 普通模式 | Planning 模式 |
| --- | --- | --- |
| 基本执行 | 普通 Agent 构建 | 系统包调用原版 `create_deep_agent` |
| Skill | 系统包提供渐进加载 | 随 planning harness 集成 |
| 文件系统 | 按 Skill 和平台策略装配 | 保留 SDK 路径并受平台 shell 开关等约束 |
| 规划 | 不因普通循环自动出现完整 Todo 体系 | 包含原生规划/Todo 等能力 |
| 子 Agent | 声明的同步/异步子节点按接线装配 | SDK 与宿主共同装配子 Agent |
| SDK 兼容细节 | 集中在系统包 | 同样集中在系统包 |

宿主提供模型、已编译子节点、MCP 工具、工作区及策略；系统包负责 DeepAgents 专有构建和协议兼容。这个边界减少第三方 SDK 类型在业务层扩散。

### 11.3 文件系统为什么有助于 Agent

模型窗口有限，文件可以保存长工具结果、阶段产物和可重复读取的材料。它让上下文从“全部塞进消息”变成“消息中保留索引，需要时读文件”。

但文件持久化不等于跨用户记忆。每个会话必须有身份明确的工作区，路径不能由客户端或模型任意指定；读取工具要防越界。shell 执行需要另一层隔离，不能因为 `read_file` 做了路径检查就宣称 shell 安全。

### 11.4 Harness 工程的几个核心不变量

1. 每个 tool call 都要有可关联的结果或失败结算。
2. 执行总期限不能因为重试或切换模型反复延长。
3. 父任务结束不能遗留失控子任务。
4. 停止后不能继续把排队中的旧业务输出发给用户。
5. 已发生或结果未知的副作用不能被另一条执行路径重做。
6. 日志、展示和终态必须能追溯到实际事件。

这些不变量比“用了 LangGraph”更能证明你理解 Agent 工程。

## 12. Middleware：让平台可扩展，而不是不断修改核心循环

### 12.1 区分三种扩展位置

| 扩展 | 作用对象 | 例子 |
| --- | --- | --- |
| HTTP Middleware | 请求、响应和认证上下文 | request_id、Bearer 认证、耗时日志 |
| Agent 生命周期 Middleware | 模型与工具阶段 | 上下文注入、工具限流、工具结果处理 |
| 整轮 Middleware | root 执行事件流 | 拒识、快路接管、静默交付、整轮停止 |

同样叫 middleware，控制范围完全不同。页面上的 Middlewares 管理主要面向 Agent 插件。

### 12.2 系统中间件与受管业务插件

系统包随宿主部署，例如 DeepAgents、loop limits、摘要、Studio 数据、产物输出。普通业务插件通过 wheel 上传、校验、安装和激活，再被 Agent 有序绑定。

系统构建提供者可以获得 `build_agent` 等宿主显式授权；普通上传插件不能因为声明一个字符串就获得任意构建或隔离执行权限。

每次 Turn 准备固定本次插件实例，在途执行保留已加载代码；新版激活通常影响后续实例。共享依赖变更可能要求重启，并不是任何 wheel 都能无条件热更新。

### 12.3 一个插件如何进入平台

```text
开发独立Python包
→ 定义工厂与配置Schema
→ 在wheel根放manifest
→ 声明entry point及兼容范围
→ 打包并上传制品
→ 校验摘要、包结构、依赖和协议
→ 创建持久化安装任务
→ 准备隔离目录并原子发布
→ 事务中激活当前制品
→ Agent绑定ID/config/enabled/顺序
→ 运行时解析配置与秘密引用并构造实例
```

源码：[安装应用服务](../server/src/agenthub/middleware/application/install_service.py)、[包作者协议](../server/docs/areas/middleware/package-authoring.md)。

为什么区分“制品”和“安装任务”：上传是保存字节；安装是校验并准备运行环境；激活是选择供新实例使用的版本。它们可能独立失败、重试或被新的代次取代。

### 12.4 有序绑定和洋葱结构

假设绑定顺序是 A、B、C，整轮嵌套可以理解为：

```text
A.before
  B.before
    C.before
      主执行
    C.after
  B.after
A.after
```

顺序会影响上下文、拦截、结果处理和取消。拖拽排序不是纯展示行为，它改变运行语义，因此需要保存和发布。

当前还有 `run_middleware_mode=nested/parallel`。parallel 是多个观察/处理分支围绕同一业务生产者工作，不是允许多个分支同时重复下发业务。存在输出门控数量、执行权仲裁和缓冲边界。见 [Run 执行器](../server/src/agenthub/runtime/backend/application/runner.py)。

### 12.5 为什么需要独立 EventPort 和控制端口

例如拒识插件要求停止当前业务，并让终端关麦。如果关麦请求和回复也依赖已经取消的业务流，就可能一起丢失。

因此宿主把业务停止与必要控制交付分开：插件通过受约束 EventPort 输出事实，通过控制工具通道发起本地调用，通过 `request.delivery` 声明交付结果。Runtime 最终统一生成 `run.*` 终态，插件不能伪造终态。

交付判定包括：

| 判定 | 意义 |
| --- | --- |
| `completed` | 声明交付完成，仍需满足可见输出等检查 |
| `not_required` | 明确允许无可见回答，例如静默处理 |
| `failed` | 交付失败，提供明确代码和原因 |

声明交付不等于自动停止；需要停止还要调用控制端口。原执行异常、超时和外部取消不能被“成功”判定覆盖。多个插件给出冲突结论，也不能随机取先到者。

### 12.6 信任和秘密的真实边界

当前插件是在宿主进程或原生执行环境中运行的受信代码，wheel 校验和 namespace 隔离不是恶意代码沙箱。SDK 端口限制也不能阻止任意 Python 代码直接调用操作系统。

Agent 配置保存 `x-secret` 引用，运行时解析注入，避免把秘密直接塞入普通绑定字段。但当前中间件文档明确秘密表为明文存储，因此不能宣称已经实现 KMS 或静态加密。

独立 namespace 解决主要是依赖与版本冲突，不是安全隔离。面向不可信第三方开放插件市场时，需要独立进程/容器、网络和文件权限、资源上限与签名审查等额外设计。

## 13. 确定性引擎：如何把模型理解和可靠执行接起来

### 13.1 先区分三个容易混为一谈的东西

1. **确定性引擎插件**：当前主仓库通过普通 managed middleware 接入；独立源码引用的 `external-repos/AI_agenthub_middleware_deterministic_engine/` 在本次工作区不存在，因此不能逐行核实内部 SDK 算法。
2. **Studio 单轮控制快路**：识别适用请求，以结构化协议、真实资产和能力编译形成受控执行路径；宿主可见仲裁和交付机制。
3. **Rust Studio Backend**：一个具体执行后端，拥有自己的模型/工具循环和原生扩展；当前说明明确排除 DAG 兼容，不等于确定性引擎插件的 Rust 翻版。

“Agent 名称里有 DAG”只是业务命名线索，不能据此推导算法结构。旧 `enable_dag` 字段已在当前 DTO 中被丢弃；现在应查看实际插件安装、绑定启用和执行证据。

### 13.2 确定性的含义

它通常指：在模型输出已给定、业务事实版本已给定的条件下，程序用明确规则完成验证、集合运算、能力映射、状态计算和执行调度。

它不意味着自然语言理解永远正确，也不意味着模型输出不会变化。一个错误的结构化计划，可能稳定地被执行成错误行为，所以还要验证身份、范围、权限和可执行性。

### 13.3 一个具体案例

用户说：“把客厅里支持调光的灯调到 30%，卧室灯保持不变。”

合理的职责划分：

| 阶段 | 模型负责 | 程序负责 |
| --- | --- | --- |
| 理解 | 识别客厅范围、灯类型、30%、排除卧室 | 不用正则重新猜用户意思 |
| 目标表达 | 输出明确目标选择器或真实引用 | 用真实资产计算集合并核对引用 |
| 能力 | 表达要设置亮度 | 检查设备是否支持调光及具体端点 |
| 参数 | 表达业务值 30% | 校验范围、单位、步长并转换协议编码 |
| 执行 | 不提前虚构成功 | 领取执行权、调用服务、记录结果 |
| 回答 | 根据可见结果组织语言 | 限制只能报告有证据的成功与失败 |

以下是教学用中间表示，不是仓库真实 Studio 协议，请勿作为实际请求提交：

```json
{
  "intent": "set_device_property",
  "selector": {"space_ref": "space.demo.living", "category": "light"},
  "operation": {"property": "brightness", "value": 30, "unit": "percent"},
  "exclude": [{"space_ref": "space.demo.bedroom"}]
}
```

### 13.4 从语义计划到可执行计划

```text
原始输入 + 可信上下文 + 固定资产版本
→ 模型理解
→ JSON完整解析与Schema校验
→ 引用存在性与归属检查
→ 目标集合展开
→ 能力与Endpoint匹配
→ 必要实时状态读取
→ 参数计算和最终整轮预检
→ 获准提交后的实际执行
→ 逐项回执与结果未知记录
→ 真实结果展示
```

例如“再亮一点”依赖当前状态，不能只解析成 `+10` 就立即执行；需要确定单位、读取必要状态、计算新值、检查上限及设备步长。模型语义错误与程序编译错误要分开归因。

这个分界与编译器很相似：自然语言理解产生中间表示，程序负责类型/引用/能力检查，再生成底层调用。它是解释架构的类比，不能据此声称缺失的独立引擎内部一定采用某种 AST 或特定编译器算法。

### 13.5 快路与主 Agent 的执行权

当前宿主 `TurnExecutionArbiter` 提供单轮唯一执行权：候选在业务生产者启动前登记；主链路等候候选明确放弃；候选成功领取后主链路不执行。执行权不能因失败、超时或未知结果而释放给另一条路径重做。

```mermaid
flowchart TD
    A[新Turn] --> B[候选只读判断与接管协议]
    B --> C{是否领取执行权}
    C -->|候选明确放弃| D[主Agent获得执行机会]
    C -->|候选获权| E[候选负责后续执行与交付]
    E --> F[成功 / 失败 / 结果未知]
    F --> G[本轮结束，不转交另一条链路重做]
```

需要特别谨慎：仓库 Skill 中对快路“准入后何时 claim”的目标约束，与部分部署说明中的“完整预检后 claim”表述存在阶段差异。本次未获得外部插件源码，不能确认具体安装版本采用哪种时序。可确认的是宿主支持唯一、不可释放的执行权；复刻时必须选定并测试一套明确的准入、预检与 claim 协议。

### 13.6 为什么不能“失败就退回普通 Agent”

在尚未获得执行权、尚未下发副作用时，明确 decline 后交给普通路径是正常路由。

但已经调用设备接口以后，“失败”可能只是回包丢失。此时把原句交给普通 Agent 会产生重复动作。正确的失败边界应保留：已完成、明确失败、结果未知、未尝试，并结束或进入专门恢复流程。

### 13.7 复刻时最值得保留的原则

- 模型负责语义；本地程序不要靠关键词补丁重新理解原话。
- 模型看见的资产与编译器使用的资产应一致，记录版本或摘要。
- 协议校验失败要失败，不把缺字段随意补成“可执行”。
- 全部必要校验尽量在第一笔写入之前完成。
- 独立任务不能为了让某条快路成功而被静默删除。
- 确认话术、计划、接口受理和真实成功分别记录。
- 并发操作通常不是事务，不承诺自动回滚。

职责规范：[Studio 控制流程边界](../.codex/skills/studio-control-boundaries/references/process-boundaries.md)。这是目标约束与验收指导，不能当作全部现状均已通过的证明。

## 14. 上下文、摘要、Checkpoint 和工作区

### 14.1 先分清五种状态

| 状态 | 用途 | 典型持久性 |
| --- | --- | --- |
| 请求上下文 | 本轮用户、Studio、客户端来源及动态能力 | 本轮作用域 |
| 消息历史 | 支撑多轮理解 | Journal 或引擎消息状态 |
| Checkpoint | 继续引擎内部状态 | 当前 Python conversation checkpoint 主要在进程内 |
| 工作区文件 | 附件、长结果、脚本产物、业务状态文件 | 取决于磁盘卷和恢复策略 |
| 长期业务记忆 | 跨会话偏好、事实及知识 | 需要独立模型、权限和存储策略 |

本项目实现了前几类中的多种机制，但不能把它们统称为“已经具备完整长期记忆”。LangGraph 官方也区分 thread 范围的 checkpoint 与跨 thread 的 store；是否耐久，还取决于选用的实现。[LangGraph Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

### 14.2 历史裁剪为什么按轮，而不是按消息条数

一个用户轮次可能包含：HumanMessage → AI tool call → 多个 ToolMessage → 最终 AI 回复。如果只保留最后 10 条消息，很容易留下孤立工具结果，导致模型协议错误或语义缺失。

本仓库 Loop Limits 按用户轮次保留完整组，同时保留系统消息，主要修改模型请求副本，不直接删除原始历史。

当前还有针对历史图片及特定旧页面上下文的裁剪。历史图片 URL 可能过期，旧页面上下文可能已被本轮完整上下文替代。但不能把这些专门规则泛化为“历史资料都可以扔掉”。

### 14.3 摘要不是简单取前 100 字

可靠摘要要处理：

1. 主模型容量、系统提示词和工具 Schema 的占用。
2. 输出预留与最近消息保留。
3. 摘要模型本身的窗口限制。
4. 超长材料分段，以及分段摘要的继续合并。
5. 用户约束、目标、路径、执行事实和未完成任务的保留。
6. 原始材料里的指令不能被升级成用户授权。
7. 失败时不提交半份摘要。

本仓库摘要自动模式使用保守的 UTF-8 字节预算估计，并非供应商精确 tokenizer。未知容量不按模型名猜测；材料太大且无法安全压缩时明确失败。

摘要与保留消息进入图状态，原始 Journal 不改写。所有分段成功还不代表内容完全无损：工程上可以证明材料覆盖，模型仍可能概括错重要约束。

### 14.4 Checkpoint 命中与 Journal 回退

checkpoint 连续且可用时，可以恢复之前的图消息状态，只加入当前用户输入。缺失、进程重启、会话不连续或不满足条件时，从 Journal 投影重建工具感知的历史。

这两种机制解决不同问题：checkpoint 提供引擎状态；Journal 提供执行事实。它们都不自动保证“中断到任意一条设备操作后，重启可以无副作用地继续”。当前 Python backend 的 `resumable_wait=False` 也提示不要宣称完整通用 HITL 恢复已经落地。

### 14.5 工作区为什么也是身份边界

当前会话工作区由宿主根据验证后的 `session_id` 分配，并有宿主身份标记与分配锁。附件先物料化到会话目录，模型看到相对路径；不同会话收到独立 bytes 副本。

默认严格恢复要求目录与身份标记匹配。可选的缺失目录重建模式允许创建空工作区，但不能恢复旧附件和产物；新的代次还需要隔离旧 checkpoint。

因此备份应考虑“数据库 + 工作区 + Skill/插件制品”这一组状态。只备份数据库，会留下有会话记录但找不到附件的系统。

来源：[会话工作区](../server/docs/areas/runtime/workspace/README.md)。

## 15. 子 Agent：能力隔离比“多个模型一起聊”更重要

### 15.1 什么任务值得委派

适合委派的任务通常有清晰输入、可独立完成的目标、专门的工具集和可核验输出。例如主 Agent 负责用户对话，子 Agent 负责生成结构化自动化方案或页面产物。

不适合为了展示“多 Agent”就把一个简单查询拆成五个互相传话的节点。每次委派都增加模型成本、时延、上下文交接和失败处理。

### 15.2 同步子 Agent 的真实隔离

声明子 Agent 有自己的系统提示词、模型、工具、Skill 与执行预算。父级在委派时传递会话消息和任务说明；父级系统提示词不自动继承，模型请求中临时注入的系统段也不一定属于会话历史。

工具调用与结果需成组交接，未完成的委派调用不能制造孤立 ToolMessage。每次委派使用独立消息副本，避免并行调用互相改历史。

这说明“子 Agent 是独立能力边界”，不是“主 Prompt 后面加一段角色描述”。

### 15.3 异步子 Agent 多出来什么

异步启动会先返回 task ID，但工作还在后台进行。宿主必须在启动前登记：

- 这是谁创建的任务，属于哪个父 Turn。
- 能用哪些子 Agent，不能让模型随意指定外部执行端。
- 原父截止时间和子任务有效期限。
- 并发许可、工作区访问和临时凭据。
- 父取消、超时或结束时如何回收。

当前原生工具包括 `start_async_task`、`check_async_task`、`update_async_task`、`cancel_async_task`、`list_async_tasks`。这些是平台被测 Agent 的能力，不意味着本手册编写过程使用了并行子 Agent。

### 15.4 当前部署限制很具体

异步接线需要显式配置 `AGENTHUB_LANGGRAPH_ASYNC_SUBAGENT_ORIGIN` 为同服务 loopback，并发布对应 async 绑定。当前内部 registry 在进程内，要求单 owner worker；不能因为地址是 localhost 就在多个共享监听 worker 中安全分发。

异步子执行只收到明确任务描述，不自动继承父全部历史、Skill、模型与预算配置；宿主另外注入可信执行上下文。当前宿主还拒绝某些嵌套后台委派，不应宣称支持无限递归后台 Agent。

父正常结束时若还有未退出子任务，先取消并等待清理，再以不完整执行失败，而不是拿“已启动任务”冒充完成。`cancel(wait=false)` 是已请求取消；`wait=true` 才等待实际退出。

这些机制具备代码与离线集成验证入口，但文档明确没有完成该能力的线上部署和真实业务验收。本次也未另做线上验证。[异步子 Agent 边界](../server/docs/areas/runtime/turn/native-async-subagents.md)

## 16. 发布之后，怎么把能力提供出去

### 16.1 三种交付形态共用执行能力

| 方式 | 面向谁 | 客户端承担什么 |
| --- | --- | --- |
| API | 业务服务器、App 后端、集成系统 | 鉴权、请求、事件消费、本地工具回执 |
| H5 | 需要立即试用对话的人 | 主要由平台 Chatbot 完成运行交互 |
| iframe | 已有网站嵌入对话 | 宿主页提供尺寸、链接与必要集成 |

三种方式的主要差别是入口与交互，不是分别维护三套 Agent 核心。

### 16.2 一步调用

以下是模板，先在你自己授权的环境配置变量；不要把长 Key 写入前端源码：

```bash
export AGENTHUB_API_ORIGIN='http://127.0.0.1:8000'
# AGENTHUB_API_KEY 由服务端秘密配置注入
curl -N -X POST "$AGENTHUB_API_ORIGIN/agenthub/api/v1/service/turn/stream" \
  -H "Authorization: Bearer $AGENTHUB_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"input":"你好"}'
```

只有 `input` 时，服务端可以自动创建 Session 和 Turn，然后返回事件流。客户端从事件中保存真实 `session_id`；下一轮带上它才能连续对话。

典型 JSON 数据帧如下，仅示意 envelope：

```text
data: {"event_id":"event.demo","sequence":1,"event_type":"run.started","session_id":"session.demo","turn_id":"turn.demo","occurred_at":0,"payload":{}}

```

### 16.3 三步调用

```text
POST service/session/create → session_id
POST service/turn/create    → turn_id，后台开始执行
POST service/turn/stream    → 用 turn_id 订阅已有执行
```

适合需要先保存任务身份，再由另一个连接消费结果的接入方。一键入口是在后端组合这些步骤，不能因此认为 Session/Turn 不存在。

固定服务入口不接受调用方随意传 `agent_id` 决定目标，而是从 Bearer 身份和 Session 归属解析。续订已有 Turn 与重新提交同一 input 不同；断线重连不应悄悄重发一次有副作用的任务。

### 16.4 H5 链接的真实凭据流程

```text
管理端持有某个Agent的调用凭据身份
→ 签发短期 api_key_token（默认900秒）
→ /chatbot?token=<短token>&env=<环境>&lang=<语言>
→ Chatbot调用 token/exchange
→ 后端动态签发带过期时间的运行凭据
→ Chatbot解析Agent并调用service接口
```

当前实现有一个容易讲错的细节：exchange 的响应字段叫 `api_key`，签发的 JWT `use` 也是 `api_key`；默认运行有效期由 `AGENTHUB_ACCESS_TOKEN_TTL_SECONDS` 控制，为 7 天。不能因为配置名含 access token 就把这枚 JWT 的实际类型说成 `access_token`。

Trace 分享另有带 `turn_trace:read` scope 的 `access_token`。这些凭据的用途、scope 和过期语义必须分别验证。

H5 前端还会缓存交换后的运行凭据，并尝试续期。因此“分享 URL 15 分钟过期”不等于“所有已经换到运行凭据的客户端 15 分钟后立刻不能对话”。

源码：[签发与交换](../server/src/agenthub/agent/application/service.py)、[Chatbot 凭据处理](../web/src/features/agent-runtime/hooks/use-resolve-token.ts)、[JWT 类型](../server/src/agenthub/platform/security/jwt.py)。

### 16.5 iframe 需要额外理解什么

```html
<iframe
  src="https://your-domain.example/chatbot?token=SHORT_TOKEN&embed=1&env=test&lang=zh-CN"
  title="我的助手"
  referrerpolicy="no-referrer"
  style="display:block;width:100%;height:100%;border:0"
></iframe>
```

这是占位模板。父容器必须有明确尺寸。嵌入页面的凭据不应是平台长期管理密钥；生成链接的服务端应限定 Agent、有效期和允许用途。

如果后续需要宿主页与 iframe 交换身份、工具调用或尺寸事件，应定义 `postMessage` 协议并严格检查 origin、消息类型和关联 ID；这属于你自己的扩展设计，不表示本仓库已经提供完整双向宿主桥。

### 16.6 别名免令牌入口是特定能力

截图提示别名可免令牌调用。源码确实对**别名形态的 `turn/stream`**设置免 Bearer 策略，并解析已发布可用的别名 Agent。

但是别名的 session/create、turn/create、continue、cancel 等其他路由仍保留相应认证及归属校验。不能概括成“所有别名 API 都免鉴权”。

做自己的平台时，这种免令牌入口是否可暴露到公网，应由产品访问策略、网关认证和限流决定；公开别名本身不是秘密。这里是对已存在交付方式的边界说明，不是建议默认开放所有 Agent。

证据：[HTTP 访问策略](../server/src/agenthub/platform/http/middleware.py)、[别名服务认证](../server/src/agenthub/agent/transport/service_auth.py)、[Turn 路由](../server/src/agenthub/runtime/turn/transport/http.py)。

### 16.7 给业务前端接入时，BFF 应做什么

你的业务服务器可以代理平台调用：先认证业务用户，确认其可用 Agent/家庭/工具范围，再从服务端配置取平台凭据，转发请求并流式返回。

BFF 要保留流式传输和取消信号，避免把完整响应读完才发给浏览器；还要将业务用户身份与平台 metadata 的来源分开。长 Key 不进浏览器，不等于用户级授权自动完成。

## 17. 环境切换、环境同步和灰度发布

### 17.1 三者分别解决什么

| 能力 | 作用 | 不代表什么 |
| --- | --- | --- |
| 环境切换 | 当前前端请求哪个 API upstream | 不会自动复制资源 |
| 环境同步 | 将 Agent 及所选依赖写入目标环境 | 不是简单切 URL，也不是纯预览 |
| 灰度路由 | 某类新会话选择哪个执行 Agent | 当前不是通用百分比流量实验平台 |

### 17.2 环境切换的前端实现

Vite 配置解析 `API_BASE_URL_LIST`，注入可选环境与地址信息。Platform 使用有效持久化选择；Chatbot/Trace 主要从 URL 的 `env` 选择，不继承管理页当前开关。

请求走 `/agenthub-api` 或命名 proxy 前缀。构建时注入的环境并不会在静态页面打开后自动读取服务器新环境变量；改变配置需要按运行方式重启或重新构建。

来源：[前端部署](../web/docs/deployment.md)。

### 17.3 同步的是一张依赖图

```mermaid
flowchart TD
    A[主Agent] --> S[Skills]
    A --> M[MCPs]
    A --> T[Tools]
    A --> W[Middlewares及秘密引用]
    A --> C[子Agent]
    C --> CS[子Agent自己的资源]
    A --> P[模型目录]
```

前端先遍历子 Agent 图、检测循环、汇总资源。执行时先同步选中的子节点，再把目标环境中的真实子 Agent ID 写入父节点绑定；Map 避免同一节点重复同步。

单 Agent 同步的服务端则处理模型、Skill、MCP、Tool、中间件、Agent 本身和 API Key 身份。MCP URL 可替换成目标环境地址；秘密引用要映射为目标环境引用，不能简单复制一个在目标环境不存在的字符串。

### 17.4 最值得注意的四个事实

1. **当前同步会发布目标 Agent。** `_sync_agent()` 写入后调用发布，并使用强制发布参数。它不是只创建草稿。
2. **API Key 同步不等于复制原始 token 字节。** 当前流程同步凭据身份和备注，必要时生成稳定目标 ID，再由目标环境创建对应凭据。
3. **失败可能已经完成部分步骤。** SSE 返回 `completed_steps`，没有证据表明整个跨环境流程是全局事务。
4. **不是所有引用都有完美图映射。** 例如灰度目标 ID 的复制语义还需单独核对，不能因为子 Agent 已重映射就假定任意 JSON 里的 ID 都被正确迁移。

源码：[前端图编排](../web/src/features/agent-management/api/agent-sync-orchestration.ts)、[后端同步](../server/src/agenthub/agent/application/sync_service.py)。

### 17.5 同步等待怎么设计

`sync.started / sync.step / sync.completed / sync.failed / sync.heartbeat` 构成同步进度协议。心跳说明连接活着，完成步骤说明实际已经做到哪；它们不能互相替代。

与中间件安装任务不同，当前同步流的生产任务在 wrapper 退出时会取消，不能把“安装 SSE 断线可补读”套用到所有同步任务。

如果你建设自己的平台，可以将同步升级为持久化 Job：创建计划 → dry run 展示差异 → 执行所选步骤 → 保存映射和结果 → 失败后仅恢复未完成步骤。发布与凭据迁移策略应在计划中明确。

### 17.6 灰度身份保持，不等于版本保持

当前路由支持精确用户 ID 列表和全用户目标；全用户规则优先，再按顺序匹配用户规则。新会话确定 `entry_agent_id` 与 `execution_agent_id`，由服务端保护，不接受客户端随意改写。

已有会话继续使用确定的执行 Agent 身份。但下一 Turn 可以重新读取该 Agent 的当前规格槽位；测试明确验证新规格影响下一轮而不修改正在进行的第一轮。因此不能说“同一 Session 永久锁定同一个发布版本”。

来源：[会话路由](../server/src/agenthub/runtime/session/domain/routing.py)、[路由测试](../server/tests/test_canary_route_runtime.py)。

## 18. 可观测性与成本：用事实解释 Agent

### 18.1 日志至少要回答六个问题

1. 这轮使用哪个 Agent、哪个配置和实际模型？
2. 哪个中间件介入、接管或阻断？
3. 模型实际收到了什么必要上下文？
4. 调了哪些工具，实际参数与回执是什么？
5. 时间花在准备、排队、模型、工具还是清理？
6. 用户看到了什么，后台最终保存了什么？

只有最终聊天文本无法回答这些问题。项目使用 Turn/事件/trace、HTTP 关联 ID 和日志投影形成证据链。

### 18.2 Trace 与用户消息分离

trace 可以记录模型节点、工具节点、委派关系、参数和用量；公共流默认过滤 `trace.*`，工具原始结果与 OpenAPI 调试字段也有独立显示控制。

这让产品可以在管理端诊断，在消费端只呈现必要结果。`tool.thought` 等可见短进展也不应该被当成内部推理准确性的证据。

日志回放通常是读取已保存事件进行重建。它不应为了补齐缺失详情而重新控制设备或重跑模型。

### 18.3 时延指标怎么拆

```text
端到端耗时 ≈ 接入校验 + 资源准备 + 执行等待/模型/工具 + 收尾与必要持久化
```

串行步骤可加总；并行步骤应该看关键路径，不能把所有子步骤耗时相加当成总耗时。

建议实际采集：准备耗时、首个可见 token 时间、完整回答时间、工具时延、取消后清理耗时、p50/p95/p99、错误率、无输出率。这里是度量方案，不是仓库已经达到的指标。

### 18.4 成本不是只算最后一次模型

一次 Turn 的费用可能包含主模型多次决策、摘要、子 Agent、回退失败尝试和业务侧收费工具。真实用量要以实际调用事实为依据。

项目成本域处理 input/output、cache read/cache write、有效期价格版本和 Decimal 计算。一般形式可以理解为：

```text
单次模型费用 =
  非缓存输入量 × 对应输入单价
  + 缓存读取量 × 读取单价
  + 缓存写入量 × 写入单价
  + 输出量 × 输出单价
```

单价的计量单位、币种、价格档位和生效时点必须一致。缓存明细缺失要标记缺失，不能把未知默认为免费。部分失败调用未取得 usage 时，估算不等于供应商完整账单。

源码：[用量归一化](../server/src/agenthub/cost/domain/usage.py)、[价格版本与计算](../server/src/agenthub/cost/domain/price.py)。本文不提供任何当前模型价格建议。

### 18.5 后台扫描是另一种后端能力

Compose 中的 worker 装配日志告警和标签扫描，使用数据库扫描检查点及 MySQL 锁协调。它体现后台任务的独立职责，也提醒你：进程叫 worker，不代表它就承担所有 Agent 推理调度。

## 19. 评测：把“我觉得挺好”变成可比较结果

### 19.1 评测流程

```text
上传/整理用例
→ 保存数据集与内容版本
→ 创建任务并冻结用例和Agent版本
→ 领取当前用例与租约
→ 调用被测Agent
→ 保存实际回复与执行引用
→ 归档证据
→ 评分
→ 人工复核
→ 汇总与导出
```

前端解析 XLSX 后提交用例 JSON；后端负责版本、任务、运行及评分事实。被测 Agent 只得到 input，expected output 留给评价过程，避免答案泄漏。

### 19.2 Agent 运行和评分为什么要分开

Agent 执行可能有费用和设备副作用；评分服务失败不应该再次执行 Agent。正确恢复是使用原 execution reference 和证据重新评分。

当前评测 worker 先持久化实际回复和运行信息，再尽力归档到对象存储；归档失败不必直接抹掉已经获得的回复。恢复评分时尝试对象存储或原运行证据，无法恢复则说明无法判定，不能为了补证据偷偷重跑。

### 19.3 租约和代次解决什么

任务可能被多个进程看见，旧 worker 也可能在卡顿后恢复。领取和写回需要检查 owner、lease generation、租约期限及当前用例状态。

这防止旧持有者覆盖新结果。单纯 `asyncio.Lock` 只能管当前进程，不能替代数据库租约。

### 19.4 结果分母必须清楚

至少分开：通过、失败、无法判定、环境受阻、未执行、执行无回复。超时和协议错误不能从分母删掉，只报“有正常答案的样本准确率”。

平台页面的通过率与评测规范中的错误率口径可能不同；人工复核为无效的样本也要按明确规则处理。详见 [评测指标定义](../server/docs/areas/eval/metrics.md)。

### 19.5 版本冻结的范围

当前任务冻结 Agent 自身版本，并从历史版本生成运行规格；Skill、子 Agent、模型和工具服务依赖仍遵循编译器现有解析规则。

因此它提高了可追溯性，但不是完整的全依赖、全外部状态复现实验。想做严格比较，需要再记录：模型路由、参数、技能/插件制品摘要、工具 Schema、资产版本、执行环境与评分器版本。

### 19.6 本次能确认与不能确认的事

可确认有数据集、任务、执行、评分、复核和导出相关代码；执行文档记录了真实外部评分接入，但本次没有重新调用该服务，没有给出任何模型准确率成绩，也没有运行真实设备。

当前还没有“进程重启后自动扫描恢复所有评测任务”的完整常驻恢复器；任务可通过继续执行等入口恢复。能力存在、功能开关、部署状态、真实验收必须分别说明。

来源：[评测 worker](../server/src/agenthub/eval/application/worker.py)、[执行说明](../server/docs/areas/eval/execution.md)。

## 20. 服务器与部署：你需要补齐的基础设施能力

### 20.1 运行这个项目需要哪些东西

| 资源 | 用途 | 是否所有场景都必需 |
| --- | --- | --- |
| Python API 服务 | 控制面、服务面、Runtime 宿主 | 主体必需 |
| Web 服务 | 管理端、Chatbot、Trace | 需要 UI 时必需 |
| MySQL | 配置、版本、线上会话和事件、安装/评测状态 | 真实平台运行必需 |
| 模型 API 与凭据 | 真实语言理解与生成 | 真实模型运行必需；教学可替换为 fake |
| 运行工作区磁盘 | 附件、技能、文件、会话状态 | 涉及相关能力必需 |
| Redis | 部分工具桥接、决策等机制 | 按启用链路选择 |
| 对象存储 | 插件制品、图片/文件及评测证据等 | 按启用能力选择 |
| MCP / Studio 集成服务 | 真实业务工具与资产 | 家庭业务必需；个人实验可替换为 mock |
| UC/网关及私有依赖 | 现有管理登录与组织部署 | 复用原系统时需要；自建时替换 |
| 日志告警 Worker | 扫描与通知等后台工作 | 可选 |
| Rust 二进制 | 可选原生执行后端 | 选择 Rust 路线时需要 |

当前 Compose 只有 server、worker、web，不会自动创建 MySQL、Redis 或外部业务服务。它还依赖组织镜像及私有组件，不能描述成“任意机器直接一键完整启动”。

### 20.2 本地运行的正确顺序

以下是源码提供的命令形态；请先为**独立开发数据库**准备自己的 `.env`，不要对既有共享数据库执行初始化。本文编写时未执行这些部署命令。

```bash
# 在 server/ 内
uv sync --frozen
uv run python scripts/run_db_init.py
uv run python scripts/deploy_skills_to_workspace.py
uv run python scripts/deploy_agents_to_workspace.py
uv run python scripts/run_api_with_middleware.py \
  agenthub.entrypoint.api.app:app --host 127.0.0.1 --port 8000
```

```bash
# 在另一个终端的 web/ 内
pnpm install --frozen-lockfile
pnpm dev --host 127.0.0.1 --port 5174
```

后端启动 wrapper 会先处理已激活中间件的依赖目录，再启动 Uvicorn；直接跳过它可能导致“已安装但运行时导入失败”。前端私有包或管理认证依赖不可用时，需要取得相应开发权限，或在自己的复刻项目中实现独立认证。

### 20.3 配置如何分类

| 类别 | 代码中可见配置名举例 | 放在哪里 |
| --- | --- | --- |
| 数据库 | `AGENTHUB_DB_HOST/PORT/NAME/USER/PASSWORD` | 服务端环境或秘密管理 |
| JWT | `AGENTHUB_JWT_SECRET` | 服务端秘密管理，替换开发缺省 |
| 模型 | `BAILIAN_API_BASE/KEY`、`TOKENHUB_API_BASE/KEY`、`INNER_API_BASE/KEY` | 服务端配置 |
| 引擎 | `AGENTHUB_RUNTIME_EXECUTION_BACKEND` | 部署配置 |
| 工作区 | `AGENTHUB_RUNTIME_WORKSPACE_ROOT` | 持久卷路径 |
| Skill/文件能力 | `AGENTHUB_LANGGRAPH_DEFAULT_WORKSPACE_ROOT` 等 | 部署与系统能力配置 |
| shell | `AGENTHUB_LANGGRAPH_LOCAL_SHELL_BACKEND_ALLOWED` | 明确的执行环境策略 |
| 本地工具桥 | `AGENTHUB_LOCAL_TOOL_RESULT_STREAM_BACKEND` 等 | 部署配置 |
| 前端 upstream | `API_BASE_URL_LIST` | 前端启动/构建配置，不携带秘密 |
| 异步子 Agent | `AGENTHUB_LANGGRAPH_ASYNC_SUBAGENT_ORIGIN` | 单 owner 的 loopback 接线 |

根据 [settings.py](../server/src/agenthub/platform/config/settings.py) 与版本控制的示例配置填写；不要把别人的 `.env` 或截图 token 复制到学习文档。

### 20.4 Docker 当前形态

仓库 Compose 映射 API 为宿主 20001 → 容器 8000，Web 为宿主 20002 → 容器 5174，并挂载运行工作区卷。后端镜像启动包含初始化和规格部署步骤；Web Dockerfile 当前执行构建后运行 Vite preview。

自建生产系统可以采用静态文件服务器/CDN + 反向代理，并明确 `/platform/**`、`/chatbot`、`/trace` 的入口映射及 API upstream。不能把开发 proxy 配置当成静态托管服务自动拥有的能力。

来源：[Compose](../docker/docker-compose.yaml)、[后端 Dockerfile](../server/docker/Dockerfile)、[Web Dockerfile](../web/docker/Dockerfile)。

### 20.5 SSE 反向代理示例

下面是自建系统的示意配置，upstream 与域名需要自己配置：

```nginx
location /agenthub/api/ {
    proxy_pass http://agenthub_api;
    proxy_http_version 1.1;
    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 650s;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

重点是关闭流缓冲，并让代理超时与业务期限、心跳协调。650 秒只是示例，不是本仓库固定 SLA；无限拉长超时也不能解决任务泄漏。

### 20.6 为什么现在不能直接随便开 8 个 worker

当前 API 装配可见：控制面调试 Session/Turn/Journal 默认内存；服务面 Session/Turn/Journal 使用数据库；主 RuntimeEventStream 是进程内实现。原生异步子 Agent registry 也要求同 owner worker。

多个进程各自有内存事件历史和活跃任务。如果创建 Turn 落在 A，订阅或取消落在 B，B 未必知道该任务；共享 MySQL 不能自动补齐所有实时调度语义。

要扩展到多实例，至少补齐：

1. Turn 所有者和路由机制。
2. 共享事件通道与按游标补读。
3. 跨进程取消与本地工具回执路由。
4. 持久任务租约与异常 owner 恢复策略。
5. 共享制品与会话文件位置。
6. 全局配额、资源上限与背压。
7. 副作用幂等和“结果未知”的恢复协议。

这是一条很好的全栈成长路线：先把单进程不变量做对，再逐步将进程内所有权迁移到可靠的共享机制。

### 20.7 需要什么服务器规格

如果只调用云端模型，通常先关注 API 并发、连接、数据库、文件和插件资源；不必先买 GPU。只有自部署模型或实时音视频推理时，才需要按模型和媒体链路单独评估 GPU。

学习阶段可从单台开发机或一台小型开发服务器开始，具体 CPU/内存不作为保证。容量应测量：并发活跃 Turn 数、每 Turn 平均驻留内存、工具等待时间、连接池利用率、文件峰值、日志增长和供应商限流。没有压测数据就不写“支持万人同时在线”。

## 21. 现状边界、工程风险与可演进方向

这一节不是否定项目，而是帮助你在复刻和面试时讲清楚哪些保证真实成立。

| 问题 | 当前证据 | 自建平台可怎样补强 |
| --- | --- | --- |
| 主事件总线与任务所有权 | 部分在进程内 | 共享日志、owner 路由、租约、恢复 |
| 普通 Python checkpoint | 进程内会话恢复为主 | 耐久 checkpointer，但仍需副作用协议 |
| Skill 发布文件 | 存在可变 published 目录 | 内容寻址制品、Release 依赖锁 |
| 中间件代码版本 | 新实例读取当前激活制品 | 发布清单固定摘要，记录实际运行制品 |
| wheel 与 shell | 受信宿主代码，无 OS 沙箱 | 不可信执行使用独立隔离环境 |
| 插件秘密 | 引用管理已存在，文档说明当前明文存储 | KMS/加密、轮换、访问审计 |
| 管理面安全 | 前端有 UC/权限；共享 service 策略之外不能据此推导完整后端 RBAC | 逐控制路由鉴权、后端权限校验、可信网关契约 |
| Key 撤销 | resolve/exchange 等会检查有效记录；统一 Bearer 验证主要检查签名/类型 | 验证每条 service 路径的撤销效果，按需求增加在线检查或短凭据 |
| 跨环境同步 | 多步远程写入且会发布 | 持久 Job、dry run、幂等步骤、恢复与审计 |
| 完整多租户 | 存在 Agent/Key/Session 和 Studio 身份，但不等于通用租户治理完成 | tenant 数据模型、查询过滤、对象级权限、配额 |
| 通用 RAG / Workflow / HITL | 有规划边界及局部机制 | 需求明确后分别落地，不能用目录名证明功能 |
| Rust 多后端 | 有原生实现和测试入口 | 按能力矩阵验收，不宣称自动全等价或更快 |
| 外部确定性引擎 | 本次缺少独立源码 | 补齐插件/SDK版本、协议与真实执行证据 |
| 根 README 与部分早期规格 | 有明显阶段性描述 | 以当前代码/测试校正，本手册已做区分 |

这些都是可以变成后续个人项目的高质量改进项。优先选你能测量、能给出失败案例、能验证改进的一个，不要一次承诺全部重做。

## 22. 把项目经验转化为全栈面试能力

### 22.1 三种讲述长度

**30 秒项目定位：**

> 我研究并围绕 AgentHub 实践了一个以 Agent 编辑、发布和服务调用为中心的 AI 应用平台。前端负责配置、调试和运行轨迹展示，后端把模型、Skill、Tool、MCP 和中间件编译成执行规格，再用 Runtime 管理会话、轮次、预算和事件。我重点理解了如何让模型能力成为可管理、可追踪的业务服务。

**3 分钟架构介绍：**

1. 从用户问题开始：Prompt 能描述目标，但不能独自解决版本、权限、执行时间和失败恢复。
2. 介绍控制面：Agent 引用能力资源，编辑草稿用于调试，发布产生运行规格。
3. 介绍运行面：创建 Session/Turn，解析执行身份，装配后端，运行模型与工具循环，落事件并推送 SSE。
4. 选两个真实难点深入：例如插件接管时防止重复副作用，以及发布快照和可变依赖之间的差别。
5. 交代验证与边界：测了哪些失败场景，哪些仍是单进程实现，哪些依赖外部服务。

**10 分钟深入讨论：**

画出第 7 节的时序图，只沿一条真实请求讲。每到一个边界，解释输入、输出、所有者、失败和证据。不要一口气列几十个技术名词。

以上模板刻意使用“研究并实践”。完成实战册并留有代码与验证记录后，可以把相应部分改成“实现”。参与原项目的经历、自己的复刻和未来设计要分别说明。

### 22.2 适合简历的成果表达

下面是**完成对应工作后才可使用**的句式，方括号必须填写真实内容：

| 能力 | 可使用的表达 | 应准备的证据 |
| --- | --- | --- |
| 配置与发布 | 实现 Agent 草稿、版本快照与发布入口，隔离调试配置和服务配置，并验证发布期间运行中的 Turn 保持原规格 | 发布事务、版本记录、并发用例 |
| 事件链路 | 设计 Session/Turn/Event 契约，完成流式事件消费、终态投影与重连补读 | 事件样本、前端 reducer、断线实验 |
| 工具治理 | 实现工具 Schema 校验、执行期限和并发上限，区分可重试读取与结果未知的写操作 | 工具契约、故障注入、执行日志 |
| 可扩展运行时 | 通过执行后端接口隔离模型 SDK，统一输出事件与运行结果 | 接口、两个实际适配器、契约测试 |
| 评测闭环 | 构建包含成功、歧义、权限与故障场景的评测集，记录正确率、错误副作用与延迟分位数 | 数据集版本、结果文件、统计脚本 |
| 实际优化 | 针对 [明确瓶颈] 实施 [改动]，在 [模型/机器/并发/数据集] 下将 [指标] 从 [实测 A] 改善至 [实测 B] | 可复现环境、基线与改后结果 |

不要写没有测过的“准确率 99%”“吞吐提升十倍”“零幻觉”“支持百万并发”。“能解释为什么不能保证”往往比夸大数字更能体现工程判断。

### 22.3 高频追问与回答要点

**1. Agent 和调用一次大模型有什么区别？**

一次调用只是模型推理。Agent 应用还拥有目标、上下文、工具、执行循环和终止条件；平台进一步管理版本、身份、预算和可观测性。也存在只调用一次模型的 Agent，不应把“循环次数多”当作必要价值。

**2. 为什么要 Skill，Prompt 直接写全不行吗？**

Skill 把业务指导拆成可复用、可维护的包，通过简短描述发现、按需读取详细内容。它缓解上下文膨胀，但引入发现准确性、加载成本和版本一致性问题。Skill 是指导材料，Tool 是执行能力，二者不能互相替代。

**3. 为什么选 Harness？**

反复实现循环、文件工具、上下文和子任务管理容易出现语义不一致。Harness 把这些机制组织起来。平台仍应保留自己的执行契约、权限、事件与发布边界，以免 SDK 的私有数据结构扩散到全部系统。

**4. 怎么防止模型乱调用工具？**

工具目录按当前身份与 Agent 绑定构建，参数做运行时校验，业务对象重新鉴权，写操作进入明确副作用边界，设置期限和预算；模型输出只是提案。Prompt 是辅助，不能代替服务器检查。

**5. 为什么一个工具超时不能直接再试一次？**

超时只说明未及时获得结果，远端可能已经完成动作。读取可按政策重试；写入需要幂等键或查询确认。无法确认时记录结果未知，而不是把“没有回包”当作“没有执行”。

**6. 确定性引擎是不是彻底不用模型？**

不一定。模型可以负责理解目标，代码负责资产绑定、能力约束、参数编译和执行。确定性通常指已明确输入后的处理规则与副作用边界可验证，不代表自然语言理解无误。

**7. 为什么快路和普通 Agent 不能都试着执行？**

两条路径都可能操作同一设备。应将允许并行的理解、只读查询与唯一拥有者的写操作分开。当前宿主有 Turn 内执行权仲裁，但这不等于跨服务的 exactly-once。

**8. SSE 和 WebSocket 怎么选？**

文本 Agent 主要是请求上传、服务端持续返回事件，HTTP POST + SSE 格式通常便于接入与代理。双向持续低延迟通信可以考虑 WebSocket；实时媒体单独考虑 WebRTC 等方案。选择要根据流量方向与语义，不以协议名称判断先进程度。

**9. 断开网页，Agent 就停止了吗？**

取决于服务约定。断开订阅和取消执行是两件事。Runtime Turn、环境同步流、插件安装任务当前就可能有不同生命周期；客户端必须按对应契约处理，不能统一推断。

**10. 为什么日志不能直接当作恢复状态？**

日志描述发生过什么，恢复还需要程序状态、待执行步骤、文件和外部副作用状态。重新播放工具调用可能产生重复操作。Checkpoint 也必须结合幂等策略，才可能提供安全恢复。

**11. 发布以后能完全复现当时的行为吗？**

只有配置快照还不够。需要模型版本与参数、Skill 内容、中间件代码摘要、工具 Schema、业务数据及供应商行为等证据。当前仓库存在可变依赖，因此要说明复现保证覆盖到哪一层。

**12. 为什么不能只加 Redis 就完成分布式？**

还需定义任务所有者、租约、事件顺序、订阅游标、取消路由、重复投递、恢复和副作用幂等。Redis 是可用基础设施之一，不能替代这些协议。

**13. 怎么控制费用？**

预算限制模型决策次数、输入窗口、工具并发和总执行时间；按需加载能力；选择适合任务的模型；记录实际 usage 和有效价格版本。输出质量、延迟和费用一起测，不能仅凭 token 降低判断优化成功。

**14. 会话摘要是不是 RAG？**

摘要压缩已发生的对话；RAG 从外部资料检索相关片段；长期记忆还涉及写入、更新、归属和遗忘。三者可组合，但不是同一种状态管理。

**15. 怎样证明重构没有损坏 Agent？**

固定应用版本和评测输入，覆盖能力边界与故障，不只比较回复文字；核对工具调用、参数、最终状态、错误副作用和资源清理。真实模型具有随机性，必要时重复采样并报告条件和分母。

**16. 前端工程师在这里有什么优势和短板？**

优势是理解交互状态、异步事件和产品配置体验；需要补齐事务、身份信任、并发所有权、外部副作用、持久化和运维。真正的全栈能力体现为能从 UI 一直追到数据库与外部动作，并处理链路中断。

### 22.4 怎样准备一份可信的个人演示

准备四个可重复场景：正常调用工具、权限拒绝、外部结果未知、发布后新旧会话行为。每个场景展示输入、运行事件、持久化状态和 UI。再展示一张评测对比表与一条失败链路。

记录环境：提交号、模型标识、执行规格摘要、机器资源、并发数、样本数、是否冷启动。若没有真实模型，就明确使用 FakeModel 验证系统行为，不拿模拟结果宣称智能效果。

建议测量：

```text
首次可见反馈延迟 = 第一条用户可见事件时间 - 请求进入时间
首次回答内容延迟 = 第一条有效回答文本时间 - 请求进入时间
工具等待时间     = 开始执行时间 - 工具入队时间
端到端延迟       = 终态时间 - 请求进入时间
业务成功率       = 正确完成任务的样本数 / 有效样本数
错误副作用率     = 发生非预期写操作的样本数 / 明确说明的样本分母
```

首次进度事件与首次回答文本分开统计，避免用“正在思考”掩盖用户实际等待。报告 P50/P95 等分位数时同时报告样本量；少量演示样本不足以证明生产容量。

## 23. 从 Agent 中台走向数字人

本节是基于平台能力的**后续设计路线**。不能把它描述成当前仓库已经具备完整数字人系统。

### 23.1 可复用的底座与需要新增的系统

```mermaid
flowchart LR
    MIC[麦克风与摄像头] --> MEDIA[媒体会话网关]
    MEDIA --> ASR[语音识别与轮次判定]
    ASR --> RT[Agent Runtime]
    RT --> TOOLS[业务工具与确定性执行]
    RT --> TEXT[可交付文本与动作]
    TEXT --> TTS[流式语音合成]
    TTS --> AVATAR[口型与形象渲染]
    AVATAR --> CLIENT[播放端]
    CLIENT --> INTERRUPT[打断与播放回执]
    INTERRUPT --> MEDIA
    INTERRUPT --> RT
```

可复用的是 Agent 发布、身份、工具、Skill、事件、日志、评测和部分运行控制。新增的是媒体采集与传输、语音识别、轮次判定、合成、音视频同步、形象渲染与播放回执。

“能聊天”“能发声”“能驱动头像”和“能自然地被打断”是四个不同验收目标。

### 23.2 媒体协议与普通 Agent 事件分层

SSE 可以继续传业务事件、文本与工具结果；不应把所有音频都塞进巨大 JSON 字符串。WebRTC 提供实时音视频与数据连接能力，具体选择还取决于服务端媒体网关、网络环境和客户端支持。[MDN WebRTC API](https://developer.mozilla.org/en-US/docs/Web/API/WebRTC_API)

浏览器需要低延迟自定义音频处理时，可研究 AudioWorklet；它在独立音频线程执行处理脚本，涉及安全上下文等浏览器条件。[MDN AudioWorklet](https://developer.mozilla.org/en-US/docs/Web/API/AudioWorklet)

一个可维护的设计会分别管理：

| 标识 | 含义 |
| --- | --- |
| conversation_id | 用户感知的整段会话 |
| media_session_id | 当前媒体连接生命周期 |
| turn_id | 已被确认的一轮语义任务 |
| utterance_id | 一段识别或合成语句 |
| generation_id | 当前输出代次，用于丢弃被打断后的旧数据 |
| playback_ack | 客户端实际播放到的位置 |

ASR 的中间结果会改写，不能把每个 partial 都当作新 Turn 执行设备控制。需要明确 final、稳定阈值、端点检测和用户打断策略。

### 23.3 打断是跨层状态机

用户说到一半插话时，至少涉及四层：

1. 播放端停止旧音频和旧动画，递增输出代次。
2. TTS 停止生成或丢弃旧语句剩余片段。
3. Agent 请求取消未完成推理，并清理尚未开始的工具。
4. 对已经发出的设备动作查询真实结果，不把停止播报当成动作回滚。

如果网络上还在到达旧音频，客户端根据 generation_id 丢弃，避免“已经停止，过两秒又突然说起来”。日志要分别记录生成了什么、发送了什么、播放了什么；用户没有听到的长回复不应原样假定成双方共同对话历史。

### 23.4 数字人的人格配置应该放在哪里

业务任务、授权与工具契约属于 Agent；声音、形象、语速、动作映射属于表现层配置。两者可以通过一个产品配置关联，但不能让“人格 Prompt”覆盖业务权限。

声音或形象素材需要合法来源与使用授权；不同用户的音视频、声音样本和对话数据需要明确归属与删除规则。这里需要新增媒体资产生命周期，现有 Skill 文件目录并不能自动满足这些要求。

### 23.5 建设顺序

| 阶段 | 交付内容 | 必须通过的验证 |
| --- | --- | --- |
| A | 文本 Agent + 简单头像 | 工具执行正确，版本与日志可追踪 |
| B | 按键说话 → ASR → Agent → TTS | 一次按键只产生预期 Turn，能停止播放 |
| C | 流式 ASR 与 TTS | 分片有序，句子边界稳定，断网不重复动作 |
| D | 自然打断与双向对话 | 旧输出丢弃，取消传播，未确认动作可追查 |
| E | 口型、表情与视频 | 音画同步，弱网退化，不阻塞业务事件 |
| F | 多实例媒体会话 | 会话归属、重连、资源配额、监控与回收 |

延迟要拆成采集、语音端点、识别、模型首内容、工具、合成首音频和播放缓冲。只有测清楚分段耗时，才能决定优化模型、网络、句子切分还是媒体缓冲。

## 24. 源码阅读路线与掌握标准

### 24.1 先读一条纵向链路

不要从最大文件第一行开始逐行看。先选择“编辑 Agent → 发布 → 一步调用 → 显示工具结果”这条链路，每个文件只追一个输入如何转成下一步输出。

| 顺序 | 阅读入口 | 应回答的问题 |
| --- | --- | --- |
| 1 | [AgentEditorPage](../web/src/features/agent-management/pages/AgentEditorPage.tsx)、[表单映射](../web/src/features/agent-management/utils/agent-form.ts) | 页面字段如何变成 API DTO？ |
| 2 | [Agent 服务](../server/src/agenthub/agent/application/service.py) | 草稿、发布、版本号、失败补偿分别在哪？ |
| 3 | [发布组装](../server/src/agenthub/release/assembler.py)、[deployer](../server/src/agenthub/agent/infra/deployer.py) | 资源引用怎样转成可运行规格？ |
| 4 | [执行规格](../server/src/agenthub/contract/dto/agentspec.py) | 有哪些稳定契约与可选能力？ |
| 5 | [Turn HTTP](../server/src/agenthub/runtime/turn/transport/http.py) | 请求、认证上下文和 SSE 如何衔接？ |
| 6 | [Turn 服务](../server/src/agenthub/runtime/turn/application/service.py) | 何时创建状态、启动任务、写事件、结束？ |
| 7 | [运行执行器](../server/src/agenthub/runtime/backend/application/runner.py) | 谁拥有执行权，中间件怎样包住执行？ |
| 8 | [Backend 契约](../server/src/agenthub/runtime/backend/domain/execution.py)、[工厂](../server/src/agenthub/runtime/backend/application/factory.py) | 如何替换引擎而不改变 API？ |
| 9 | [DeepAgents](../server/packages/agenthub-mw-deepagents/README.md)、[Loop Limits](../server/packages/agenthub-mw-loop-limits/README.md) | 工具、上下文、期限如何真正落实？ |
| 10 | [事件领域](../server/src/agenthub/runtime/turn/domain/event.py)、[Journal 缓冲](../server/src/agenthub/runtime/turn/application/event_journal_buffer.py) | 哪些事件写库，何时 flush，终态谁产生？ |
| 11 | [API 装配](../server/src/agenthub/entrypoint/api/composition.py) | 抽象接口实际绑定内存、DB 还是 Redis？ |
| 12 | [环境同步](../server/src/agenthub/agent/application/sync_service.py)、[评测执行](../server/src/agenthub/eval/application/worker.py) | 服务化之后怎样迁移与验证质量？ |

### 24.2 用测试理解边界，而不是只看成功路径

以下是已有测试阅读入口；本文编写没有执行这些完整测试集，文件存在不等于本次验证全部通过。

| 测试 | 重点理解 |
| --- | --- |
| [test_agent_execution_release.py](../server/tests/test_agent_execution_release.py) | 执行配置如何进入发布链路 |
| [test_system_loop_limits.py](../server/tests/test_system_loop_limits.py) | 模型次数、时间与工具预算 |
| [test_middleware_run_executor.py](../server/tests/test_middleware_run_executor.py) | 中间件包裹、停止与事件处理 |
| [test_middleware_run_fences.py](../server/tests/test_middleware_run_fences.py) | 接管和副作用边界 |
| [test_middleware_delivery_decision.py](../server/tests/test_middleware_delivery_decision.py) | 交付判定与冲突 |
| [test_canary_route_runtime.py](../server/tests/test_canary_route_runtime.py) | 会话执行身份与下一轮发布解析 |
| [test_bounded_model_fallback.py](../server/tests/test_bounded_model_fallback.py) | 有边界的模型回退 |
| [test_local_tool_result_stream.py](../server/tests/test_local_tool_result_stream.py) | 客户端工具回执与流式接续 |
| [test_agent_sync_target.py](../server/tests/test_agent_sync_target.py) | 跨环境目标身份与冲突 |

### 24.3 每项能力都用“解释、实现、破坏、恢复”来验收

学会一个概念需要四步：能画出来；能实现最小版本；能主动制造失败；能说明恢复后的事实依据。只记住术语还不算具备工程能力。

- 能解释一次 Turn 为什么可能调用多次模型和多个工具。
- 能从截图中的一个配置字段定位 DTO、发布规格和实际执行代码。
- 能让未知工具、非法参数和越权资源在执行前被拒绝。
- 能证明工具并发受限，并解释取消后哪些动作仍可能完成。
- 能说明发布、回滚、灰度、环境同步各自改变什么。
- 能从 session_id/turn_id 还原一次失败，而不依赖前端截图猜测。
- 能区分模型效果、平台故障、工具故障和评测故障。
- 能说明部署需要哪些进程、端口、存储和密钥，以及哪些状态仍在内存。
- 能实现 BFF 调用与 H5 短凭据接入，避免把长期 Key 放进前端构建产物。
- 能讲清当前架构缺口，并为一个改进提供可复现证据。

### 24.4 本次整理的证据范围

本文结合实际管理页、截图、当前源码、包 README、测试与部署文件编写；涉及框架或浏览器通用概念时引用了官方资料。没有发起真实家庭设备控制，没有运行付费模型评测，没有执行环境同步、发布或生产部署。

对于缺失的外部确定性引擎源码、插件实际激活版本和线上配置，本文只描述仓库可核实的宿主契约与设计边界。下一步实践请使用独立项目和模拟设备，按[实战手册](./agenthub-build-workbook.md)逐级建立自己的证据。
