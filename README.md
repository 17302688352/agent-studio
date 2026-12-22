## monorepo与Agent中台的实战

### 一、目录结构总览（`apps/api` 与 `infra`）

```text
infra/
├── compose.yaml                      # Docker Compose：PostgreSQL 17 + pgvector（127.0.0.1:55433）
├── .env.example                      # 数据库管理员密码模板（POSTGRES_PASSWORD）
└── .env                              # 本地数据库密码配置（不提交）

apps/api/
├── .env                              # 方舟模型配置（ARK_API_KEY / ARK_MODEL_ID / ARK_EMBEDDING_MODEL_ID / ARK_TIMEOUT_SECONDS）
├── .env.example                      # 方舟模型配置模板
├── .env.db                           # 应用数据库账号配置（DB_PASSWORD 等，不提交）
├── .env.db.example                   # 应用数据库账号配置模板
├── pyproject.toml                    # 依赖与构建配置（FastAPI / OpenAI SDK / Pydantic / httpx2 / SQLAlchemy Async / asyncpg / Alembic / pytest）
├── alembic.ini                       # Alembic 数据库迁移主配置
├── migrations/                       # Alembic 异步迁移目录
│   ├── env.py                        # 迁移入口：加载 Base.metadata，通过 -x db=<库名> 动态构建连接
│   ├── script.py.mako                # 迁移脚本模板
│   └── versions/
│       ├── e19119798ba8_create_agents.py          # 迁移 1：创建 agents 表
│       └── db993f03a039_add_agents_archived_at.py # 迁移 2：为 agents 表新增 archived_at 软删除字段
├── src/agent_studio/                 # 正式服务端业务代码
│   ├── main.py                       # HTTP 入口层：lifespan 数据库生命周期、挂载子路由、SSE 编码、全局异常处理
│   ├── chat.py                       # 对话与模型层：Schema、Payload 构造、非流式/流式模型调用、超时与取消清理
│   ├── exceptions.py                 # 领域异常层：ModelError 基类 + 6 个业务异常子类（仅含业务 code）
│   ├── config.py                     # 配置层：ArkSettings（ARK_*）与 DatabaseSettings（DB_*）
│   ├── database.py                   # 数据访问基础层：Base、build_database_url()、build_app_engine()、build_session_factory()、get_session()
│   ├── agents/                       # Agent 领域模块（标准分层）
│   │   ├── __init__.py
│   │   ├── models.py                 # SQLAlchemy ORM 模型：Agent（含 revision 乐观锁与 archived_at 软删除）
│   │   ├── schemas.py                # Pydantic 契约：AgentCreate / AgentRead / AgentPage / AgentUpdate / AgentArchive
│   │   ├── service.py                # 业务逻辑与事务：CRUD、分页统计、乐观锁更新、软删除归档与失败分流
│   │   └── router.py                 # 子路由（/api/agents）：5 个 REST 接口、参数校验、Session 依赖注入与 404/409 映射
│   └── __init__.py
├── scripts/                          # 独立实验 / 联调脚本
│   ├── ark_chat.py                   # 1. 原生 httpx2 直接调方舟 REST 接口
│   ├── ark_chat_sdk.py               # 2. 使用 AsyncOpenAI SDK 调非流式接口
│   ├── ark_chat_stream.py            # 3. 使用 AsyncOpenAI SDK 调流式接口 + 首字/耗时/Token 统计
│   ├── ark_tool_call.py              # 4. Tool Calling 实验：npm 最新版本查询与工具结果回填
│   ├── ark_embedding.py              # 5. 方舟多模态 Embedding 向量化与余弦相似度计算
│   ├── check_db.py                   # 6. PostgreSQL + asyncpg 异步连接与会话连通性检查
│   └── agent_transactions.py         # 7. 事务实验：提交与隔离、主键冲突回滚与原子性、最终状态核验
└── tests/                            # 自动化测试套件
    ├── conftest.py                   # 共享测试夹具
    ├── test_system.py                # / 与 /health 系统接口测试
    ├── test_openapi.py               # OpenAPI 文档与响应模型测试
    ├── test_chat.py                  # POST /api/chat 路由与错误响应测试
    ├── test_chat_service.py          # generate_reply() 业务逻辑与异常映射测试
    ├── test_stream_reply.py          # stream_reply() 流式事件、校验与异常测试
    ├── test_chat_sse.py              # POST /api/chat/stream SSE 编码与流内错误测试
    └── test_ark_chat_stream.py       # 流式实验脚本测试
```

