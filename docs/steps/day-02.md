# 第二天 · Python 后端

## 02.1.1 初始化包

学习者在仓库根目录初始化了 [API 工程](../../apps/api/pyproject.toml)。项目声明兼容 Python 3.12 及以上版本，`.python-version` 为本地 uv 指定 3.12 系列。目录名是 `api`，发行包名是 `agent-studio`，导入名是 `agent_studio`。

`__init__.py` 在导入常规包时执行初始化。脚手架的 `[project.scripts]` 将命令行名称映射到包内的 `main` 函数。`[build-system]` 指定由 uv_build 构建这个包。

## 02.1.2 安装与验收

在 `apps/api` 下执行。FastAPI 和 Uvicorn 用于运行服务，pytest 和 HTTPX 供接口测试使用。

```powershell
uv add fastapi uvicorn
uv add --dev pytest httpx
uv run --locked python -c "import sys, agent_studio, fastapi, uvicorn, pytest, httpx; print(sys.executable); print(agent_studio.__file__)"
```

检查 Python 是否来自项目的 `.venv`，以及项目包是否指向 `src/agent_studio`。提交 `pyproject.toml`、`.python-version` 和 `uv.lock`，忽略本机 `.venv`。

验收时 `uv lock --check --offline` 与 `uv sync --check --offline --locked` 均通过。Python 3.12.16 在项目虚拟环境中实际导入了 FastAPI 0.168.3、Uvicorn 0.58.0、pytest 9.2.0 和 HTTPX 0.29.0。Git 已忽略虚拟环境。

## 02.1.3 第一个 FastAPI 应用

在 `apps/api` 中移除脚手架的示例 CLI 注册和打印函数，保留包目录与 `__init__.py`。在 `src/agent_studio/main.py` 定义应用实例 `app` 和服务信息路由 `GET /`。后续用单独的健康检查接口判断服务状态。

在 `apps/api` 启动本地开发服务。

```powershell
uv run uvicorn agent_studio.main:app --host 127.0.0.1 --port 8200 --reload
```

验收时检查根路径响应、`/docs` 页面和 `/openapi.json` 中的路由声明。

首次实测中，`GET /users` 返回 200，`GET /` 返回 404。Swagger 页面和契约均返回 200，契约标题为 Example API，只登记了 /users。目标为 Agent Studio API，描述为“Agent Studio 后端服务”。用 `root` 处理 `GET /`，返回应用的名称和版本。

## 02.1.4 Uvicorn、ASGI 与一次 HTTP 请求

启动时，Uvicorn 导入 `agent_studio.main` 并取得 `app`。Python 导入模块时执行路由装饰器，登记路径、方法与处理函数。收到请求时再匹配和调用处理函数。

