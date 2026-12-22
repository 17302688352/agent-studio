# D03 · PostgreSQL 与数据库工程

目标是让 D04 的 Agent 管理接口拥有可迁移、可回滚、可持久化的数据层。

| 步骤 | 动手内容 | 验收 |
| --- | --- | --- |
| 03.1 PostgreSQL 与 pgvector | Compose 启动单独的开发库，认识实例、数据库、角色、数据卷与扩展 | 确认库名、登录角色、版本和向量计算结果 |
| 03.2 SQLAlchemy Async | 配置数据库连接、异步驱动、Engine 与 Session 工厂 | 在 Python 中执行首次查询，解释连接池与会话的区别 |
| 03.3 ORM 与 Alembic | 设计首张 Agent 表，生成并审阅迁移 | 在隔离库从空库升级、回退、再次升级 |
| 03.4 事务与持久化 | 在同一事务写入两条记录，让第二条触发约束错误 | 失败时第一条也回滚；成功提交后重启数据库仍能查询 |

## 03.1 本地开发库

学习者已启动 Docker Desktop 并完成 [Compose 配置](../../infra/compose.yaml)。本机 Docker Compose v5.1.0，宿主机端口为 127.0.0.1:55433。

### 手写配置

项目根目录下已有本机开发用的 `infra/.env`，仅包含随机生成的数据库口令，已确认被 Git 忽略。仓库只提交 [infra/.env.example](../../infra/.env.example) 中的空变量名。所有命令在项目根目录运行。

