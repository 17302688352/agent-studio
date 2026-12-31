# D13 · 从原始文档到可检索的知识库

[实战计划](../../agent-studio-v1-plan.md) · [进度](../progress.md) · [D12 评测基线](day-12.md#split)

**13.2 已确认，[13.3](#ingest) 已验收，待确认。** 预算 6～8 小时。D13 先验证入库与检索基础，D14 再把检索结果交给 Agent。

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

<a id="chunking"></a>

## 13.2 · Markdown 清洗、切分与原文定位

**本步目标**　用最少的重复内容把结论和成立条件留在一起。切分质量先看原文证据是否保住，再用同一种关键词检索观察排名。暂以标题切分、500 字符、0 重叠作为 Vite 的首轮候选，进入 13.3 后继续测真实向量。

### 一份文档如何变成片段

1. [清洗器](../../apps/api/src/agent_studio/knowledge/markdown.py)先记录原始行号，再去文首 YAML、独立图片、HTML 注释、VitePress 控制符等。保留链接文字、标题层级、列表和代码块内的原始缩进与空行。支持本轮技术文档常用的 Markdown 子集，未做完整 Markdown 渲染。原始内容仍按 13.1 规则保存。
2. 每一行记录清洗后的字符起止、原始行号和标题路径。片段的 start/end 属于清洗后全文，采用左闭右开坐标。source_lines 属于原文，从 1 开始，同样左闭右开。对接数据库时可将每对边界转成 SQLAlchemy Range。空行与过滤的行不进入来源。不应把清洗后字符坐标直接当作原始 Markdown 的字符偏移。
3. [切分器](../../apps/api/src/agent_studio/knowledge/chunking.py)接受同一份清洗结果。fixed 每次前进 size − overlap 个字符。heading 维护标题层级，连续标题与其后首段一起处理，跨章节重置窗口。优先保留整行和放得下的围栏代码块，超长块逐行切，单行超长时尽量找词间空格，再按字符兜底。重叠是上限，必要时缩小以容纳新内容。
4. 每块生成从 0 开始的序号、标题路径、正文、原文行范围和清洗后字符坐标。定长块跨章节时只保留共同标题。长行被截断时两个片段都能引用该行，判分还要用字符坐标检查是否覆盖整行。当前表只存行范围，后续离线精确评测需要用相同切分实现和原文重建坐标，或另存字符边界。
5. [排名诊断](../../apps/api/scripts/vite_chunks.py)校验 D12 版本锁，仅用 26 道有答案的开发题。对照原文检查 41 处备选证据的非空行是否仍在，按 33 条结论计数。只从题面和片段正文抽取英文技术词和数字，用 BM25 排序。分组、版本和答案均不参与排名。未请求方舟，也未向数据库写入片段。

### 实测与选择

9 份原文共 1,623 行，清洗后 960 条非空行、81,406 个 Python Unicode 字符。开发题证据在清洗后从首行到末行的跨度，中位数 173，P90 为 300，最长 406。单位均为字符，不能直接换算成模型 Token。每道题可能有多条结论，每条结论任选一份完整备选证据。

| 策略 | 上限 | 重叠 | 块数 | 总字符 | 重复增量 | 全库可单块支持 | BM25 前五可单块支持 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 定长 | 250 | 0 | 330 | 81406 | 0% | 10/33 | 8/33 |
| 标题 | 250 | 0 | 430 | 81080 | 0% | 23/33 | 16/33 |
| 定长 | 250 | 25 | 365 | 90306 | 10.9% | 16/33 | 12/33 |
| 标题 | 250 | 25 | 448 | 87779 | 8.0% | 23/33 | 16/33 |
| 定长 | 500 | 0 | 167 | 81406 | 0% | 22/33 | 18/33 |
| 标题 | 500 | 0 | 242 | 81181 | 0% | 33/33 | 27/33 |
| 定长 | 500 | 50 | 186 | 90256 | 10.9% | 24/33 | 19/33 |
| 标题 | 500 | 50 | 249 | 86296 | 6.2% | 33/33 | 26/33 |
| 定长 | 500 | 100 | 205 | 101006 | 24.1% | 28/33 | 24/33 |
| 标题 | 500 | 100 | 256 | 91909 | 13.1% | 33/33 | 25/33 |
| 定长 | 800 | 0 | 105 | 81406 | 0% | 25/33 | 22/33 |
| 标题 | 800 | 0 | 183 | 81232 | 0% | 33/33 | 26/33 |
| 定长 | 800 | 80 | 117 | 90046 | 10.6% | 27/33 | 23/33 |
| 标题 | 800 | 80 | 185 | 84515 | 4.0% | 33/33 | 26/33 |

重复增量为额外重复字符数除以去掉窗口重叠后的字符数。标题切分在章节和行边界省略分隔换行，零重叠时总字符也会略不同。前五列出的分数是全体结论中有多少条能由前五的任意单块完整支持。D12 正式 Recall@K 按题平均并允许拼合证据，两者不可直接比较。当前方法对中文语义和跨语言同义词无感，也未做版本过滤。

- **证据断裂**　Vite 7 构建配置第 281～286 行，500/0 定长的第 23、24 号块都触及 286 行，但各持有一部分。标题策略第 38 号块集中保留了 223 字符，包括配置名、阈值和判断口径。关键词仍未命中这道题，说明后续还需要改善查询与召回。
- **排名变化**　对比 build.target 的开发题 target-upgrade，标题 500/0 的两条结论首次完整命中分别排第 5、1。改为 500/50，前五多了一个 Vite 7 公告片段，Vite 6 的依据排到第 6。重叠会同时影响分块、词频统计和排名，不能仅凭相似的候选判断原因。
- **选型**　固定重叠 0 先看窗口，再固定大小调重叠。窗口过小会截断条件，过大时无关内容可能稀释相关性。固定窗口在长文中的重复增量近似 overlap / (size − overlap)。标题 800/0 少 59 块，前五只少 1 条，保留为成本对照。13.5 再按同一开发题和上下文预算比较召回率、MRR、Token 与延迟。

### 根目录复现

```powershell
uv run --directory apps/api --locked python -m scripts.vite_chunks
uv run --directory apps/api --locked python -m scripts.vite_chunks --doc vite-7-build --line 286 --strategy fixed --size 500 --overlap 0
uv run --directory apps/api --locked python -m scripts.vite_chunks --doc vite-7-build --line 286 --strategy heading --size 500 --overlap 0
uv run --directory apps/api --locked python -m scripts.vite_chunks --strategy heading --question target-upgrade
```

实测 9 份原文 × 14 种配置共 126 次文档切分，检查长度上限、序号、全文非空内容无遗漏、行号对应、重叠上限、围栏代码保留。另用内存样本核对 CRLF、BOM、中文长行、嵌套标题、注释、空文档和非法参数。Ruff 检查通过。热重载后 8200 超时，无活动 Turn 时重启开发 API，8200/health、5176/health 与 5176/api/agents 均恢复 200。

<a id="ingest"></a>

## 13.3 · 批量 Embedding、增量变更和原子入库

**结论**　开发库已保留「Vite 依赖升级」r1。242 个带引用的片段只有 183 种向量输入。保留每个片段的来源，只计算一次相同输入。13.4 的 Studio 与 API 可以直接使用这套数据。

[业务服务](../../apps/api/src/agent_studio/knowledge/ingest.py) · [方舟调度](../../apps/api/src/agent_studio/knowledge/embedding.py) · [迁移](../../apps/api/migrations/versions/3fd463315abb_knowledge_snapshot_and_embedding_keys.py) · [导入入口](../../apps/api/scripts/vite_import.py)

### 从一次请求看执行顺序

1. 示例入口仅按 12.1 清单读取已验摘要的 9 份原文，不读取问题、答案或留出集。单独用短事务和事务级 advisory lock 初始化示例库。新建只插入 name、description，避免 ORM 默认插入 deleted_at 触发列权限错误。示例库与索引的生命周期独立，首次构建失败时可留下空库并重试。
2. 业务入口 `KnowledgeIngestor.apply(base_id, expected_revision=..., upserts=..., remove=..., config=...)` 接收变更集。按稳定的 source_key 新增或替换，remove 明确删除来源，未提到的文档保持不动。拒绝同一键既上传又移除。删除最后一份文档会提交一个空索引，读端始终按最新 revision 选取，不能因无结果回退到旧索引。
3. 同一服务实例内用每库一把 asyncio.Lock 合并重复工作的时间窗口。短读会话取当前 revision 与对应原文后关闭。在事务外合并并按来源键排序，清洗、切分、计算两级摘要，文档到达顺序不影响结果。
4. `snapshot_digest` 包含切分配置、模型、维度、来源元数据、正文摘要、片段输入键、标题路径和原文行范围。目标与最新版本相同，最终锁内复核后直接返回该版本，重放时即使调用方仍带旧修订号也可安全返回。目标不同且旧 revision 过期则停止。只和最新版比较，否则恢复到历史内容时会错误跳过本次状态变化。
5. `embedding_key` 按端点与实际请求体计算，包括模型、指令、维度和片段正文，不含凭据、文档 ID 或行号。标题路径单独存储，只有实际放入模型输入的文字才影响向量。批内先按键去重。再按 512 个键一批，在同库、同模型、同维度的历史索引查可复用向量，旧行没有键时跳过。恢复已删除的内容也能命中历史。同一键可对应多个片段，查询仍需按 index_id 隔离，不能跨版本混搜。
6. 关闭读会话后向方舟发送缺失的输入。沿用 D02 的 multimodal 请求格式，每次发送一段独立文本，批量调度由应用完成。固定数量的 TaskGroup 工作者共享迭代器。并发许可限制同时在途的请求数，单调时钟控制发送间隔。默认 4 个许可、至少 0.2 秒启动间隔，首次请求与重试共享限制。并发批次应复用同一 ArkEmbedder 和 AsyncClient，客户端由外层关闭。
7. HTTP 408、429、5xx、网络故障和超时最多重试两次，退避 0.5、1 秒，等待时释放并发名额。429 读取整数秒 Retry-After 并设置实例冷却；超过配置时限则当前请求不再重试。401、403、其他非暂时性错误、错误维度与零向量快速失败。按输入键收集结果，乱序完成不影响来源。失败时 TaskGroup 取消并等待其他工作者，外部取消继续向上传播。
8. 所有向量就绪后，独立写事务先锁知识库行，再用单独的 SELECT 读取最新 revision。等待期间若已有同目标版本，则复用；若是其他更新，则报告 RevisionConflict。只为新版本插入索引、文档与片段。每 100 片一批写入，全部共用一个事务。flush 取得主键，事务退出成功才提交。任何写入错误都回滚完整版本。

### 验收与复现

从仓库根目录执行。需要双库先在 13.1 的版本上，隔离库执行 upgrade、downgrade -1、upgrade 和 check。开发库仅执行 upgrade 和 check。两库当前均为 3fd463315abb，无模型漂移。迁移新增两列及向量键索引，studio_app 获得相应列的 INSERT 权限，未放开历史记录的更新或删除。

```powershell
uv run --directory apps/api --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio upgrade head
uv run --directory apps/api --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio check
uv run --directory apps/api --locked python -m scripts.vite_import
```

重复运行最后一条会按清单合并原文。开发库基线未变化时无模型请求，有变更时会使用已配置的方舟额度。不要用它覆盖自己编辑过的同来源材料。初始基线使用 heading 500/0、doubao-embedding-vision-251215、1024 维。

| 真实环境场景 | 结果 |
| --- | --- |
| 首次导入开发库 | 38.55 秒，9 文档 242 片段，183 次请求无重试，峰值在途 3，22,249 Token |
| 重新运行入口 | 同一个 r1 和索引 UUID，0.15 秒，0 请求 |
| 读回验证 | 逐片核对内容、标题、行号、键、向量长度及同键向量一致性。以 Vite 7 迁移首片查余弦距离，首条为自身 0.0 |
| 隔离库增量 | 两文档首次 2 请求 166 Token，重排后重导 0 次，改一份 1 次 194 Token，删除、恢复均 0 次，旧版原文可读 |
| 同库三路并发 | 两份样例文档共 2 请求 166 Token，只建一版。两个独立服务同时发布不同元数据时确认两个锁等待，一个成功，一个版本冲突 |
| 失败与清理 | SQL 写入故障回滚，旧版保留。删除最后一份后重复操作不增版。临时库四表均归零。开发库最终为 1 库、1 版、9 文档、242 片段 |

本步真实方舟总用量 188 次、22,775 Token。开发库索引 UUID 为 `5747d562-de52-42c2-b707-997dceafdefb`。可以用 DBeaver 复核如下查询。

```sql
SELECT i.revision, count(DISTINCT c.document_id) AS documents,
       count(*) AS chunks, count(DISTINCT c.embedding_key) AS unique_inputs,
       min(vector_dims(c.embedding)) AS min_dim, max(vector_dims(c.embedding)) AS max_dim
FROM knowledge_indexes i JOIN knowledge_chunks c ON c.index_id = i.id
WHERE i.id = '5747d562-de52-42c2-b707-997dceafdefb'
GROUP BY i.revision;
```

**本地故障注入**　使用 HTTP 测试传输模拟 429 → 503 → 成功、连续超时、401 和错误维度。分别观察到按 1 秒提示冷却、超时共 3 次尝试、401 只发一次、异常向量取消同批任务。两个并发批次配置上限 2 和每秒 10 次，实测峰值 2、最小间隔 0.109 秒，乱序结果与键匹配。另在真实隔离库检查 HTTP 等待期间连接池借出数为 0，取消已启动的两条任务后均退出，第二次片段 INSERT 时注入数据库错误后无残留数据，再次构建成功。以上故障未向真实方舟发送。

**环境**　Ruff 和 git diff --check 通过。Windows 热重载后 8200 超时，确认无活动 Turn 后重启原开发命令。8200/health、5176/health 和 5176/api/agents 均为 200。未修改热重载机制。

### 设计取舍与面试追问

- **为什么同时限制并发和启动速度？** 快请求会快速释放许可，单靠并发数仍可能造成瞬时请求激增。慢请求则可能积压，单靠固定速率也不够。当前限制在共享实例内生效，多进程没有共享全局额度。
- **数据库回滚能退回模型费用吗？** 不能。已完成的请求可能已计费，尚未提交的向量只在内存中。重试可以复用已提交版本，失败批次里新生成的结果可能重算。不同进程同时构建也可能重复请求，最终行锁只保证发布一致性。
- **增量做到哪一层？** 当前在输入变更和向量计算层做增量。为了复现旧引用，每次仍读取和重新切分当前全量资料，变更时写入完整快照。数据量增长后再评估独立向量缓存和增量文档映射。删除只影响新版本的可见性，旧版及其向量仍保留。