### 二、分层架构与依赖关系

整个 `src/agent_studio` 保持单向无环分层：

```text
                        ┌──────────────────────────────────────────────┐
                        │               main.py (总装配入口)            │
                        │  lifespan 连接池 / include_router / 全局异常  │
                        └──────┬──────────────────────┬────────────────┘
                               │                      │
                               ▼                      ▼
              ┌────────────────────────┐   ┌─────────────────────────────────┐
              │   chat.py (对话/模型)   │   │   agents/router.py (/api/agents) │
              │  generate_reply()      │   │  入参校验 / Depends(get_session) │
              │  stream_reply()        │   │  404 & 409 异常映射              │
              └─────┬────────────┬─────┘   └────────────────┬────────────────┘
                    │            │                          │
                    ▼            ▼                          ▼
          ┌──────────────┐  ┌────────────┐   ┌───────────────────────────────┐
          │ exceptions.py│  │ config.py  │   │ agents/service.py + schemas.py│
          │  ModelError  │  │ ArkSettings│   │  事务 / 乐观锁 / 软删除归档    │
          └──────────────┘  │ DBSettings │   └──────────────┬────────────────┘
                            └─────┬──────┘                  │
                                  │                         ▼
                                  │          ┌───────────────────────────────┐
                                  │          │   agents/models.py (Agent)    │
                                  │          └──────────────┬────────────────┘
                                  ▼                         ▼
                        ┌────────────────────────────────────────────────────┐
                        │  database.py (Base / Engine / SessionFactory)      │◄── migrations/ (Alembic)
                        │  ──► PostgreSQL 17 + pgvector (127.0.0.1:55433)    │
                        └────────────────────────────────────────────────────┘
```

- **配置层（`config.py`）**：`ArkSettings` 读取 `ARK_*` 配置，`DatabaseSettings` 读取 `apps/api/.env.db` 的 `DB_*` 应用数据库配置，敏感字段均用 `SecretStr` 保护。
- **领域异常层（`exceptions.py`）**：仅表达模型调用的业务失败语义（`code`），不绑定 HTTP 状态码。
- **数据访问基础层（`database.py`）**：定义 `Base(DeclarativeBase)`，封装 `build_app_engine()`、`build_session_factory()` 与 `get_session()` 依赖注入函数，由 `main.py` 的 `lifespan` 统一管理连接池启停。
- **Agent 领域模块（`agents/`）**：标准四件套分层——`models.py`（ORM 表结构）、`schemas.py`（Pydantic 契约与模型级校验）、`service.py`（事务、乐观锁、软删除）、`router.py`（HTTP 路由与异常映射）。
- **对话与模型层（`chat.py`）**：封装非流式与流式调用，统一处理超时、取消清理、异常翻译与响应校验。

### 三、核心业务流程

#### 1. 非流式单轮对话：`POST /api/chat`

```text
客户端 JSON {"question": "..."}
  │
  ▼  FastAPI + ChatRequest 自动校验（去首尾空白，1~2000 字符，不合法直接 422）
main.chat(body)
  │
  ▼
chat.generate_reply(question)
  ├─ 1. ArkSettings() 读取配置（ValidationError → ModelConfigError）
  ├─ 2. build_payload() 组装 system + user 消息，stream=False
  ├─ 3. AsyncOpenAI(max_retries=0) + asyncio.timeout() 发起调用
  ├─ 4. 捕获 SDK / 超时异常 → 统一转换为 6 类 ModelError 子类
  └─ 5. 校验 choices / answer / usage → 返回 ChatResponse
  │
  ├── 成功 ──► HTTP 200 + ChatResponse JSON
  └── 抛 ModelError ──► @app.exception_handler(ModelError)
                        查 MODEL_ERROR_RESPONSES
                        ──► HTTP 502/503/504 + {"detail": {"code", "message"}}
```

