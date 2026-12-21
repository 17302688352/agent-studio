## monorepo与Agent中台的实战

### 一、Python 后端目录结构总览（`apps/api`）

```text
apps/api/
├── .env                              # 本地环境变量（ARK_API_KEY / ARK_MODEL_ID / ARK_TIMEOUT_SECONDS）
├── pyproject.toml                    # 依赖与构建配置（FastAPI / OpenAI SDK / Pydantic / httpx2 / pytest）
├── src/agent_studio/                 # 正式服务端业务代码
│   ├── main.py                       # HTTP 接口层：路由、OpenAPI 响应声明、SSE 编码、全局异常处理
│   ├── chat.py                       # 业务与模型层：Schema、Payload 构造、非流式/流式模型调用、超时与取消清理
│   ├── exceptions.py                 # 领域异常层：ModelError 基类 + 6 个业务异常子类（仅含业务 code）
│   ├── config.py                     # 配置层：ArkSettings（读取 ARK_* 环境变量与 apps/api/.env）
│   └── __init__.py
├── scripts/                          # 独立实验 / 联调脚本
│   ├── ark_chat.py                   # 1. 原生 httpx2 直接调方舟 REST 接口
│   ├── ark_chat_sdk.py               # 2. 使用 AsyncOpenAI SDK 调非流式接口
│   └── ark_chat_stream.py            # 3. 使用 AsyncOpenAI SDK 调流式接口 + 首字/耗时/Token 统计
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
              ┌────────────────────────┐
              │  config.py (配置层)     │
              │  ArkSettings (.env)    │
              └────────────────────────┘
```

- **配置层（`config.py`）**：读取和校验 `ARK_*` 配置，`api_key` 使用 `SecretStr` 保护；在业务函数内部按需实例化，避免影响 `/health` 启动或单元测试。
- **领域异常层（`exceptions.py`）**：仅表达业务失败语义（`code`），不绑定 HTTP 状态码。
- **业务与模型层（`chat.py`）**：对外提供 Pydantic 模型及 `generate_reply()`、`stream_reply()` 两个异步入口；对内屏蔽 OpenAI SDK 细节，统一做超时、取消清理、异常翻译与响应校验。
- **HTTP 接口层（`main.py`）**：只负责协议适配（JSON / SSE）与面向用户的安全错误文案映射（`MODEL_ERROR_RESPONSES`）。

### 三、两条核心业务流程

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
