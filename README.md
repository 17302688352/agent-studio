# Agent Studio

在仓库根目录分别运行 `pnpm dev:studio` 和 `pnpm dev:api`。Vite（5176）将 `/api` 代理到 FastAPI（8200）。

## 一、目录结构总览

```text
agent-studio/
├── package.json                          # 启动、类型生成、测试与构建命令
├── pnpm-workspace.yaml                   # 声明工作区范围
├── .github/workflows/ci.yml              # 契约检查、离线测试和构建
├── apps/
│   ├── studio/                           # Vue 3 + Vite + TDesign
│   │   ├── vite.config.ts                # 开发代理 /api 和 /health
│   │   ├── src/
│   │   │   ├── main.ts                   # 挂载 Vue、路由和全局样式
│   │   │   ├── App.vue                   # 用 AppShell 包裹路由页面
│   │   │   ├── app/                      # AppShell.vue、navigation.ts、router.ts
│   │   │   ├── features/
│   │   │   │   ├── agents/               # 画廊、列表、快速创建与归档
│   │   │   │   └── editor/
│   │   │   │       ├── AgentEditor.vue   # 双栏编辑器
│   │   │   │       ├── useAgentDraft.ts  # 加载、保存与冲突合并
│   │   │   │       ├── DraftPreview.vue  # 保存并发送、同步草稿
│   │   │   │       └── DebugReply.vue    # 展示回答和运行指标
│   │   │   ├── ModelDebug.vue            # 独立模型调试页
│   │   │   ├── use-debug-run.ts          # 运行状态、计时与取消
│   │   │   ├── chat-stream.ts            # Fetch 请求、版本校验与 SSE 解析
│   │   │   ├── components/               # 通用弹窗
│   │   │   └── styles/theme.css          # 工作区主题
│   │   └── tests/chat-stream.test.mjs    # 流式事件与草稿版本回归测试
│   └── api/                              # Python 3.12 + FastAPI
│       ├── .env.example                  # 方舟配置模板，对应本地 .env
│       ├── .env.db.example               # 应用数据库配置模板，对应本地 .env.db
│       ├── pyproject.toml                # Python 依赖与构建配置
│       ├── openapi.json                  # 从 FastAPI 导出的 HTTP 契约
│       ├── src/agent_studio/
│       │   ├── main.py                   # 启停连接池、挂载路由、处理全局异常
│       │   ├── config.py                 # ArkSettings、DatabaseSettings
│       │   ├── database.py               # ORM 基类、异步引擎与 Session 依赖
│       │   ├── chat.py                   # 调用方舟、生成回复、处理超时与取消
│       │   ├── chat_http.py              # HTTP 错误映射、SSE 编码与响应
│       │   ├── exceptions.py             # 模型异常和业务错误码
│       │   ├── agents/
│       │   │   ├── models.py             # agents 表、revision、JSONB 草稿
│       │   │   ├── schemas.py            # 管理、草稿与调试的请求和响应模型
│       │   │   ├── service.py            # 分页、事务、乐观锁与软删除
│       │   │   ├── debug.py              # 读取已保存草稿，生成只读调试快照
│       │   │   └── router.py             # /api/agents 管理、草稿与调试接口
│       │   ├── models/
│       │   │   ├── schemas.py            # 可选模型 ModelOption
│       │   │   ├── service.py            # 列出模型、解析 model_key
│       │   │   └── router.py             # GET /api/models
│       │   └── runtime/models.py         # 开发中，会话与轮次 ORM，尚未接入调试
│       ├── alembic.ini                   # Alembic 配置
│       ├── migrations/
│       │   ├── env.py                    # 加载 Base.metadata，选择目标数据库
│       │   ├── script.py.mako            # 迁移脚本模板
│       │   └── versions/
│       │       ├── e19119798ba8_create_agents.py           # 创建 agents 表
│       │       ├── db993f03a039_add_agents_archived_at.py  # 增加归档时间
│       │       └── fedf19c9412e_add_agent_draft_config.py  # 增加 JSONB 草稿
│       ├── scripts/
│       │   ├── export_openapi.py         # 离线导出或校验 OpenAPI
│       │   ├── ark_chat.py               # 原生 HTTP 调用
│       │   ├── ark_chat_sdk.py           # SDK 非流式调用
│       │   ├── ark_chat_stream.py        # 流式调用与耗时统计
│       │   ├── ark_tool_call.py          # npm 查询与工具结果回填
│       │   ├── ark_embedding.py          # 向量化与余弦相似度
│       │   ├── check_db.py               # 检查数据库连接
│       │   └── agent_transactions.py     # 事务隔离、回滚与原子性实验
│       └── tests/
│           ├── conftest.py               # 共享测试夹具
│           ├── test_system.py            # 根路径与健康检查
│           ├── test_openapi.py           # HTTP 契约与响应模型
│           ├── test_chat.py              # 对话路由与错误响应
│           ├── test_chat_service.py      # 非流式调用与异常映射
│           ├── test_stream_reply.py      # 流式事件、校验与异常
│           ├── test_chat_sse.py          # SSE 编码、首段发送与生成器关闭
│           └── test_ark_chat_stream.py   # 流式实验脚本
├── packages/sdk/src/
│   ├── openapi.d.ts                      # 从 openapi.json 生成的 TypeScript 类型
│   ├── agents.ts                         # Agent、草稿与模型列表请求
│   └── http.ts                           # JSON 请求与 ApiError
├── infra/
│   ├── compose.yaml                      # PostgreSQL 17 + pgvector，127.0.0.1:55433
│   └── .env.example                      # 管理员密码模板，对应本地 .env
└── docs/
    ├── progress.md                       # 开发进度
    ├── openapi.md                        # 契约生成与 CI
    ├── studio-design.md                  # 工作区设计约定
    ├── evals/dependency-upgrade.json      # 依赖升级助手评测样本
    └── steps/                            # 每日实操与验收记录
```