#### 2. 流式单轮对话：`POST /api/chat/stream`（SSE）

```text
客户端 JSON {"question": "..."}
  │
  ▼  ChatRequest 校验通过
main.chat_stream(body)
  └─ 返回 StreamingResponse(stream_sse(body.question), media_type="text/event-stream")
       │
       ▼
main.stream_sse(question)  （用 async with aclosing(...) 确保生成器被正确关闭）
  │
  ▼  消费异步生成器
chat.stream_reply(question)
  ├─ 1. ArkSettings() + build_payload(..., stream=True, stream_options={"include_usage": True})
  ├─ 2. AsyncOpenAI(max_retries=0) + deadline(timeout_at) 逐块 anext(stream)
  ├─ 3. 收到有效文本片段 ──► yield ReplyDelta(content=...)
  │                          ──► encode_sse() ──► event: delta\ndata: {"content": "..."}\n\n
  ├─ 4. 流结束后校验 has_content & finish_reason & usage
  │     ──► yield ReplyDone(model, finish_reason, usage)
  │         ──► encode_sse() ──► event: done\ndata: {...}\n\n
  ├─ 5. 客户端中断（CancelledError）
  │     ──► anyio.move_on_after(2, shield=True) 兜底依次 close stream 与 client，再 re-raise
  └─ 6. 中途抛 ModelError
        ──► stream_sse() 捕获并查 MODEL_ERROR_RESPONSES
        ──► 构造 StreamError ──► event: error\ndata: {"code": "...", "message": "..."}\n\n
```

#### 3. Agent 管理接口（`/api/agents`，乐观锁 + 软删除）

| 接口 | 方法与路径 | 核心逻辑 |
|---|---|---|
| 创建 Agent | `POST /api/agents` | `AgentCreate` 校验 → `session.begin()` 事务内 `add` + `flush` 回填 `id/revision/created_at` → 返回 `201` + `AgentRead` |
| 分页列表 | `GET /api/agents?page=1&page_size=20` | `Query` 校验范围 → 统一过滤 `archived_at IS NULL` → 查 `COUNT(*)` + 按 `created_at DESC, id DESC` 分页 → 返回 `AgentPage` |
| 获取详情 | `GET /api/agents/{agent_id}` | 过滤 `id == agent_id AND archived_at IS NULL` → 不存在返回 `404` |
| 更新 Agent | `PATCH /api/agents/{agent_id}` | `AgentUpdate` 模型校验（至少传 `name`/`description` 之一，禁止 `name=null`）→ 原子 `UPDATE ... WHERE id AND archived_at IS NULL AND revision = ? SET ..., revision = revision + 1 RETURNING *` |
| 归档 Agent | `POST /api/agents/{agent_id}/archive` | `AgentArchive` 传 `revision` → 原子 `UPDATE ... SET archived_at = now(), revision = revision + 1 RETURNING *` |

- **写操作失败分流（`_raise_write_error`）**：当原子 `UPDATE` 未命中时，仅补查一次未归档主键；不存在/已归档抛出 `AgentNotFoundError`（路由映射 `404`），版本号过期抛出 `AgentRevisionConflictError`（路由映射 `409`）。

### 四、数据库建模与迁移流程（SQLAlchemy ORM + Alembic）

```text
1. 定义 / 修改 ORM 模型（agents/models.py）
   Agent(Base) ──► 声明 __tablename__ = "agents" 与字段（UUID 主键、revision、archived_at 等）
        │
        ▼  在 migrations/env.py 中导入模型并绑定 target_metadata = Base.metadata
2. 生成迁移脚本（autogenerate）
   uv run alembic -x db=agent_studio revision --autogenerate -m "<message>"
   ──► 对比 Base.metadata 与数据库现状，生成 migrations/versions/<rev>_<message>.py
        │
        ▼
3. 执行数据库迁移（upgrade）
   uv run alembic -x db=agent_studio upgrade head
   ──► env.py 读取 -x db=agent_studio，调用 build_database_url() 创建异步 Engine（NullPool）
   ──► 执行 upgrade() 变更表结构并更新 alembic_version 表，finally 中 dispose() 释放连接
```