创建 `infra/compose.yaml`，按下表手写。选择 [pgvector 的 pg17 镜像](https://github.com/pgvector/pgvector#docker) 以便直接启用扩展，遵循 [Postgres 17 数据目录约定](https://hub.docker.com/_/postgres)。

| Compose 配置 | 本次取值及原因 |
| --- | --- |
| 顶层 name | `agent-studio`，隔离不同项目的卷和网络 |
| services 下的服务名 | `db`，后续同一网络内的 API 容器使用 db:5432 |
| image | `pgvector/pgvector:pg17` |
| environment | `POSTGRES_DB` 为 `agent_studio`，`POSTGRES_USER` 为 `studio_admin`，`POSTGRES_PASSWORD` 引用 `${POSTGRES_PASSWORD:?POSTGRES_PASSWORD required}` |
| ports | `"127.0.0.1:55433:5432"`，开发机 Python 使用 127.0.0.1:55433 |
| volumes | 服务挂载 `pgdata:/var/lib/postgresql/data`，顶层 volumes 声明 `pgdata:` |
| healthcheck | 通过 `pg_isready -h 127.0.0.1 -U studio_admin -d agent_studio` 检查是否接受连接，间隔 3 秒、单次超时 3 秒、重试 15 次 |

`studio_admin` 只用于本地初始化。后续 API 使用权限受限的业务角色。初始化变量只在空数据目录首次启动时生效。修改 .env 不会为已有数据库重设密码。

### 手动验收

```powershell
docker version --format '{{.Server.Version}}'
docker compose --env-file infra/.env -f infra/compose.yaml config --quiet
docker compose --env-file infra/.env -f infra/compose.yaml up -d --wait db
docker compose --env-file infra/.env -f infra/compose.yaml ps
docker compose --env-file infra/.env -f infra/compose.yaml exec db psql -U studio_admin -d agent_studio
```

进入 psql 后执行以下命令。扩展随镜像安装，仍要在目标库中启用。

```sql
SELECT current_database(), current_user, version();
CREATE EXTENSION IF NOT EXISTS vector;
SELECT extversion FROM pg_extension WHERE extname = 'vector';
SELECT 1 - ('[1,0]'::vector <=> '[1,1]'::vector) AS cosine_similarity;
\q
```

最后一个结果应约为 0.7071。这个二维例子便于手算，和 D02 Python 的余弦计算含义相同。健康检查只确认能接受连接，实际 SQL 用于确认连对库、扩展可用。

### 03.1 实测

- Compose 配置校验通过，`agent-studio-db-1` 为 healthy，端口仅映射到本机 127.0.0.1:55433。命名卷 `agent-studio_pgdata` 已挂载到数据目录。持久化重启实验留到 03.4。
- 容器内 psql 查到 agent_studio、studio_admin、PostgreSQL 17.12、vector 1.0.0。SQL 余弦相似度为 0.7071067811865475，与学习者结果一致。
- 从宿主机用 uv 临时加载 asyncpg 0.32.0，经 55433 连接，执行只读事务，确认库名、角色和 vector_dims 返回 2，并关闭连接。未改项目依赖，未创建表。

## 03.2 SQLAlchemy Async（已验收）

在 apps/api 下用 `uv add "sqlalchemy[asyncio]>=2.0,<2.1" asyncpg` 声明依赖。首次只读连通实验使用本地初始化账号，后续应用使用受限角色。用 uv 注入本地密码，避免把数据库密码重复写入方舟配置文件。

1. 在 `src/agent_studio/database.py` 定义 `build_engine() -> AsyncEngine`。通过 [URL.create](https://docs.sqlalchemy.org/en/20/core/engines.html#sqlalchemy.engine.URL.create) 构造 postgresql+asyncpg 地址，读取 `os.environ["POSTGRES_PASSWORD"]`，调用 create_async_engine。另写一个接收 engine 的工厂函数，返回 async_sessionmaker。
2. 在 [check_db.py](../../apps/api/scripts/check_db.py) 创建一个 engine 与会话工厂。用 `async with` 管理一个会话，通过 `await session.execute(text(...))` 执行单条查询。用 `result.one()` 提取恰好一行并按列顺序解包。会话退出后，在脚本的 finally 中执行 `await engine.dispose()`。
3. 运行 `uv run --locked --env-file ../../infra/.env python -m scripts.check_db`。实测返回 agent_studio、studio_admin、PostgreSQL 17.12。扩展与余弦计算已在 03.1 验收。

进程内共享 Engine 和会话工厂，每个独立并发任务单独创建 AsyncSession。短脚本退出释放连接池，长期运行的 API 在应用关闭时释放。参见 [SQLAlchemy 异步会话](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)。

### 为什么只查数据也出现 ROLLBACK

对现有脚本挂载临时 SQLAlchemy 事件监听，观察到 `connect → checkout → begin → SELECT → rollback → checkin → close → engine_disposed`。未修改脚本，未执行写操作。

第一次 execute 按需取得连接并自动开始事务。日志中的 BEGIN (implicit) 是 SQLAlchemy 对事务开始的标记。result.one() 取出结果，事务仍然存在。退出 session 上下文时，未提交的事务被回滚，连接归还池中。这次只有 SELECT，没有丢失写入。脚本最后调用 dispose，池中空闲物理连接随之关闭。

面试追问：如果查完 Agent 配置要等待模型生成 30 秒，是否还要占用连接？通常先取出必要数据，结束数据库事务并归还连接，再调用模型。保存运行结果时开启新的短事务，避免连接池被慢请求耗尽。

## 03.3 ORM 与 Alembic（已验收）

目标是为 D04 准备第一张 agents 表。SQLAlchemy 模型描述目标结构，Alembic 比较元数据与目标库，生成需要人工审阅的变更脚本。此步不用 create_all。

1. 在 [database.py](../../apps/api/src/agent_studio/database.py) 抽取 `build_database_url(database: str) -> URL`。原 build_engine 传入 agent_studio，迁移命令显式指定目标库。同文件新增继承 DeclarativeBase 的 Base。
2. 创建 `src/agent_studio/agents/__init__.py` 和 `agents/models.py`。手写 Agent 的 id、name、description、revision、created_at。模型使用 `Mapped` 和 `mapped_column`，服务端默认值写入数据库结构。revision 是业务并发版本，与 Alembic 迁移编号独立。
3. 在 apps/api 运行 `uv add alembic` 和 `uv run --locked alembic init -t async migrations`。按 [Alembic 异步模板](https://alembic.sqlalchemy.org/en/latest/cookbook.html#using-asyncio-with-alembic) 配置 migrations/env.py，导入 Agent，让 `Base.metadata` 包含 agents。用 `context.get_x_argument(as_dictionary=True)["db"]` 读取目标库，离线与在线共用 URL 对象，不在 alembic.ini 保存口令。
4. 在空的 agent_studio_migrations 库生成并[审阅迁移](https://alembic.sqlalchemy.org/en/latest/autogenerate.html)。确认 upgrade 只创建 agents、downgrade 只移除本次表。隔离库执行升级、回退一版、再次升级并检查结构一致，再向开发库应用升级。回退演练仅限隔离库。

学习者完成了 URL 抽取、Base、[Agent 模型](../../apps/api/src/agent_studio/agents/models.py) 和 Alembic 异步模板初始化。首次迁移前，隔离库 `agent_studio_migrations` 的 public 下有 0 张表。使用 Alembic 的 produce_migrations 在只读事务中预览，升级仅含 create_table('agents')，回退仅含 drop_table('agents')，五列中只有 description 可空。

### 连接模型与迁移脚本

- [env.py](../../apps/api/migrations/env.py) 需要在读取 Base.metadata 前导入 Agent。执行 Python 类定义时，SQLAlchemy 将表注册到同一份 metadata。Alembic 不会自动遍历业务目录。
- 通过 [get_x_argument](https://alembic.sqlalchemy.org/en/latest/api/runtime.html#alembic.runtime.environment.EnvironmentContext.get_x_argument) 读取命令行指定的库名。缺少 db 时停止，避免默认连接开发库。把 build_database_url 的结果同时用于 offline 的 context.configure 与 online 的 create_async_engine。迁移引擎使用 NullPool，连接内保留 run_sync(do_run_migrations)，在 finally 中释放引擎。
- 不再从 alembic.ini 读取占位地址。口令由 uv 加载，禁止把真实地址和密码直接写入仓库。

### 生成首个迁移

从 apps/api 运行。隔离库已创建，无需再执行 createdb。每次结构变更只生成一次 revision。

```powershell
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations revision --autogenerate -m "create agents"
```

模型导入后先看生成文件，确认表名、列、可空性、默认值、主键和反向操作。若文件为空，优先检查模型是否注册到 Base.metadata 以及命令是否连接目标库。

### 在隔离库中手动验收

确认生成文件只建删本次的 agents 表后，逐条运行，任一步报错就停止。回退会删除该表和表内数据，仅在本次空白实验库演练。

```powershell
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade head
docker compose --env-file ../../infra/.env -f ../../infra/compose.yaml exec -T db psql -U studio_admin -d agent_studio_migrations -c "\d public.agents"
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations downgrade -1
docker compose --env-file ../../infra/.env -f ../../infra/compose.yaml exec -T db psql -U studio_admin -d agent_studio_migrations -c "SELECT current_database(), to_regclass('public.agents') IS NULL AS agents_removed"
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade head
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio_migrations check
```

预期首次升级后有五列，回退后 agents_removed 为 t，再升级后 check 无待生成的变更。通过后开发库只应用同一份升级。

```powershell
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio upgrade head
uv run --locked --env-file ../../infra/.env alembic -x db=agent_studio current
```

### 03.3 验收记录

学习者在隔离库完成升级、回退与再次升级，向开发库应用同一份[初始迁移](../../apps/api/migrations/versions/e19119798ba8_create_agents.py)。助手核对 env.py 和迁移文件，并在两个库的只读事务中查询 alembic_version、information_schema.columns、pg_constraint。两库版本均为 `e19119798ba8`，agents 均为空。主键是 id，只有 description 可空，id、revision、created_at 分别由 gen_random_uuid()、1、now() 提供默认值。没有重复回退。

## 03.4 事务与持久化（已验收）

在 apps/api 下新建 `scripts/agent_transactions.py`。复用 check_db.py 的工厂和引擎释放逻辑，显式使用 `build_engine("agent_studio_migrations")`。此次只在隔离库写入学习数据。两个库的默认隔离级别均为 READ COMMITTED。

1. 新增 A 并 flush，保存生成的 UUID。保持写事务打开，用另一个 Session 按 ID 查询 A，预期不可见。提交写事务，再用新 Session 查询，预期可见。
2. 换一个写 Session，新增 B 并 flush，保存 B 的 UUID。随后显式指定 A 的 UUID 插入另一条记录，触发主键冲突。捕获 IntegrityError，执行 rollback，核对 SQLSTATE 为 23505。失败前不要提交 B。
3. 用独立 Session 按 ID 复查，A 应存在、B 应不存在。这样既能证明已提交事务保留，也能证明一次失败撤销了同事务内已经发出的 INSERT。
4. 保存这次的两个 ID。重启 db 后用 psql 直接查询相同 ID，预期仍然只有 A。不要重新执行写入脚本来验证持久化。重启会短暂中断该实例两个数据库的连接。

```powershell
uv run --locked --env-file ../../infra/.env python -m scripts.agent_transactions
docker compose --env-file ../../infra/.env -f ../../infra/compose.yaml restart db
docker compose --env-file ../../infra/.env -f ../../infra/compose.yaml up -d --wait db
docker compose --env-file ../../infra/.env -f ../../infra/compose.yaml exec db psql -U studio_admin -d agent_studio_migrations
```

将下面两个占位值替换为脚本保存的实际 UUID。

```sql
SELECT id, name, revision, created_at FROM agents WHERE id IN ('A_UUID', 'B_UUID');
```

Alembic downgrade 回退数据库结构，Session.rollback() 撤销本事务尚未提交的操作。flush 可以让 INSERT 到达数据库并取得服务器默认值，提交前仍可回滚。

### 实测与复盘

学习者运行[事务脚本](../../apps/api/scripts/agent_transactions.py)并重启数据库，确认提交前后可见性、重复主键回滚与重启持久化。助手只读核对两库。隔离库中 A 有 6 个不同 UUID，B、C 各 0 条。最后一条 A 创建于 2026-12-22 08:29:52 UTC，PostgreSQL 启动于 08:30:45 UTC，全部 6 条均早于本次启动。开发库仍为空。name 未设唯一约束，每次成功执行脚本都会新增一条 A。

- **flush 后拿到 UUID，为什么读会话仍查不到？** INSERT 已执行，ID 由数据库返回。READ COMMITTED 下，另一个事务的普通 SELECT 只能看到语句开始前已经提交的其他事务变更。
- **为什么 B 也消失了？** B 和 C 同属一个未提交事务。C 主键冲突时 flush 失败，数据库事务回滚，显式 rollback 让 Session 结束失败状态。已提交的 A 属于独立事务。
- **重启证明了什么？** 数据库提交提供持久性保证，命名卷保存数据目录。这次验证了同一实例重启后记录仍在。没有删除卷或重建容器，也未验证灾难恢复。

复核后将实验二的异常捕获缩小到 C 的 flush，限于预期的 23505，并明确 B 尚未提交。改后通过 Python 语法检查，未重跑写入或重启。
