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
