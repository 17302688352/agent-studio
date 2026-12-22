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

## 04.2 列表、分页与详情（已验收）

复用现有 router、service 和 schemas，不涉及表结构或权限变更。保留 GET 和 POST 共用的 /api/agents 前缀。

1. 详情 GET /api/agents/{agent_id}。Router 用 UUID 参数，Service 通过 session.get 查询主键并返回 AgentRead 或 None。Router 将 None 转换为 404，格式错误交给 FastAPI 返回 422。
2. 列表 GET /api/agents。约定 page 从 1 开始，page_size 默认 20，范围 1 至 100。AgentPage 包含 items、total、page、page_size，items 复用 AgentRead。
3. Service 先查 agents 总行数，再按 created_at DESC、id DESC 排序，跳过 (page - 1) × page_size 行，取 page_size 条。两条 SQL 顺序使用同一个 Session。时间相同由唯一主键决定顺序。若后续增加过滤，计数和列表应使用相同条件。
4. 在 [Swagger](http://127.0.0.1:8200/docs) 用现有记录手动验收。若仍只有一行，每页 1 条时第一页返回创建的 Agent，第二页 items 为空但 total 保持 1。page=0 或 page_size=101 返回 422。详情用上方 UUID 预期 200，全零 UUID 预期 404，非 UUID 字符串预期 422。

本步采用偏移分页便于 Studio 跳页。稳定排序让同一批数据有确定顺序，不能消除并发插入时跨页的数据偏移。

### 04.2 真实 GET 验收

在 8200 上用 curl.exe 对 /api/agents 发起 8 次 GET，未插入数据。数据库只读查询确认共一条记录。排序依据来自代码审阅，现有一条数据无法演示时间相同的多行排序。

| 路径后缀 | HTTP | 观察结果 |
| --- | --- | --- |
| /718093b5-3492-474c-8420-79c6bc18a0d7 | 200 | 依赖升级助手，revision 为 1，字段与创建结果一致 |
| /00000000-0000-0000-0000-000000000000 | 404 | Agent 不存在 |
| /abc | 422 | path.agent_id |
| 无参数 | 200 | page=1，page_size=20，total=1 |
| ?page=1&page_size=1 | 200 | 一条记录，与详情一致 |
| ?page=2&page_size=1 | 200 | items 为空，total=1 |
| ?page=0 | 422 | query.page |
| ?page_size=101 | 422 | query.page_size |

## 04.3 更新、归档与乐观并发控制（已验收）

开始前开发库迁移版本为 e19119798ba8，studio_app 无 UPDATE 或 DELETE 权限。

### 迁移与授权

在 [Agent](../../apps/api/src/agent_studio/agents/models.py) 增加可空的带时区时间 archived_at，默认 NULL。旧记录继续有效。在 apps/api 下执行以下命令。检查生成文件只增加 archived_at，回退只删除该列。先在隔离库应用并检查，再升级开发库。

```powershell
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations revision --autogenerate -m "add agents archived_at"
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade head
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations check
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio upgrade head
docker compose --env-file ../../infra/.env -f ../../infra/compose.yaml exec -T db psql -X -v ON_ERROR_STOP=1 -U studio_admin -d agent_studio -c "GRANT UPDATE (name, description, revision, archived_at) ON TABLE public.agents TO studio_app"
```

这是应用角色的列级授权，不授予 DELETE 或修改主键、创建时间的权限。授权后可使用 has_column_privilege 核对。

### 业务实现

1. AgentRead 输出 archived_at。AgentUpdate 必须带 revision（正整数），只接收 name 和 description 两个可选变更。沿用创建时的字符串校验和额外字段限制。用 model_fields_set 区分省略与显式 null。未提供可更新字段、显式 name=null 或空白名称均返回 422。description=null 表示清空。AgentArchive 只接收 revision。
2. PATCH /api/agents/{agent_id} 更新指定字段。POST /api/agents/{agent_id}/archive 写入数据库当前时间。两者均返回 200 与更新后的 AgentRead。请求中的 revision 只用于 WHERE，数据库在同一条 UPDATE 中执行 revision + 1。
3. 事务内用 update(Agent).where(...).values(...).returning(Agent) 和 await session.scalar(stmt)。匹配条件同时包含主键、旧 revision 和 archived_at IS NULL。返回对象后转换响应。无匹配时才按主键查未归档记录，仍可见则版本冲突 409，不存在或已归档则 404。Service 抛业务异常，Router 映射 HTTP 状态。
4. 列表、总数和详情共同过滤已归档记录。不要在写操作之前先用同一个 Session 执行查询再另开 session.begin()。读取会自动开启事务。

### 手动验收

新建一条专用 Agent，保留现有依赖升级助手。用同一 revision 发两次不同的 PATCH，第一条 200 且 revision 从 1 到 2，第二条 409 且未覆盖内容。过期版本归档同样为 409。使用最新 revision 归档后版本升为 3，时间非空，详情返回 404，列表与 total 均排除该记录，数据库仍保留原行。顺序请求验证过期版本拒绝，真正的并发竞争另做一次针对性验证。

参考 [PostgreSQL READ COMMITTED 下的条件重检](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-READ-COMMITTED) 和 [SQLAlchemy ORM 更新与 RETURNING](https://docs.sqlalchemy.org/en/20/orm/queryguide/dml.html#using-returning-with-update-delete-and-custom-where-criteria)。

### 04.3 验收与面试复盘

两个库均已升级到 db993f03a039。studio_app 仅能更新 name、description、revision、archived_at，不能更新 id 或 created_at，也不能删除行。学习者完成 Swagger 正常更新、冲突和归档。

助手通过本机 8200 API 创建专用记录 `fc74499e-a86c-4aed-8aca-d478fd8cf7d8`。用独立连接短暂锁定这条记录，发出两个并发 HTTP 请求，观察 pg_stat_activity 和 pg_blocking_pids。两轮均确认两个不同的 PostgreSQL 后端同时等待锁，再释放实验锁。业务代码不需要加这把锁。

| 竞争 | HTTP 结果 | 数据库结果 |
| --- | --- | --- |
| 两个 PATCH 均携带 1 | 200、409 | revision 仅增加到 2，读回与赢家响应相同 |
| PATCH 与归档均携带 4 | PATCH 200，归档 409 | revision 到 5，本次由更新先成功 |

第二轮未覆盖归档先成功的时序。根据当前约定，归档先提交后，另一请求将因查不到活动记录而返回 404。两个时序都只允许一方写入。最后以版本 5 归档实验记录，版本为 6，数据库保留归档时间。随后详情、更新、再次归档均为 404，活动列表与实验前一致。

实测 1 和 100 字名称可保存，空白、null、101 字、空更新、非法额外字段与无效版本返回 422。省略 description 保留原值，显式 null 清空。初测发现 JSON true 和字符串 "1" 被转为整数，2147483648 导致 500。已统一使用 [ExpectedRevision](../../apps/api/src/agent_studio/agents/schemas.py)，两条写路由复验 true、"1"、1.0、2147483648 均为 422，最大合法整数在未知 UUID 上为 404。未新增测试文件。

**面试追问**　为什么两次请求都读到 revision=1 也不能覆盖彼此？UPDATE 把版本匹配和自增放在同一条语句中。READ COMMITTED 下，等待者会对先提交的新行版本重新检查 WHERE，旧值已无法匹配。失败后补查用来决定 404 或 409，写入安全由 UPDATE 本身保证。

## 04.4 模型配置、Prompt 与草稿（已验收）

首版每个 Agent 一份可编辑草稿，与基础信息共用 revision。沿用 [V1 规划](../../agent-studio-v1-plan.md)中的控制面边界。此步配置和保存，D05 使用草稿调试，D15 发布时冻结不可变版本。下方迁移命令为操作记录，已有迁移无需重复生成。

| 方法和路径 | 契约 |
| --- | --- |
| GET /api/models | 仅列出后端已配置的对话模型选项，当前从 ArkSettings.model_id 映射出一个稳定 key（ark-default）和显示名。不返回密钥、连接配置或 Embedding 模型 |
| GET /api/agents/{agent_id}/draft | 返回 agent_id、revision、draft。已有 Agent 尚未配置时返回 200 与 draft=null。不存在或已归档返回 404 |
| PUT /api/agents/{agent_id}/draft | 接收 revision 和完整 draft，成功返回保存后的草稿及新 revision。缺字段、未知模型或非法参数 422，过期 409，不存在或已归档 404 |

### 数据结构与迁移

在 agents 表新增可空的 draft_config JSONB。用 SQLAlchemy 的 `JSONB(none_as_null=True)`，已有行保持 SQL NULL。整份替换，避免依赖 ORM 对字典内部变更的跟踪。保持 AgentRead 和分页响应精简，单独的草稿接口提供系统提示词。模型 key 由服务端映射到真实配置，发布时需要保留实际模型标识。

在 apps/api 下执行。审阅 revision，父版本应为 db993f03a039，预期只增删 draft_config 列。隔离库检查通过后再升级开发库。

```powershell
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations revision --autogenerate -m "add agent draft config"
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade head
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations check
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio upgrade head
docker compose --env-file ../../infra/.env -f ../../infra/compose.yaml exec -T db psql -X -v ON_ERROR_STOP=1 -U studio_admin -d agent_studio -c "GRANT UPDATE (draft_config) ON TABLE public.agents TO studio_app"
```

### 手写接口

1. 用独立的模型路由注册 /api/models，避免继承 agents 前缀。维护一份模型映射供展示和保存时校验。仅使用公开选项，不接受浏览器提供的密钥、地址或任意模型 ID。
2. 在 agents/schemas.py 中定义 AgentDraft、AgentDraftSave、AgentDraftRead。写入模型逐层禁止额外字段，revision 复用 ExpectedRevision。system_prompt 去除首尾空白后非空，内部保留换行。首个可编辑生成参数 max_tokens 建议限制为 1 到 4096 的严格整数，这是本项目初始预算。
3. 在 service.py 中读取未归档记录，写入时用单条条件 UPDATE 更新 draft_config 并递增 revision，复用 _raise_write_error。只持久化 draft.model_dump(mode="json")，不要把外层 revision 存入 JSONB。响应显式把 Agent.id 和 Agent.draft_config 映射到 agent_id 和 draft。模型合法性检查在写入前完成。
4. 在 agents/router.py 下配置 GET 和 PUT /{agent_id}/draft，复用请求级 Session 和 404、409 错误映射。保存草稿无需调用方舟。

先 GET 读取实际 revision，再按示例发送，版本号替换为实测值。

```json
{
  "revision": 1,
  "draft": {
    "model_key": "ark-default",
    "system_prompt": "你是前端依赖升级助手。仅根据工具返回的版本和来源回答，缺少证据时说明缺口。",
    "max_tokens": 1024
  }
}
```

验收时核对首次草稿为空、保存后读回一致、旧 revision 不能覆盖、空白 Prompt 和未配置模型被拒绝。模型列表与草稿响应均不得包含凭据。

### 实际结果与取舍

- 开发库与迁移库均为 `fedf19c9412e`，`draft_config` 允许 SQL NULL。应用账号可以更新该列，无权更新 id 或删除 Agent。
- 学习者已在 Swagger 保存、读回并触发旧版本 409。复核开发库中的“依赖升级助手”，草稿与 GET 一致，revision 为 2，模型为 ark-default，max_tokens 为 1024。模型列表只暴露 key 和 name。
- 18 组非法请求均返回 422，覆盖空白文本、缺字段、多余字段、未知模型、整数越界和错误类型。用不存在的 UUID 验证 max_tokens 为 1 和 4096 时均通过参数校验并返回 404，未写入现有草稿。归档资源的读取与保存均为 404。
- 复核时将草稿 Schema 归回 agents。models 负责模型选项，agents 负责选择和保存。未知模型的 422 统一为字段错误数组，前端根据 `body.draft.model_key` 定位错误。为 404 和 409 声明响应类型，便于生成前端契约。

**面试追问** 为什么基本信息和草稿共用 revision？当前把 Agent 视为一次编辑的整体。数据库在同一条 UPDATE 中判断版本、替换草稿并递增版本，防止旧页面覆盖新值。代价是另一个页面只改名称也会导致保存冲突。客户端应保留本地输入，取回新版本再决定如何合并。