## 二、分层架构与依赖关系

```text
Studio（Vue）
├── AgentList / AgentForm ──────────┐
├── AgentEditor → useAgentDraft ────┴→ SDK（agents.ts → http.ts）→ JSON
└── DraftPreview / ModelDebug ───────→ useDebugRun → chat-stream.ts → SSE

FastAPI（main.py）
├── lifespan → database.py → DatabaseSettings → 异步引擎与会话工厂
├── /api/models → models/router.py → models/service.py → ArkSettings
├── /api/agents → agents/router.py
│   ├── 管理与草稿 → agents/service.py → Agent ORM → AsyncSession → PostgreSQL
│   └── 草稿调试 → agents/debug.py → 调试快照 ──┐
├── /api/chat/stream → 默认模型配置 ────────────┴→ stream_reply → sse_response → SSE
└── /api/chat → generate_reply → JSON
```

- **前端与 SDK**　Studio 通过 SDK 发管理请求，流式请求直接用 Fetch。两条路径都复用 `@agent-studio/sdk/openapi` 的类型。
- **路由与业务**　`router.py` 校验参数、注入依赖、映射 HTTP 错误。`agents/service.py` 控制事务，`agents/debug.py` 复用草稿查询和模型解析。
- **数据与模型**　`agents/models.py` 定义数据库表，`models/` 提供可选的方舟模型。调试先结束读事务，再用快照调用模型。
- **模型与 HTTP**　`chat.py` 调用方舟并产出业务事件，`chat_http.py` 将事件编码成 SSE。模型调用层无需了解 HTTP 响应格式。

## 三、核心业务流程

### 1. 创建 Agent 的实现顺序 · `POST /api/agents`

1. `config.py`（`DatabaseSettings`）从 `apps/api/.env.db` 读取应用数据库配置。
2. `database.py`（`build_app_engine`、`build_session_factory`）创建引擎和会话工厂。`get_session` 为每个请求提供独立的 `AsyncSession`。
3. `agents/models.py`（`Agent(Base)`）映射 `agents` 表。数据库生成 UUID、初始修订号和创建时间。
4. `agents/schemas.py`（`AgentCreate`、`AgentRead`）定义创建参数和返回字段。
5. `agents/service.py`（`create_agent`）开启事务 → `add` → `flush` → 转成 `AgentRead`。
   - `await session.flush()` 执行 INSERT，拿到数据库生成的字段。此时事务还没提交。
   - `async with session.begin()` 正常退出时自动提交，抛出异常时自动回滚。
6. `agents/router.py` 定义路由，通过 `Depends(get_session)` 注入会话，调用服务后返回 `201`。
7. `main.py` 用 `include_router` 挂载 Agent 和模型路由。`lifespan` 在启动时初始化引擎和会话工厂，关闭时释放连接池。

### 2. 从工作区打开草稿

1. `app/router.ts` 将 `/agents` 映射到 `AgentList.vue`。画廊和列表共用分页数据，快速创建后进入 `/agents/:id`。
2. `AgentEditor.vue` 左侧编辑配置，右侧由 `DraftPreview.vue` 调试。独立模型调试入口是 `/debug`。
3. `useAgentDraft.ts` 用 `Promise.all` 并行读取 Agent 详情、草稿和模型列表。详情与草稿的 `revision` 必须一致，避免拼出两个版本的数据。
4. `GET /api/models` 返回可选模型。`models/service.py` 将 `ark-default` 映射到 `ARK_MODEL_ID`，`ARK_API_KEY` 只由后端读取。
5. `GET /api/agents/{agent_id}/draft` 返回 `agent_id`、`revision` 和 `draft`。首次保存前 `draft` 为 `null`。

### 3. 保存草稿与处理并发 · `PUT /api/agents/{agent_id}/draft`