Uvicorn 解析 HTTP 请求，通过 `await app(scope, receive, send)` 调用应用。按 [ASGI HTTP 规范](https://asgi.readthedocs.io/en/latest/specs/www.html)，每个 HTTP 请求有独立的 scope。应用可用 receive 读取请求体或断开事件，用 send 发出响应状态、响应头和响应体。

同一服务的 `GET /users` 匹配示例路由，执行 `get_users()` 后响应 JSON。根路径没有匹配的路由，框架直接生成 404。两者都经过服务器和应用，只有前者调用了示例处理函数。排查时可把 HTTP 状态码、OpenAPI 路径与源码中的装饰器交叉核对。

## 02.1.5 服务信息与存活检查

两个接口都在 `apps/api/src/agent_studio/main.py` 中实现。服务信息和存活检查分别回答不同的问题。

| 路径 | 用途 | 成功条件 |
| --- | --- | --- |
| `GET /` | 识别当前服务 | HTTP 200，JSON 对象的 name、version 分别来自 app.title、app.version |
| `GET /health` | 验证应用能响应请求 | HTTP 200，JSON 为 `{"status":"ok"}`。不连接数据库，不调用模型 |

根路径改为对象时，同时调整函数返回类型和实际返回值。检查 `/openapi.json` 中两个路径的 GET 操作。后续接入数据库后，再按需要设计独立的就绪检查，避免外部依赖故障被误判为应用本身失去响应。

复验时，8200 端口上的两个接口均返回 200 和预期 JSON，OpenAPI 中均为 System 分组。`root` 已改为读取应用元信息。

## 02.1.6 用 pytest 固定接口行为

在 [test_system.py](../../apps/api/tests/test_system.py) 中，FastAPI 的 TestClient 在进程内调用应用，不依赖 8200 端口。两个测试都先检查 HTTP 状态码。根路径分别核对名称和版本，允许添加其他字段。健康检查对整个字典做相等断言，新增字段也会让测试失败。

首次运行时两个用例均通过，Starlette 1.11.2 使用 HTTPX 时有一条弃用提示。依照[测试客户端文档](https://starlette.dev/testclient/)，在 apps/api 执行 `uv add --dev httpx2` 和 `uv remove --dev httpx`，保留 TestClient 代码。按仓库约定统一测试目录为 tests。再次运行时将警告作为错误处理，两个测试均通过，没有 Mock 外部依赖。

## 02.1.7 从根目录运行后端

根 [package.json](../../package.json) 只提供命令入口。pnpm 执行根脚本，uv 用 `--directory apps/api` 将工作目录切换到 Python 项目，按它的 pyproject.toml 和 uv.lock 准备环境，执行 Uvicorn 或 pytest。`--locked` 在需要更新锁文件时让命令失败。修改依赖时仍然在 apps/api 运行 uv add 或 uv remove。

| 根命令 | 作用 |
| --- | --- |
| `pnpm dev:api` | 启动带热重载的后端，默认端口 8200 |
| `pnpm test:api -q` | 安静模式运行 API 测试 |
| `pnpm test:api -q -k health` | 只运行名称匹配 health 的测试 |
| `pnpm test` | 统一测试入口，目前仅调用 test:api |

验收时原 8200 服务已经启动，所以另用 `pnpm dev:api --port 18200` 验证根命令。两个实例的 `/`、`/health`、`/openapi.json` 均通过。根命令启动验证了实际 HTTP 服务，这一层由 TestClient 用例之外的检查覆盖。

为什么 pnpm 能启动 Python 服务，工作区列表里却没有 API？根脚本可以调用 PATH 中的任何命令，Python 的解释器、依赖和锁文件由 uv 负责。前端开发者执行 pnpm install 时无需先安装 Python 依赖。

## 02.2.1 后端环境变量与配置管理

在 `apps/api` 执行 `uv add pydantic pydantic-settings`。将[空模板](../../apps/api/.env.example)复制为本机的 `.env`，已有文件则保留。实际密钥不写入模板、前端或提交。

在 `src/agent_studio/config.py` 定义继承 BaseSettings 的 ArkSettings。统一前缀为 `ARK_`。把 .env 路径锚定在当前源文件所在的项目，避免启动目录影响结果。进程环境变量优先于本机文件，空值按未配置处理。

| 环境变量 | 字段与约束 |
| --- | --- |
| ARK_API_KEY | api_key 使用 SecretStr，必填，缺失时报错 |
| ARK_MODEL_ID | model_id 使用 str，必填，使用本账号已开通的模型或接入点标识 |
| ARK_TIMEOUT_SECONDS | timeout_seconds 使用 float，默认 30 秒，必须大于 0 |

只在调用模型的入口创建配置实例。缺少模型凭据时，配置校验应失败，API 的存活检查仍应可用。验收时检查路径、字段映射、超时转换、无效值与现有接口测试，不打印密钥，不发模型请求。

验收结果见 [ArkSettings](../../apps/api/src/agent_studio/config.py)。在仓库根目录和 apps/api 下解析到同一配置路径。隔离进程中验证了默认超时 30 秒、浮点转换、非正数和非法文本拒绝、空值与缺失值处理、环境变量覆盖和密钥脱敏。禁用模型配置后，GET /health 仍返回 200。原接口测试通过。配置可读不代表方舟已授权。

## 02.2.2 从 HTTP 理解模型调用

先按[方舟 Chat Completions 文档](https://docs.volcengine.com/docs/ark/chat-api?lang=zh)使用北京地域的标准请求地址 `POST https://ark.cn-beijing.volces.com/api/v3/chat/completions`。结合[鉴权说明](https://docs.volcengine.com/docs/ark/base-url-and-authentication?lang=zh)区分四类数据。

| 位置 | 内容 |
| --- | --- |
| HTTP 请求头 | Content-Type 为 application/json。Authorization 使用 Bearer 认证，仅在发送前从 SecretStr 获取真实值，禁止记录完整请求头 |
| JSON 请求体 | model 取自配置，messages 按顺序保存消息，首次使用 stream=false |
| 消息 | system 提供任务指令，user 提供本轮问题，assistant 保存模型回复，tool 携带工具执行结果并用 tool_call_id 关联请求 |
| 客户端 | timeout_seconds 传给 HTTP 客户端，不写入消息或 JSON 请求体 |

在 `apps/api/scripts/ark_chat.py` 中先写 `build_payload(model_id: str, question: str) -> dict[str, object]`，只组装请求体。02.2.3 中由调用方读取配置并发起真实请求，02.2.4 再检查回复、结束原因和用量。此阶段不新增 FastAPI 路由。

两组输入验证了模型和问题映射、消息顺序、系统指令、布尔值和 JSON 序列化。脚本目录已统一为 scripts。

## 02.2.3 通过异步 HTTP 客户端发送非流式请求

在[方舟脚本](../../apps/api/scripts/ark_chat.py)中保留纯函数，另写异步入口 main。HTTPX2 已从 dev 移入运行依赖。用 async with 管理 AsyncClient 的连接，用 await 等待 post。传入 json 参数时客户端负责序列化和 Content-Type。只在请求头中调用 `get_secret_value()`，禁止打印凭据和请求头。

在 `apps/api` 执行 `uv run --locked python scripts/ark_chat.py`。首次只发一条短问题，不自动重试。核对状态码和首条回复，失败时只记录状态码、错误码和请求 ID 等脱敏信息。普通非流式响应的 raise_for_status() 与 json() 均直接调用，不加 await。模块被导入时不应自动发送请求。

首次由学习者执行，终端显示 HTTP 200 和一句 AI Agent 定义。脚本只打印了正文，无法从文字长度反推该次 Token 用量或结束原因。

## 02.2.4 读取真实的非流式响应

经授权，复用脚本中的问题、系统提示词、请求体构建函数和本机模型配置，向方舟另发一次请求。以下数据仅属于这次复测。HTTP 200，客户端从发起请求到收到完整响应约 1750 毫秒，未测首个 Token 耗时。

| 字段 | 实测值 | 解释 |
| --- | --- | --- |
| object / model | chat.completion / deepseek-v4-1-flash-economy-261017 | 返回对象类别和模型标识 |
| choices[0].message.role | assistant | 本次只有一个候选，正文在 message.content |
| choices[0].finish_reason | stop | 该候选结束生成。需与 HTTP 状态码及业务结果分开看 |
| usage.prompt_tokens | 52 | 本次模型输入，包括系统指令和问题 |
| usage.prompt_tokens_details.cached_tokens | 0 | 输入中没有缓存命中 |
| usage.completion_tokens | 57 | 输出总量，已含下面的推理用量 |
| usage.completion_tokens_details.reasoning_tokens | 13 | 输出中的推理部分，不能重复累加 |
| usage.total_tokens | 109 | 52 + 57。扣除推理后，非推理输出为 44 Token |

根据[方舟 Chat Completions 协议](https://docs.volcengine.com/docs/ark/chat-api?lang=zh)，还要区分 length 截断、tool_calls 请求调用工具、content_filter 输出受限。工具调用请求本身不能证明工具已执行。后续每次模型调用只统计一次 usage，缺失时标为未知。

按[方舟常规在线推理价目表](https://console.volcengine.com/ark/region%3Acn-beijing/docs/model-pricing)，若适用 DeepSeek-V4.1-Flash 经济版文本单价，本次无缓存命中，空闲时段估算为 (52 × 0.8 + 57 × 3.2) / 1,000,000 = 0.000224 元，高峰时段为 0.000448 元。此处只估算输入输出费用，实际扣费以账户账单为准。

学习者完成打印逻辑后，将计时范围收窄到 `await client.post(...)`，并将缺失或为 null 的 Token 数显示为“未知”。使用 HTTPX2 MockTransport 做了三组离线检查，覆盖上表的用量、缺失 usage、明细为空。缓存命中 0 保留为 0。根目录 `pnpm test:api -q -W error` 通过 2 项接口测试。

## 02.2.5 对照 OpenAI 兼容 SDK

在 apps/api 执行 `uv add openai`，新建 scripts/ark_chat_sdk.py，保留原生脚本。通过 `from scripts.ark_chat import build_payload, display_tokens` 复用请求和显示逻辑。使用相同模型、系统指令、问题、超时和非流式设置。

- [方舟兼容接入](https://docs.volcengine.com/docs/ark/compatible-with-openai-sdk?lang=zh)使用 `https://ark.cn-beijing.volces.com/api/v3` 作为 base_url。AsyncOpenAI 负责补齐路径、构造鉴权头、序列化请求、解析响应和映射 HTTP 异常。
- [SDK 的重试机制](https://github.com/openai/openai-python#retries)默认会对部分错误最多重试两次。对照时显式设 max_retries=0。用 perf_counter 只包住 await 调用。SDK 耗时包括对象解析，两次生成耗时不能直接用于估算 SDK 开销。
- 在 apps/api 执行 `uv run --locked python -m scripts.ark_chat_sdk`。确认返回类型、模型、正文、结束原因、耗时和可用的 Token 统计。允许两次输出不同。只打印选定字段，不输出凭据、完整响应或推理正文。

预检使用 `uv run --locked --with openai` 临时加载 openai 3.74.1。以测试凭据和 MockTransport 在本机拦截请求，验证 POST 路径、Bearer 格式和 JSON 内容与原生调用一致。离线 200 样例解析为 ChatCompletion，429 样例抛出 RateLimitError，关闭重试后仅尝试一次。

学习者安装依赖后，在 apps/api 执行 `uv run --locked python -m scripts.ark_chat_sdk`。真实方舟响应为 ChatCompletion，模型为 deepseek-v4-1-flash-economy-261017，角色 assistant，结束原因为 stop，耗时 1802 ms。输入 52、输出 64（含推理 22）、缓存命中 0，总量 116。与上次同题相比，推理增加 9，非推理输出从 44 变为 42，合计多 7。两次采样无法分离网络、模型和 SDK 各自的耗时。

### 从脚本第 33 行跟读 SDK

本机源码根目录为 `apps/api/.venv/Lib/site-packages/openai/`。以下行号对应 3.74.1，升级后按方法名查找。

| 入口 | 要观察的行为 |
| --- | --- |
| `_client.py:916` 和 `resources/chat/chat.py:49` | chat 和 completions 是缓存属性。二者持有同一个底层客户端，访问属性不发请求 |
| `resources/chat/completions/completions.py:3476` | 跳过类型重载，找到异步实现。转换请求参数，声明相对路径和 cast_to=ChatCompletion |
| `_resource.py:34` 和 `_base_client.py:2547` | _post 绑定 client.post，后者将请求选项交给 request |
| `_base_client.py:2241`、`:2123`、`:2293` | 构造请求，等待 HTTPX2 发送和接收，检查状态。429 进入 _make_status_error，映射为 RateLimitError |
| `_response.py:270` 和 `_base_client.py:956` | 非流式 JSON 解析后按目标类型构造嵌套对象。对象类型不能保证有可展示的正文 |

助手用测试凭据和离线传输层跟踪了[学习者的脚本](../../apps/api/scripts/ark_chat_sdk.py)，完整用量、无 usage、无用量明细和 429 四种情况均通过。每种只发送一次本地测试请求。apps/api 下 `uv lock --check --offline`、`uv sync --check --offline --locked` 和根目录 `pnpm test:api -q -W error` 均通过。未额外请求方舟。

## 02.2.6 用 FastAPI 提供单轮对话

目标是让前端只依赖自己的请求和响应契约。先用本地 `POST /api/chat` 练习单轮非流式调用。后续正式会话由建轮和 SSE 接口承接。当前没有鉴权，服务仅监听本机。

1. 在 `src/agent_studio/chat.py` 定义 ChatRequest、TokenUsage、ChatResponse。请求只接收 question，去除首尾空白后不能为空。响应暴露 answer、model、finish_reason 和可为空的 usage。用量保留 prompt_tokens、completion_tokens、total_tokens 三个整数，未知用量用 null 表示。
2. 将 build_payload 从原生脚本移到业务包，两个脚本从业务包导入。display_tokens 只用于终端。写异步函数 generate_reply，接收问题，按需读取 ArkSettings，调用 SDK 后显式映射返回字段。检查空 choices 和空正文，避免下标错误和虚假成功。不要在模块导入时读取必填凭据。
3. 在 `main.py` 注册路由，由 FastAPI 处理[请求体](https://fastapi.tiangolo.com/tutorial/body/)和[响应模型](https://fastapi.tiangolo.com/tutorial/response-model/)，路由内直接 await。上游异常、超时和错误响应统一处理留到 02.2.7。

### 第一项验收与第二项提示

[chat.py](../../apps/api/src/agent_studio/chat.py) 中的三个模型已通过 16 项临时离线检查。ChatRequest 在去除首尾空白后接受 1 到 2000 个字符，拒绝缺失、null、空白和超长输入。TokenUsage 允许零，三个字段均拒绝负数。ChatResponse 支持省略 usage、显式传入 None 和嵌套用量，并能定位嵌套的非法值。根目录 `pnpm test:api -q -W error` 通过原有两项测试。未请求方舟。

另用本机 SDK 的 CompletionUsage 实例验证，直接传给 ChatResponse 的 usage 字段会触发 `model_type` 校验错误。实现 `async def generate_reply(question: str) -> ChatResponse` 时，若有用量，显式取三个计数构造自己的 TokenUsage，若缺失则保留 None。将 `build_payload` 与 `ARK_BASE_URL` 移入 chat.py，由脚本导入。业务函数不打印、不启动事件循环，空候选和无有效正文时抛出明确异常。路由和真实请求留到第三项。

### 第二项验收与第三项实操

两个脚本都从 `agent_studio.chat` 导入 `build_payload` 和 `ARK_BASE_URL`。`generate_reply` 在函数内读取配置，异步调用 SDK，检查候选和正文后返回自己的 ChatResponse。用临时 `uv run --offline --locked python -B -` 脚本和 HTTPX2 MockTransport 在本机验证了正常回答、无 usage、空候选、null 正文、空字符串、空白正文、429 共 7 种情况。每种只尝试一次，客户端均已关闭。429 向上抛出 RateLimitError，HTTP 错误映射留到 02.2.7。根目录 `pnpm test:api -q -W error` 通过原有两个测试。未调用真实模型。

注册前，8200 端口上的 Agent Studio API 只声明 `/` 和 `/health`。在 [main.py](../../apps/api/src/agent_studio/main.py) 导入 ChatRequest、ChatResponse 和 generate_reply，新增 `POST /api/chat`。参数类型决定 JSON 请求体的校验方式，返回类型决定响应模型。路由取出已校验的 question，await 业务函数并返回结果。

### 第三项验收

学习者在 [Swagger UI](http://127.0.0.1:8200/docs) 实测 `POST /api/chat`。全空白问题返回 422，有效问题返回 200，模型 deepseek-v4-1-flash-economy-261017，结束原因为 stop，输入 59、输出 65、合计 124 Token。助手核对了 8200 上的 [OpenAPI](http://127.0.0.1:8200/openapi.json)，路由及三个模型与当前源码一致，健康检查正常。通过 TestClient 和 `agent_studio.main.generate_reply` 调用记录验证缺失、全空白、超长三个输入均返回 422，错误位置为 body.question，业务函数调用 0 次。根目录 `pnpm test:api -q -W error` 通过原有两项测试。未额外请求方舟。

## 02.2.7 异常处理、单次模型调用超时与自动化测试

改动前的临时离线实验在真实 FastAPI 路由下替换 SDK 的 create 方法。注入 APITimeoutError 或 RateLimitError，两次都得到 500。把配置设为 0.1 秒，替换方法异步等待 0.25 秒后成功，接口返回 200。该替身绕过网络，只验证业务层尚无独立的等待期限，不能据此评价 SDK 网络超时。未更改本地配置。

1. 先做超时。用 `asyncio.timeout` 包住单次 create 调用，保留 SDK 的网络超时与零重试。将 SDK 超时和本地等待到期归为 ModelTimeoutError，路由返回 504 和稳定的 MODEL_TIMEOUT 错误码。测试分别注入异常和真正挂起的协程，确保均不访问方舟。
2. 再处理限流、连接故障、上游响应异常及空结果。区分本地校验、服务端配置与供应商故障，避免暴露上游原文、凭据和请求内容。
3. 补齐 200、422、上游错误、脱敏和健康检查的自动化回归，核对 OpenAPI 与运行结果，再整理 STEP 02.2 提交。

### 第一项验收

学习者已在 [chat.py](../../apps/api/src/agent_studio/chat.py) 将 SDK 超时与本地等待超时映射为 ModelTimeoutError，在 [main.py](../../apps/api/src/agent_studio/main.py) 转为 504。`pnpm test:api -v -W error` 通过 3 项。仓库内 [test_chat.py](../../apps/api/tests/test_chat.py) 覆盖路由接收业务超时的场景。

另用临时 HTTPX2 MockTransport 离线运行实际路由、业务函数和 openai 3.74.1。传输层 ReadTimeout 和 0.1 秒期限下的慢协程均得到 504 / MODEL_TIMEOUT。慢协程收到取消信号。两条路径均只尝试一次并关闭客户端。未访问方舟。临时实验尚未写入 pytest。

### 第二项设计与待验收场景

改造前，离线注入上游 401、403、429、503、连接失败、空候选和空白正文均得到 500。当前 OpenAPI 仅列出 200 和 422。拟在业务层把 SDK 故障转换为 ModelError 子类，保留异常链。在 HTTP 层注册单个 ModelError 处理器，用固定文案返回 `detail.code` 和 `detail.message`，保留 FastAPI 请求校验的 422 结构。第三项补全错误响应的 OpenAPI 声明和持久化测试。

| 场景 | 业务码 | 本地 HTTP |
| --- | --- | --- |
| SDK 超时或本地等待到期 | MODEL_TIMEOUT | 504 |
| 上游 429 | MODEL_RATE_LIMITED | 503 |
| 上游 401、403 或 ArkSettings 校验失败 | MODEL_CONFIG_ERROR | 503 |
| 连接失败或上游 5xx | MODEL_UNAVAILABLE | 503 |
| 空候选、无正文或 SDK 响应校验异常 | MODEL_INVALID_RESPONSE | 502 |
| 其他上游状态异常 | MODEL_UPSTREAM_ERROR | 502 |

按具体异常到父类的顺序捕获。配置校验异常只在读取设置处转换。保留原始异常供受控排查，禁止向调用方回传异常原文。参考 [Python 异常匹配](https://docs.python.org/3.12/tutorial/errors.html)、[SDK 异常](https://developers.openai.com/api/reference/python/) 和 [FastAPI 自定义异常处理器](https://fastapi.tiangolo.com/tutorial/handling-errors/)。

### 第二项七种上游故障验收

`pnpm test:api -v -W error` 通过仓库内 3 项测试。另在 apps/api 使用临时 `uv run --locked --offline python -B -`，以 TestClient 请求实际路由，保留业务函数与 SDK，通过 HTTPX2 MockTransport 注入故障。使用测试配置，未读取真实密钥或请求方舟。

- 上游 401、403 转为 503 / MODEL_CONFIG_ERROR，429 转为 503 / MODEL_RATE_LIMITED，503 和连接失败转为 503 / MODEL_UNAVAILABLE，空候选和空白正文转为 502 / MODEL_INVALID_RESPONSE。七项均核对完整 JSON、未回显测试凭据和上游原文、仅尝试一次并关闭客户端。
- 额外验证了上游 400、两种超时、null 正文、异常配置、三种本地非法输入和离线 200 响应。以上临时检查均通过。HTTP 状态码当前由 main.py 映射表决定，exceptions.py 的同名类属性未使用，建议移除重复配置。

### 第三项验收与测试分工

学习者已移除异常类中的重复状态码。自动化测试由助手编写和运行，业务逻辑继续由学习者优先动手。测试依赖沿用现有环境，根目录执行 `pnpm test:api -v -W error` 和 `pnpm test` 均为 35 passed。

| 测试文件 | 数量 | 验证目标 |
| --- | ---: | --- |
| [test_system.py](../../apps/api/tests/test_system.py) | 2 | 根路径和健康检查 |
| [test_chat.py](../../apps/api/tests/test_chat.py) | 13 | 7 种业务异常和固定文案，5 种非法输入不触发业务调用，正常请求去除首尾空白并序列化 |
| [test_chat_service.py](../../apps/api/tests/test_chat_service.py) | 16 | 以测试配置和 HTTPX2 MockTransport 执行 SDK 请求与解析，覆盖正常映射、可选用量、上游错误、两种超时、取消和无效响应 |
| [test_openapi.py](../../apps/api/tests/test_openapi.py) | 4 | 请求约束、成功及校验错误契约、三种模型错误的实际响应和文档一致性 |

首轮业务层测试得到 14 通过、2 失败。缺少 message 时触发 AttributeError，total_tokens 为负数时触发 ValidationError。在 [chat.py](../../apps/api/src/agent_studio/chat.py) 中先检查消息与文本，再仅对响应模型构造的 ValidationError 做转换。两个回归用例现均得到 502 / MODEL_INVALID_RESPONSE。读取配置时校验失败仍归为 503 / MODEL_CONFIG_ERROR。

FastAPI 的全局异常处理器决定实际 HTTP 响应。路由的 `responses` 负责在 OpenAPI 中声明额外响应。[main.py](../../apps/api/src/agent_studio/main.py) 两处共同使用 ModelErrorResponse。改造前四项契约测试失败，补齐声明后全部通过。已核对运行中的 8200 服务，`/api/chat` 声明 200、422、502、503、504，`/health` 正常。真实模型调用沿用 02.2.6 的 Swagger 证据，本次回归未请求方舟。

### 单轮调用复盘

- **为什么分层测试？** 路由层替换业务函数，确认用户看到的错误码和文案。业务层保留 SDK、替换网络，确认上游 429 能够先转为限流异常。两层验证不同的失败位置。
- **为什么要单测两种超时？** 网络读取超时与整次等待到期的触发机制不同。慢协程用例还检查本地等待是否被取消，远端是否停止计费需要供应商提供证据。
- **为什么接口能返回 504，生成的前端类型却缺少它？** 异常处理器和 OpenAPI 声明可能不同步。契约测试同时检查声明和真实路由输出。

STEP 02.2 单轮非流式调用已提交（`e020119`）。D02 还要验证流式响应、工具请求和 Embedding。

## 02.3.1 读取方舟流式响应

先用独立脚本理解方舟发给后端的数据，再用异步生成器提取业务事件，最后练习 FastAPI 输出 SSE。D06 再把 SSE 订阅接入持久化 Turn。当前保留非流式 `POST /api/chat`。

学习者在 apps/api 创建 `scripts/ark_chat_stream.py`，沿用 [SDK 脚本](../../apps/api/scripts/ark_chat_sdk.py) 的问题、配置和零重试策略。只在新脚本的请求字典覆盖 `stream=True` 并设置 `stream_options={"include_usage": True}`。用同一个 asyncio.timeout 覆盖创建和消费流，保持客户端与流的上下文直到读完。

- 从调用 create 前用 perf_counter 计时。分别记录第一个 SDK 片段、第一段含非空白字符的正文、流正常读完三个时间点，均减去同一起点。片段数量不能代替 Token 数。
- 先收集 chunk.usage，再判断 choices。保留最后一次非空用量和结束原因，遇到 finish_reason 继续读。只输出 delta.content，保留空格与换行，不输出推理正文、凭据或整个片段。缺失值记为未知。
- 在 apps/api 执行 `uv run --locked python -m scripts.ark_chat_stream`，观察增量输出并核对三个时间、结束原因和 Token。一次真实调用会消耗额度。

预检使用本机 openai 3.74.1 和 HTTPX2 MockTransport，在内存中输入角色、两段正文、结束原因、仅含用量的五个 SSE 事件及结束标记。确认 AsyncStream 能迭代 ChatCompletionChunk，尾段 choices 可为空，流关闭后原请求体仍为非流式。该检查未调用方舟，实际模型的分片和用量仍待学习者验证。

学习者已完成[流式脚本](../../apps/api/scripts/ark_chat_stream.py)并确认方舟实测成功，未提供本次终端数据。代码检查后修正两处细节。首段计时排除纯空白，实际打印保留原文。用同一 asyncio.timeout 覆盖创建和读取，并用 async with stream 确保提前退出时关闭响应。[两项回归](../../apps/api/tests/test_ark_chat_stream.py)先失败后通过，根目录 `pnpm test:api -q -W error` 共 37 passed。回归使用离线传输层，未重发付费请求。

## 02.3.2 HTTP 流式传输与 SSE

一个请求得到一份 HTTP 响应，正文可以分批到达。HTTP/1.1 可用 [chunked](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.1) 传输长度未知的正文，HTTP/2 使用 [DATA 帧](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.1)。HTTP 解码后交给应用的字节块大小仍可能变化。

### 本机回环实验

在 127.0.0.1 临时端口用 asyncio.start_server 提供合成的 HTTP/1.1 响应，设置 Content-Type 为 text/event-stream，Transfer-Encoding 为 chunked。使用本机 AsyncOpenAI 读取，并用同一组字节独立核对 SSE 事件数。服务已关闭，以下计数仅属于该实验。

| 发送的 HTTP 正文块 | 载荷 | 到此完整的 SSE 事件累计数 |
| --- | --- | ---: |
| 1 | 事件开头直到“你”的第一个 UTF-8 字节 E4 | 0 |
| 2 | BD A0 及第一条事件剩余部分，随后是“好”和 stop 两条事件 | 3 |
| 3 | usage 和 [DONE] | 5 |

HTTP 的零长度终止块另计。五条事件经 SDK 转换得到四个 ChatCompletionChunk，正文仅两段，拼成“你好”。finish_reason 表示候选结束，仍需读取用量。SDK 消费 [DONE] 后结束迭代。SSE 本身不定义 [DONE]。传输意外断开时，不能仅凭读循环结束就认定业务成功。

### 源码与前端对应

本机 openai 3.74.1 的 `_streaming.py` 从第 199 行读取响应字节，第 489 行把跨块字节拼成完整行，第 502 行按空行分发事件，第 224 行识别结束标记，其余数据解析为对象。前端使用 fetch POST 时应增量解码 UTF-8，缓存残行，按 [SSE 规范](https://html.spec.whatwg.org/multipage/server-sent-events.html#event-stream-interpretation) 识别 CR、LF、CRLF 和事件边界。多个 data 行用换行拼接，冒号开头的是注释。拿到完整 data 后再按应用协议处理 JSON。

D02 先练习 POST 直接读取流。D06 再分开 HTTP 建轮和 SSE 订阅，避免重连重复发起执行。流开始后若已发送 HTTP 200，后续故障需设计流内错误事件和客户端断流检测。

## 02.3.3 用异步生成器交付业务事件

在 [chat.py](../../apps/api/src/agent_studio/chat.py) 里新增 `stream_reply(question)`，保留现有单轮非流式接口和实验脚本。调用方使用 `async for` 拉取事件。第一次取值时才开始执行生成器，每次 yield 暂停并保留局部状态，下次取值时继续执行。前端可类比 TypeScript 的 async function* 和 for await...of。

| 事件 | 字段 | 时机 |
| --- | --- | --- |
| ReplyDelta | type 为 delta，content 为原始非空字符串 | 正文到达立即交付，保留空格和换行 |
| ReplyDone | type 为 done，model、finish_reason、usage | 流正常读完，已见有效正文且有结束原因，交付一次。usage 缺失为 None |

先保存非空 usage，再处理 choices。收到 finish_reason 后继续读，保留上游原因，包括 length。纯空白回答、缺少结束原因时抛 ModelInvalidResponseError。异常或取消时不能在 finally 补发 done。消费方提前退出时应主动关闭生成器。SDK 网络超时与整次执行期限分开管理，避免在 yield 挂起期间误取消消费方。SSE 文本编码留给 02.3.4。

学习者完成了生成器与事件模型。[流式业务测试](../../apps/api/tests/test_stream_reply.py) 复用 [conftest.py](../../apps/api/tests/conftest.py) 的离线配置与 HTTPX2 传输层，保留 SDK 实际解析。首批 14 项中 3 项失败，修正后补测等待中的截止时间与调用方主动取消。新增 16 项全部通过，根目录 `pnpm test:api -q -W error` 共 53 passed。本次未向方舟发送请求。

- 首段到达即可消费。空格、换行、无用量和 length 结束原因均保留。异常断流不发 done，提前关闭或取消等待会释放连接。
- 原来的 asyncio.timeout 跨过 yield，会取消正在处理片段的消费方。现在创建流、逐次取值共享同一个绝对截止时间，仅在等待上游时开启计时器。消费方的处理时间仍计入总预算，超期后恢复取值会抛出 ModelTimeoutError。
- 上游在 HTTP 200 后返回错误事件，转换为 ModelUpstreamError。损坏的 JSON 转换为 ModelInvalidResponseError。下一步需要区分 HTTP 响应前后的错误。

## 02.3.4 用 StreamingResponse 输出 SSE

保留非流式路由。在 main.py 实现 `POST /api/chat/stream`，复用 ChatRequest。用异步生成器消费 stream_reply，配合 contextlib.aclosing 管理上游生成器。每个事件单独产出 `event: <type>\ndata: <JSON>\n\n`。JSON 使用 model_dump_json 排除 type，让正文换行保留为 JSON 转义。done 后无需额外发送 [DONE]。

返回 StreamingResponse，media_type 为 text/event-stream，路由声明相同的 OpenAPI 媒体类型。已经提交的 HTTP 200 无法再改为 502/503/504，流内错误与取消处理在 02.3.6 完善。

学习者已在 [main.py](../../apps/api/src/agent_studio/main.py) 实现三个函数，确认 curl 流式请求成功。本次未提供原始片段和用量，助手未重复请求方舟。运行中的 8200 已声明 text/event-stream。

[SSE 测试](../../apps/api/tests/test_chat_sse.py) 新增 9 项，根目录 `pnpm test:api -q -W error` 为 62 passed。覆盖换行与引号转义、无用量、非法输入、OpenAPI、生成器提前关闭和 ASGI 时序。时序实验只替换 SDK 的 HTTP 传输，上游先发“你”，直到 ASGI 发出首个 delta 才返回“好”和用量。验证首段先行、单次 done、无推理正文、响应头及内容。仅检查最终拼接结果无法证明增量交付，ASGI 发送也不能证明浏览器已经绘制。

## 02.3.5 浏览器消费 POST 流

开发时从 [Studio](http://127.0.0.1:5176/) 调用相对路径 `/api/chat/stream`。[Vite 代理](../../apps/studio/vite.config.ts) 保留 /api 前缀，转到 127.0.0.1:8200。直连 8200 及经 5176 发送空白问题均为 422 / body.question，`pnpm build` 通过。此配置只用于开发，部署另配 Nginx。

1. 在 apps/studio/src/chat-stream.ts 写与 Vue 无关的异步生成器。Fetch 发送 JSON，先检查 HTTP 状态、媒体类型和 body。TextDecoderStream 增量解码 UTF-8，保留未完整的帧，一次读取可产出零到多条事件。当前端点固定使用 LF 空行和单行 JSON，type 取自 event 行。保留正文原始空白，未见 done 就断流应报错。用 finally 释放 reader。
2. 在 Vue 中通过 for await...of 消费，收到 delta 就追加，收到 done 保存模型、结束原因和可选用量，length 提示截断。发送中禁用重复提交，保留失败前已收到的正文。纯文本插值配合 white-space: pre-wrap。

### 02.3.5-A 从网络字节读出事件

学习者完成的 [chat-stream.ts](../../apps/studio/src/chat-stream.ts) 已从 Python 包移到 Studio。解码器处理被拆开的中文字符，缓冲区处理跨块空行，循环逐个取出同一块里的完整事件。收到 `done` 才算正常结束。提前退出时取消读取并释放锁。

根目录 `pnpm test:studio` 通过 [13 项离线测试](../../apps/studio/tests/chat-stream.test.mjs)，涵盖逐字节分块、CRLF、多行 data、心跳、提前退出、缺失 done、损坏的事件和错误响应。测试使用本地字节流，不调用方舟。

### 02.3.5-B 在浏览器观察模型响应

[调试台](../../apps/studio/src/App.vue) 的两个视图共享[同一次运行](../../apps/studio/src/use-debug-run.ts)。对话预览拼接正文，事件流保留各条事件和到达时间。切换视图不会重新请求。每次发送仅传当前问题，下一次运行会替换当前记录。

经授权从浏览器发送一次“请用两句话解释 AI Agent 和普通聊天机器人的区别。”，经 Vite、FastAPI 到达方舟，模型为 `deepseek-v4-1-flash-economy-261017`。

| 浏览器观察点 | 实测 |
| --- | --- |
| 第一段非空白正文 | 1726 ms |
| 最后一段正文 | 2474 ms |
| done | 2481 ms，finish_reason 为 stop |
| 事件 | 25 个 delta 和 1 个 done |
| 模型用量 | 输入 59，输出 87，总计 146 Token |

首段延迟从页面开始发送算起，包含代理、服务端处理、模型生成和网络传输。一个 delta 可以包含多个字，事件数无法推算 Token 用量，应读取 done 中的 usage。上游未提供用量时界面显示“—”。

根目录 `pnpm test` 通过 62 项 API 和 13 项 Studio 测试，`pnpm typecheck` 与 `pnpm build` 通过。浏览器停止按钮调用 AbortController，本次真实请求正常结束。上游能否及时释放、HTTP 200 后如何传递流内错误留到 02.3.6 验证。

## 02.3.6 流式异常与取消

**A · 流内失败（已验收）**　学习者在 [main.py](../../apps/api/src/agent_studio/main.py) 的 `stream_sse()` 捕获 `ModelError`，复用业务错误码和公开提示。本地临时启动 Uvicorn，保留 SDK 和真实 HTTP 下行，仅在上游传输层注入超时。HTTP 200 后依次收到“你”“好”和 `error`（MODEL_TIMEOUT），无 done，未泄露原始异常。Studio 保留已收到的正文，记录错误终态。临时 Node 输入验证 error 后不再接收后续片段，`pnpm build` 通过。未请求方舟，未新增测试文件。

**B · 取消与清理（已验收）**　此前复现了上游读取被取消后，异步关闭又在等待时被中断。学习者在 [stream_reply](../../apps/api/src/agent_studio/chat.py) 捕获 `CancelledError`，对已经创建的流和客户端依次使用 `anyio.move_on_after(2, shield=True)` 保护清理，最后重新抛出取消。每个资源各有两秒清理预算，模型生成不受保护。

通过 `uv run --offline --locked --directory apps/api python -` 在临时进程启动 Uvicorn 和本地可控上游，使用真实 TCP 和 SDK，不请求方舟。观察 ASGI 写出事件、异步关闭完成、取消传播和上游连接结束。

| 断开时机 | 服务端发出的 SSE 事件 | 观察结果 |
| --- | --- | --- |
| SDK 等待上游响应头 | 无 | 客户端关闭、取消传播、上游读到 EOF |
| 已收到两段正文，正在等待下一段 | 两个 delta | 上游读到 EOF、流关闭、客户端关闭、取消传播 |

两次均未写出额外的 done 或 error。此次验证直连 API，未验证代理转发取消或供应商停止计费。

## 02.3.7 流式模块复盘

沿用 02.3.5 的浏览器真实调用和 02.3.6-A 的本地超时记录，本轮仅复验取消与释放。已有测试文件保留，未新增或重复执行全量用例。

| 面试追问 | 回答要点 |
| --- | --- |
| 如何证明是增量交付？ | 浏览器在 1726 ms 收到首段，2481 ms 收到 done。检查完成后的整段文本无法证明首段到达时间。 |
| 为什么 HTTP 200 仍会失败？ | 响应头已发出，业务失败通过 error 表达。客户端收到 done 才确认成功，无终态断流按中断处理。 |
| 为什么有 async with 还要保护清理？ | 退出上下文时的异步关闭也有等待点，可能再次被取消。只对清理设置有时限的保护，之后让取消继续传播。 |
| 每次断开都要取消任务吗？ | 当前单轮 POST 的执行随请求结束。D06 持久化 Turn 将区分订阅连接和运行任务，支持重连，用户主动停止走显式取消。 |

D02 剩余两项为 02.4 验证模型发出工具调用、服务端执行并回填结果，02.5 验证真实 Embedding 及维度。通用多轮 Agent Loop 在 D07 实现。

## 02.4 第一次 Tool Calling

02.3 已提交（`2486835`）。本步由学习者在 `apps/api/scripts/ark_tool_call.py` 手写一条非流式工具调用链路，沿用 [SDK 脚本](../../apps/api/scripts/ark_chat_sdk.py) 的配置、客户端和异步入口。先用一个问题验证 V1 依赖升级助手的第一个数据源。

> 请使用工具查询 npm 上 vue 的 latest 当前指向哪个版本，只回答包名、版本和来源链接。

1. 用 Pydantic 定义 `NpmLatestArgs`，`package` 限定为 `vue`、`vite`。用 `model_json_schema()` 生成函数参数声明，再用 `model_validate_json()` 校验模型生成的参数字符串。
2. 声明只读工具 `get_npm_latest`。Python 用 httpx2 请求固定域名下的 `https://registry.npmjs.org/{package}/latest`，检查 HTTP 状态，只保留 name、version、source。已在本机直连 vue 端点确认 200 和所需字段。
3. 首轮请求给出工具描述，检查一个 function 调用、名称和参数，再由 Python 执行。工具请求缺失、数量异常或名称不匹配时明确停止。本次不扩展多工具调度。
4. 原有 messages 依次追加首轮 assistant 完整消息和 role 为 tool 的结果，`tool_call_id` 对应调用的 id，content 为结果 JSON 字符串。第二轮只总结，检查没有待执行调用、回答与 npm 版本和链接一致。参考[方舟函数调用文档](https://console.volcengine.com/ark/region%3Acn-beijing/docs/function-calling)。

学习者在 apps/api 执行 `uv run --locked python -m scripts.ark_tool_call`，实际使用的问题为“Vue 现在最新的版本是什么？”。[工具脚本](../../apps/api/scripts/ark_tool_call.py) 首轮以 `tool_calls` 结束，模型选择 `get_npm_latest`，参数为 JSON 字符串。Pydantic 校验后 Python 查询 npm，得到当次 vue 版本 3.5.48 和来源链接。第二轮按调用 ID 回填结果，模型以 `stop` 结束，版本与工具结果一致。

**证据边界**　工具只查询了 npm latest。实际问题没有要求返回链接，最终回答未附来源，给出的 Vue 2 维护日期与 Vue 3.6 状态也没有本次工具结果作为依据。需要稳定引用时可由应用直接展示工具返回的 source。检查后补充了单调用数量检查，防止多条调用只回填第一条，未重新请求模型。

**面试追问：两轮模型调用就是 Agent Loop 吗？**　此脚本把第二次请求固定为总结，不再提供工具。D07 会让每轮模型根据最新历史决定下一步。每轮只追加一次 assistant，为每条调用按 ID 回填一条结果。没有工具且正常完成才返回最终正文。轮数、超时和停止条件由应用控制。

## 02.5 文本向量与相似度（已实测）

目标是比较语义相近和无关的文本。使用方舟[向量化文档](https://console.volcengine.com/ark/region%3Acn-beijing/docs/vectorization)中的多模态向量接口，只传文本。学习者已用 `doubao-embedding-vision-251215` 实测通过，沿用独立的对话模型配置。

1. 在 ArkSettings 增加可选的 `embedding_model_id`，对应 `ARK_EMBEDDING_MODEL_ID`。同步 .env.example 的空值，仅在向量脚本中要求有值。
2. 在 `apps/api/scripts/ark_embedding.py` 复用 ArkSettings、ARK_BASE_URL 和一个 httpx2.AsyncClient。每段文本单独 POST 到 `/embeddings/multimodal`。同一文本相似度实验使用相同模型、维度和 instructions。
3. 在 apps/api 执行 `uv run --locked python -m scripts.ark_embedding`。先获取第一条向量，成功后复用它并继续取另外两条。记录模型名、每条向量长度、前五个数和 usage.total_tokens。若无权限则停止，核对模型开通情况，必要时改用真实本地嵌入模型。
4. 计算 A 与 B、A 与 C 的余弦相似度，预期语义更近的一对得分更高。保留实际结果，不设置固定阈值。D13 再做文本切分、入库和批量召回。

### 本次实测与面试复盘

学习者执行 [ark_embedding.py](../../apps/api/scripts/ark_embedding.py)，三条文本各返回 1024 维，合计 127 Token。助手检查了请求、配置与余弦实现，未重复调用方舟。

| 文本 | Token | 与 A 的余弦相似度 |
| --- | ---: | ---: |
| A 如何升级 Vue 项目的依赖版本？ | 43 | 基准 |
| B 怎样更新前端项目中的 npm 包？ | 43 | 0.7661 |
| C 如何制作一杯冰美式咖啡？ | 41 | 0.4096 |

- **为什么比较方向？** 对非零向量，点积除以两个向量的长度之积，消除了长度缩放的影响。`zip(..., strict=True)` 可以及时发现维度不一致。
- **分数能当概率吗？** 不能。这里 B 比 C 高 0.3565，说明这组候选的排序符合预期。A 和 C 都有“如何”，却表达不同的意图。生产阈值需用业务评测集校准。
- **如何迁移到向量检索？** pgvector 的 `<=>` 返回余弦距离，等于 1 减余弦相似度，按距离升序取最近邻。维度相同也不代表不同模型的向量可以混用。后续记录模型、维度和指令版本。
