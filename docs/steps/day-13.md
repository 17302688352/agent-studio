# D13 · 从原始文档到可检索的知识库

[实战计划](../../agent-studio-v1-plan.md) · [进度](../progress.md) · [D12 评测基线](day-12.md#split)

**13.1 已验收，待确认。** 预算 6～8 小时。D13 先验证入库与检索基础，D14 再把检索结果交给 Agent。

| 步骤 | 交付与验收 | 预计 |
| --- | --- | --- |
| 13.1 建模 | 索引版本、文档原文与向量片段，双库迁移、列权限和并发验收 | 1 h |
| 13.2 清洗与切分 | 仅从 12.1 语料清单取原文。保留代码、标题路径与真实行号，对比定长、标题切分和重叠 | 1～1.5 h |
| 13.3 向量入库 | 真实批量嵌入，失败不发布半成品。相同输入跳过，更新与移除建新版本，复用未变化向量 | 1.5～2 h |
| 13.4 管理与调试 | 在 Studio 管理知识库、导入和移除文档、查看片段及引用，调试关键词和向量搜索，生成接口契约 | 1.5～2 h |
| 13.5 对照验收 | 固定开发题，对比两种切分、关键词与向量、精确与近似搜索。记录计划、延迟、成本和失败样本，小数据如实报告 | 1～1.5 h |

## 13.1 · 让检索结果能回到当时的原文

同一个知识库可以同时保存定长和标题两版切分结果。查询先选定一个索引版本，再取该版的文档与片段。

[SQLAlchemy 模型](../../apps/api/src/agent_studio/knowledge/models.py) · [Alembic 迁移](../../apps/api/migrations/versions/7e77a5bbe47b_create_knowledge_snapshots.py)

| 表 | 一行的含义 | 关键约束 |
| --- | --- | --- |
| knowledge_bases | Studio 管理的一套知识库 | 身份固定，可编辑名称、描述和删除时间 |
| knowledge_indexes | 这套库的一次完整构建，保存版本号、切分策略、窗口、重叠、向量模型与维度 | 同库 revision 唯一且为正，0 ≤ overlap < size |
| knowledge_documents | 这个版本的一份原文，含来源键、标题、固定链接、适用版本、来源更新时间、内容摘要与行数 | 同一索引内 source_key 唯一，PostgreSQL 核对 UTF-8 原文摘要及 LF、CRLF、CR 行数 |
| knowledge_chunks | 文档内一段能用于检索的文字及其向量 | 文档内序号唯一，从 0 起。标题路径、原文多段行号、维度和非零向量随片段保存 |

### 沿一次真实写入理解执行顺序

1. 验收选用 Vite 7.0.0 迁移指南。取原文第 3、5 行作为样例片段，先从方舟拿到 1024 维向量。外部网络等待放在写事务之外，避免连接池和行锁等待模型。
2. 应用账号在事务内创建临时知识库，再用返回的 ID 创建索引。这里的 revision 标识整个知识库的一次构建。Vite 的 7.0.0 是文档适用版本，D12 锁定版本用于固定评测对照，两者都不随切分变化。
3. 按清单写入 9 份原文。相同来源键允许出现在不同索引。类似同一份前端源码用不同构建配置输出两个独立目录。历史引用通过 chunk_id → document_id 找回当时的正文、来源和行号。
4. 写入样例片段。复合外键分别核对 (index_id, document_id, line_count) 和 (index_id, dimensions)。即使两个 ID 各自都存在，也不能把 A 版文档挂到 B 版索引。源行范围从 1 开始，数据库使用左闭右开区间。第 3、5 行保存为 [3,4) 和 [5,6)，清洗跳过的第 4 行不计入覆盖。
5. 按 index_id 限定范围并计算余弦距离。向量列允许多个维度共存，每个索引限定一种维度。模型即使同维也可能处在不同空间，检索时应根据索引配置选择查询模型。13.1 仅有普通 B-tree 索引和约束，向量近似索引在 13.5 结合实测选择。
6. 本步读回后回滚。13.3 将在完整构建准备好后一次提交。当前表允许应用新增下级记录，尚未实现封版流程。正式入库服务要确保只向本次新索引写入，并在写事务内检查并发版本、处理重复请求。唯一约束本身不能判断两次不同 revision 的输入是否一致。

### 取舍与边界

- 完整快照让旧引用直接指向当时的数据，代价是不同版本可能重复存储原文和片段。后续增量构建优先复用相同内容和配置的向量，避免重复付费。文档移除由新版本排除该来源实现。
- 当前开发角色 studio_app 只能读取及按列新增四表数据，另可更新知识库的 name、description、deleted_at。无历史表 UPDATE、DELETE 或自行指定主键权限。建表和扩展由 studio_admin 负责。迁移只在角色已存在时授权，新环境先建角色。
- 更新索引策略无需覆盖旧行。当前 UUID、复合外键和权限能防止误写已有行，无法验证向量确实由声明的模型生成。模型调用结果与索引配置的核对属于入库程序。

### 真实验收记录

仓库根目录执行。隔离库回退只在确认没有知识库数据时执行，开发库只升级。迁移回退保留共享的 vector 扩展，有知识库时拒绝直接降级。

```powershell
uv run --directory apps/api --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade head
uv run --directory apps/api --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations downgrade -1
uv run --directory apps/api --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade head
uv run --directory apps/api --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations check
uv run --directory apps/api --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio upgrade head
uv run --directory apps/api --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio check
```

- PostgreSQL 17.12，服务端 vector 1.0.0，Python pgvector 0.5.1。隔离库原先没有扩展，升级时自动安装。开发库保留已有扩展。两库从 5857a002373b 升到 7e77a5bbe47b，Alembic check 均未发现结构差异。
- 本地一次性 SQLAlchemy 探针用 studio_app 在两库分别插入 9 份完整原文和另一索引的同来源文档。方舟 doubao-embedding-vision-251215 一次请求，77 Token，两个库复用同一向量。1024 维读回成功，自身余弦距离 0.0。另用三维数值检查通用向量列。
- 每库 17 项预期失败用保存点隔离。重复版本、来源和序号返回 23505，错误窗口、伪造原文摘要或行数、零向量、错误长度、空或越界行号返回 23514，错配索引、维度或行数返回 23503。改索引、改原文、删除片段、物理删除知识库均返回 42501。
- 隔离库两个独立写连接竞争相同版本号，第三连接看不到未提交记录，pg_blocking_pids 确认发生等待。首个事务提交后第二个得到 23505，最终可见一条。回滚写入探针并按临时 UUID 清理并发记录，未保留示例数据。
- 开发 API 热重载出现 WinError 87，确认无活动 Turn 后重启 pnpm dev:api。8200/health、5176/health 和 5176/api/agents 均返回 200。没有调整重载机制。此步不改变 HTTP 接口，尚无正式入库、检索或页面结果。
