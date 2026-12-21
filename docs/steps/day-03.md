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

## 03.2 SQLAlchemy Async（待手写）

在 apps/api 下用 `uv add "sqlalchemy[asyncio]>=2.0,<2.1" asyncpg` 声明依赖。首次只读连通实验使用本地初始化账号，后续应用使用受限角色。用 uv 注入本地密码，避免把数据库密码重复写入方舟配置文件。

1. 在 `src/agent_studio/database.py` 定义 `build_engine() -> AsyncEngine`。通过 [URL.create](https://docs.sqlalchemy.org/en/20/core/engines.html#sqlalchemy.engine.URL.create) 构造 postgresql+asyncpg 地址，读取 `os.environ["POSTGRES_PASSWORD"]`，调用 create_async_engine。另写一个接收 engine 的工厂函数，返回 async_sessionmaker。
2. 在 `scripts/check_db.py` 创建一个 engine 与会话工厂。用 `async with` 管理一个会话，通过 `await session.execute(text(...))` 执行单条查询。用 `result.mappings().one()` 提取一行。会话退出后，在脚本的 finally 中执行 `await engine.dispose()`。
3. 运行 `uv run --locked --env-file ../../infra/.env python -m scripts.check_db`。核对库名、角色、扩展版本、余弦值。避免打印口令或完整连接串。

进程内共享 Engine 和会话工厂，每个独立并发任务单独创建 AsyncSession。短脚本退出释放连接池，长期运行的 API 在应用关闭时释放。参见 [SQLAlchemy 异步会话](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)。
