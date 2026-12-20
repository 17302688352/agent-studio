# 开发进度

**STEP 02.1 工程验收已通过，待学习者确认和提交。** [第二天实操记录](steps/day-02.md)已记录复验方法。确认后进入 STEP 02.2，从后端读取本机环境配置，向火山方舟发起第一次真实模型请求。

接续入口为[协作约定](../AGENTS.md)、[实战计划](../agent-studio-v1-plan.md)和[第一天实操记录](steps/day-01.md)。

| 小步 | 结果 | 验收依据 |
| --- | --- | --- |
| 01.1 环境与仓库 | 已确认 | Git 远端与本地提交一致。Node 22.23.0、pnpm 11.8.0、uv 0.13.13、Python 3.12.16 均可用。Docker CLI 和 Compose 已安装，Engine 当时未启动 |
| 01.2 工作区与协作约定 | 已确认 | 当时仅有私有根项目。离线冻结安装通过，Git 忽略规则通过 10 项检查 |
| 01.3 第一个应用 | 已确认 | 工作区识别根项目和 `@agent-studio/studio`。冻结安装、根命令启动、类型检查、根构建与应用独立构建均通过。浏览器实测 5176 开发模式、4176 生产构建预览与面板交互。临时越界导入触发 TS6059。学习者已完成三个实验 |
| 02.1.1 初始化 API | 已验收 | 学习者已创建 Python 包，`uv python find --directory apps/api --offline` 找到本机 CPython 3.12。初始化时尚无虚拟环境与锁文件 |
| 02.1.2 虚拟环境与依赖 | 已验收 | 运行依赖与开发依赖分组正确，锁文件与环境一致，四个包均能导入。Python 来自 apps/api/.venv，agent_studio 指向本地 src |
| 02.1.3 第一个 FastAPI 应用 | 已验收 | GET / 使用 app.title 和 app.version 返回服务名称和版本 |
| 02.1.4 请求生命周期 | 已确认 | 对照实测请求理解 Uvicorn、ASGI、FastAPI 路由与响应 |
| 02.1.5 健康检查 | 已验收 | GET /health 返回 200 和 {"status":"ok"}。两个接口的 OpenAPI 分组均为 System，摘要正确 |
| 02.1.6 自动化测试 | 已验收 | 学习者编写了两个接口测试，HTTPX2 替换 HTTPX 后，`pnpm test:api -q -W error` 全部通过 |
| 02.1.7 根命令 | 已验收 | `pnpm test` 通过。原 8200 已在运行，以 `pnpm dev:api --port 18200` 独立启动，两个实例均通过根路径、健康检查和 OpenAPI 验证 |

Studio 开发服务使用 127.0.0.1 的 5176 端口，验收时预览使用 4176。Chat 5177、API 8200、PostgreSQL 宿主端口 55433 在 01.1 时均可绑定，启动前复查。D03 前需启动并验证 Docker Engine。
