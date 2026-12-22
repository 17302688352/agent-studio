# D04 · Agent 管理 API

| 步骤 | 目标 | 验收 |
| --- | --- | --- |
| 04.1 创建 Agent | 应用账号、FastAPI 生命周期、请求级 Session、请求响应模型、创建事务 | Swagger 返回 201，按返回 ID 在开发库查到同一行，非法请求返回 422 |
| 04.2 列表与详情 | 分页、稳定排序、按 UUID 查询 | 刷新后可查，未知 ID 返回 404 |
| 04.3 更新与归档 | 按 revision 原子更新，归档后从默认列表隐藏 | 相同旧版本的两次更新只有一次成功，另一次返回 409 |
| 04.4 模型、Prompt 与草稿 | 模型选择、系统提示词、草稿配置与业务校验 | 保存后读回，错误能定位到字段 |
| 04.5 接口契约 | 导出 OpenAPI，生成 TypeScript 类型，接入 CI | 契约变化能在前端检查中被发现 |

## 04.1 第一个创建接口（已验收）

开发库为 agent_studio，隔离库仅供演练。创建只写 agents 一行，先不触发模型调用。D04 开始时数据库只有 studio_admin 管理员角色，根命令 pnpm dev:api 未注入 infra/.env。管理口令留给初始化与迁移。

### 一次性准备本地应用角色

在项目根目录连接开发库。

```powershell
docker compose --env-file infra/.env -f infra/compose.yaml exec db psql -U studio_admin -d agent_studio
```

首次在 psql 中执行。使用独立的本地密码，交互输入，避免留在命令历史中。

```sql
CREATE ROLE studio_app LOGIN;
\password studio_app
GRANT CONNECT ON DATABASE agent_studio TO studio_app;
GRANT USAGE ON SCHEMA public TO studio_app;
GRANT SELECT, INSERT ON TABLE public.agents TO studio_app;
\q
```

在 apps/api/.env.db 中写入 DB_PASSWORD 的本地值，文件已被 .gitignore 覆盖。apps/api/.env.db.example 只列空变量名。用独立 DatabaseSettings 读取该文件，密码使用 SecretStr。不要把数据库字段混入 ArkSettings 的 .env。

### 接线顺序

1. `config.py` 定义 DatabaseSettings。可以复用 SettingsConfigDict，指定 env_prefix 为 DB_，env_file 为 API_DIR / ".env.db"。用户名 studio_app，数据库 agent_studio，地址 127.0.0.1:55433。
2. `database.py` 复用 URL.create 的组装逻辑，应用使用独立账号和口令，保留现有脚本和 Alembic 的管理连接。API 引擎关闭 echo。将构造 Session 的依赖放在此处，从 request.app.state.session_factory 取工厂，async with 打开 Session 后 yield。
3. `main.py` 用 asynccontextmanager 定义 lifespan，启动时创建应用 Engine 和 Session 工厂，关闭时在 finally 中释放 Engine。将 lifespan 传给现有 FastAPI 实例。用 include_router 注册新路由。
4. `agents/schemas.py` 定义 AgentCreate 与 AgentRead。创建时去除字符串首尾空白，name 长度 1 到 100，description 可省略，拒绝额外字段。响应启用 from_attributes，包含 id、name、description、revision、created_at。
5. `agents/service.py` 用 async with session.begin() 包住新增、flush 和结果模型校验。通过显式字段赋值构造 Agent。事务正常退出后返回 AgentRead。该服务负责事务边界，依赖仅负责 Session 生命周期。
6. `agents/router.py` 使用 APIRouter，声明 POST /api/agents、201、response_model=AgentRead。用 Depends 注入 AsyncSession。单表写入暂不增加额外 Repository。

### 手动验收

从根目录运行 `pnpm dev:api`，在 [Swagger](http://127.0.0.1:8200/docs) 提交一次。

```json
{"name": "  依赖升级助手  ", "description": "查询 npm 版本并分析升级风险"}
```

预期 201、name 去掉首尾空白、revision 为 1，UUID 与创建时间由 PostgreSQL 生成。再分别尝试空白名称、传入 revision，预期 422 且无新增行。用开发库按返回 ID 查询即可确认提交，无需重启。

```sql
SELECT id, name, description, revision, created_at FROM public.agents WHERE id = '替换成接口返回的 UUID';
```

### 实测与复盘

学习者在 Swagger 提交有效请求得到 201，空白名称和非法 revision 均返回 422。助手通过应用 Engine 开启只读事务，确认连接 agent_studio 的角色是 studio_app，非超级用户，具备 agents 表的 SELECT、INSERT 权限，无 UPDATE、DELETE 权限。当前共一行，记录如下。

| 字段 | 实测值 |
| --- | --- |
| id | `718093b5-3492-474c-8420-79c6bc18a0d7` |
| name | 依赖升级助手 |
| description | 查询 npm 版本并分析升级风险 |
| revision | 1 |
| created_at | 2026-12-22T08:53:55.973036Z |

运行中的 OpenAPI 声明了 AgentCreate、201 AgentRead 和 422。创建事务内 flush 取回数据库默认值并校验响应，退出 session.begin() 时提交，随后返回结果。请求级依赖负责释放 Session。未重复发送 POST。

## 04.2 列表、分页与详情（待手写）

复用现有 router、service 和 schemas，不涉及表结构或权限变更。保留 GET 和 POST 共用的 /api/agents 前缀。

1. 详情 GET /api/agents/{agent_id}。Router 用 UUID 参数，Service 通过 session.get 查询主键并返回 AgentRead 或 None。Router 将 None 转换为 404，格式错误交给 FastAPI 返回 422。
2. 列表 GET /api/agents。约定 page 从 1 开始，page_size 默认 20，范围 1 至 100。AgentPage 包含 items、total、page、page_size，items 复用 AgentRead。
3. Service 先查 agents 总行数，再按 created_at DESC、id DESC 排序，跳过 (page - 1) × page_size 行，取 page_size 条。两条 SQL 顺序使用同一个 Session。时间相同由唯一主键决定顺序。若后续增加过滤，计数和列表应使用相同条件。
4. 在 [Swagger](http://127.0.0.1:8200/docs) 用现有记录手动验收。若仍只有一行，每页 1 条时第一页返回创建的 Agent，第二页 items 为空但 total 保持 1。page=0 或 page_size=101 返回 422。详情用上方 UUID 预期 200，全零 UUID 预期 404，非 UUID 字符串预期 422。

本步采用偏移分页便于 Studio 跳页。稳定排序让同一批数据有确定顺序，不能消除并发插入时跨页的数据偏移。