1. `useAgentDraft.ts` 比较本地草稿和上次保存的内容，提交 `{ revision, draft }`。
2. `agents/schemas.py`（`AgentDraft`）要求 `model_key`、`system_prompt` 非空，`max_tokens` 为 1～4096 的整数。
3. `agents/service.py`（`save_agent_draft`）校验模型，再将整份草稿写入 `agents.draft_config`（JSONB）。无效模型返回 `422`。

**改基本信息、保存草稿、归档共用同一个 `agents.revision`。** 例如，A 页改名后版本从 r3 升到 r4，B 页用 r3 保存草稿就会收到 `409`。

- `.where(...)` 匹配 ID、未归档状态和旧 `revision`。`.values(...)` 在同一条 UPDATE 里写入变更并将版本加一。
- `.returning(Agent)` 让 PostgreSQL 直接返回更新后的整行，成功时省一次 SELECT。
- 更新未命中时，`_raise_write_error` 才补查。不存在或已归档返回 `404`，版本过期返回 `409`。
- 保存遇到 `409` 时，编辑器保留本地输入并拉取最新版。选择继续编辑时，只把本地改过的字段带到最新版上，确认后仍需手动保存。

| 其他管理接口 | 关键行为 |
| --- | --- |
| `GET /api/agents` | 只统计未归档记录，按 `created_at DESC, id DESC` 分页 |
| `GET /api/agents/{agent_id}` | 返回基本信息和修订号，已归档返回 `404` |
| `PATCH /api/agents/{agent_id}` | 只更新显式传入的 `name` 或 `description`，可用 `null` 清空描述 |
| `POST /api/agents/{agent_id}/archive` | 写入 `archived_at` 软删除，保留原记录 |

### 4. 单轮草稿调试 · `POST /api/agents/{agent_id}/debug/stream`

1. `DraftPreview.vue` 有改动时先保存，成功后只发 `{ question, revision }`。模型和提示词取自已保存的草稿。
2. `agents/debug.py`（`prepare_debug_snapshot`）在短事务里读草稿、核对版本。版本过期或草稿为空返回 `409`。
3. 事务结束后解析模型，把模型 ID、提示词和 Token 上限固定到只读的 `AgentDebugSnapshot`。等待模型时不占用数据库连接。
4. `agents/router.py` 调用 `chat.py` 的 `stream_reply`，通过响应头 `X-Agent-Revision` 标明本轮版本。
5. `chat-stream.ts` 先核对响应头，再按空行拆分 SSE 事件。版本不符就取消读取，遇到 `409` 提示同步草稿，不自动重试。
6. `use-debug-run.ts` 累加正文，记录首个非空文本耗时、总耗时和 Token 用量。停止生成用 `AbortController` 取消请求。

#### 三个对话接口如何复用代码

- `POST /api/chat` → `generate_reply` 一次返回 JSON。`main.py` 把模型异常映射为 HTTP 502、503 或 504。
- `POST /api/chat/stream` 用默认配置，草稿调试传入快照。两者共用 `stream_reply` 和 `chat_http.py` 的 `sse_response`。
- `delta` 追加正文，`done` 返回模型、结束原因和用量。开流后模型报错发 `error`，所以 HTTP 200 仍可能生成失败。
- `chat.py` 对整轮模型调用共用一个截止时间。取消时依次关闭上游流和客户端，再抛出取消异常。

## 四、接口契约与数据库迁移

### 改 HTTP 接口

1. 改完 FastAPI 路由或 Pydantic 模型，在根目录运行 `pnpm api:generate`。
2. `apps/api/scripts/export_openapi.py` 导出 `apps/api/openapi.json` → `openapi-typescript` 生成 `packages/sdk/src/openapi.d.ts`。两份文件一起提交。
3. SDK 的 `agents.ts` 复用生成类型，`http.ts` 统一处理 JSON 请求和 `ApiError`。SSE 事件由 Studio 的 `chat-stream.ts` 在运行时校验。
4. [CI](.github/workflows/ci.yml) 依次执行 `pnpm api:check` → `pnpm test` → `pnpm build`。离线测试不连接 PostgreSQL。详见[契约与 CI](docs/openapi.md)。

### 改数据库表

1. 修改 ORM 模型，在 `migrations/env.py` 导入模型，让 Alembic 通过 `Base.metadata` 发现表结构。
2. 在 `apps/api` 下用环境变量 `POSTGRES_PASSWORD` 连接迁移账号。先生成并检查[迁移脚本](apps/api/migrations/versions)，再升级数据库。

```sh
uv run alembic -x db=agent_studio revision --autogenerate -m "<message>"
uv run alembic -x db=agent_studio upgrade head
```

## 五、流式回归与回答评测

- [流式回归测试](apps/studio/tests/chat-stream.test.mjs) 检查调试请求体、版本不符时取消读取、冲突时不自动重试。
- [依赖升级助手评测](docs/evals/dependency-upgrade.json) 收录 4 个问题。首例答对了三项风险，但多写了解释，内容通过、格式未通过。
