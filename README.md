## monorepo与Agent中台的实战

### 一、目录结构总览（`apps/api` 与 `infra`）

```text
infra/
├── compose.yaml                      # Docker Compose：PostgreSQL 17 + pgvector（127.0.0.1:55433）
├── .env.example                      # 数据库环境变量模板（POSTGRES_PASSWORD）
└── .env                              # 本地数据库密码配置（不提交）

apps/api/
├── .env                              # 本地环境变量（ARK_API_KEY / ARK_MODEL_ID / ARK_EMBEDDING_MODEL_ID / ARK_TIMEOUT_SECONDS）
├── .env.example                      # 后端环境变量模板
├── pyproject.toml                    # 依赖与构建配置（FastAPI / OpenAI SDK / Pydantic / httpx2 / SQLAlchemy Async / asyncpg / Alembic / pytest）
├── alembic.ini                       # Alembic 数据库迁移主配置
├── migrations/                       # Alembic 异步迁移目录
│   ├── env.py                        # 迁移入口：加载 Base.metadata，通过 -x db=<库名> 动态构建连接
│   ├── script.py.mako                # 迁移脚本模板
│   └── versions/
│       └── e19119798ba8_create_agents.py  # 首个迁移版本：创建 agents 表
├── src/agent_studio/                 # 正式服务端业务代码
│   ├── main.py                       # HTTP 接口层：路由、OpenAPI 响应声明、SSE 编码、全局异常处理
│   ├── chat.py                       # 业务与模型层：Schema、Payload 构造、非流式/流式模型调用、超时与取消清理
│   ├── exceptions.py                 # 领域异常层：ModelError 基类 + 6 个业务异常子类（仅含业务 code）
│   ├── config.py                     # 配置层：ArkSettings（读取 ARK_* 环境变量与 apps/api/.env）
│   ├── database.py                   # 数据访问基础层：DeclarativeBase、build_database_url()、AsyncEngine、async_sessionmaker
│   ├── agents/                       # Agent 领域模块
│   │   ├── __init__.py
│   │   └── models.py                 # SQLAlchemy ORM 模型：Agent（映射 agents 表）
│   └── __init__.py
├── scripts/                          # 独立实验 / 联调脚本
│   ├── ark_chat.py                   # 1. 原生 httpx2 直接调方舟 REST 接口
│   ├── ark_chat_sdk.py               # 2. 使用 AsyncOpenAI SDK 调非流式接口
│   ├── ark_chat_stream.py            # 3. 使用 AsyncOpenAI SDK 调流式接口 + 首字/耗时/Token 统计
│   ├── ark_tool_call.py              # 4. Tool Calling 实验：npm 最新版本查询与工具结果回填
│   ├── ark_embedding.py              # 5. 方舟多模态 Embedding 向量化与余弦相似度计算
│   └── check_db.py                   # 6. PostgreSQL + asyncpg 异步连接与会话连通性检查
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
                ┌──────────────────────────────────────┐
                │            main.py (HTTP 层)          │
                │  路由 / SSE 编码 / 统一错误响应映射    │
                └──────────────┬───────────────┬───────┘
                               │               │
                               ▼               ▼
              ┌────────────────────────┐   ┌────────────────────┐
              │   chat.py (业务/模型层) │   │   exceptions.py    │
              │  Schema / Payload      │──►│  ModelError 基类   │
              │  generate_reply()      │   │  + 6 个业务异常    │
              │  stream_reply()        │   └────────────────────┘
              └───────────┬────────────┘
                          │
                          ▼
              ┌────────────────────────┐   ┌────────────────────────────────┐
              │  config.py (配置层)     │   │  agents/models.py (ORM 模型层)  │
              │  ArkSettings (.env)    │   │  Agent(Base) ──► agents 表      │
              └────────────────────────┘   └───────────────┬────────────────┘
                                                           │
                                                           ▼
              ┌────────────────────────┐   ┌────────────────────────────────┐
              │ migrations/ (Alembic)  │──►│  database.py (数据访问基础层)   │
              │  env.py + versions/    │   │  Base / URL / Engine / Session │
              └────────────────────────┘   │  ──► PostgreSQL 17 + pgvector  │
                                           └────────────────────────────────┘
```

- **配置层（`config.py`）**：读取和校验 `ARK_*` 配置（含对话模型与向量模型 `ARK_EMBEDDING_MODEL_ID`），`api_key` 使用 `SecretStr` 保护；在业务函数内部按需实例化，避免影响 `/health` 启动或单元测试。
- **领域异常层（`exceptions.py`）**：仅表达业务失败语义（`code`），不绑定 HTTP 状态码。
- **业务与模型层（`chat.py`）**：对外提供 Pydantic 模型及 `generate_reply()`、`stream_reply()` 两个异步入口；对内屏蔽 OpenAI SDK 细节，统一做超时、取消清理、异常翻译与响应校验。
- **数据访问基础层（`database.py`）**：定义 ORM 基类 `Base(DeclarativeBase)`，并封装 `build_database_url(database)`、`build_engine()` 与 `build_session_factory()`，连接 Docker Compose 提供的 PostgreSQL 17 + `pgvector` 数据库（`127.0.0.1:55433`）。
- **ORM 模型与迁移层（`agents/models.py` + `migrations/`）**：使用 SQLAlchemy 2.0 `Mapped` / `mapped_column` 定义 `Agent` 表结构，通过 Alembic 异步迁移管理表结构变更。
- **HTTP 接口层（`main.py`）**：只负责协议适配（JSON / SSE）与面向用户的安全错误文案映射（`MODEL_ERROR_RESPONSES`）。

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

### 四、数据库建模与迁移流程（SQLAlchemy ORM + Alembic）

```text
1. 定义 ORM 模型（agents/models.py）
   Agent(Base) ──► 声明 __tablename__ = "agents" 与字段（UUID 主键、server_default 等）
        │
        ▼  在 migrations/env.py 中导入模型并绑定 target_metadata = Base.metadata
2. 生成迁移脚本（autogenerate）
   uv run alembic -x db=agent_studio revision --autogenerate -m "create agents"
   ──► 对比 Base.metadata 与数据库现状，生成 migrations/versions/<rev>_create_agents.py
        │
        ▼
3. 执行数据库迁移（upgrade）
   uv run alembic -x db=agent_studio upgrade head
   ──► env.py 读取 -x db=agent_studio，调用 build_database_url() 创建异步 Engine（NullPool）
   ──► 执行 upgrade() 建表并更新 alembic_version 表，finally 中 dispose() 释放连接
```
