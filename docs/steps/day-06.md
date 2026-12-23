# D06 · 从单轮调试到多轮会话

## 06.1 · Session、Turn、Message（已验收）

[D05 的 build_payload](../../apps/api/src/agent_studio/chat.py) 每次组装 system 和当前 user。即使两次请求用同一个 Agent 和同一个 revision，模型也看不到上一次回答。D06 由服务端选择历史并组成下一次请求。

### 用一次真实的工具调用划分边界

[D02 的 npm 实验](../../apps/api/scripts/ark_tool_call.py) 当时没有写会话表。按 D06 的概念复盘，用户提交了一次任务，只有一个 Turn。下面省略 system 和具体参数。

| 顺序 | 角色 | 含义 | 谁消费 |
| --- | --- | --- | --- |
| 1 | user | 查询 Vue 在 npm 上的 latest | 第一次模型决策 |
| 2 | assistant | 提出 get_npm_latest 工具调用，带调用 ID | 运行时校验并调度工具 |
| 3 | tool | 通过 tool_call_id 回填查询结果 | 第二次模型决策，连同前面的消息一起提交 |
| 4 | assistant | 根据查询结果生成最终答复 | 用户和后续对话 |

两次模型调用，一次工具执行。默认聊天界面只需要显示问题和最终回答。第二次模型请求再次带上问题，不会新增一轮。工具请求可以只有结构化参数，正文为空。

### 对象关系与持久化

一个 Agent 可有多个独立会话。每个会话从零轮开始。一次被接受的输入到终态构成一个 Turn。业务会话跨多个 HTTP 请求，SQLAlchemy AsyncSession 负责一段数据库工作。建轮与完成各用一个短事务，等待模型时释放连接。

| 拟建表 | ORM 类 | 首批字段与用途 |
| --- | --- | --- |
| sessions | ConversationSession | id、agent_id、agent_revision、created_at。定位对话与调试配置的修订号 |
| turns | Turn | id、session_id、turn_no、request_id、question、answer、status、error_code、created_at、finished_at。定位一次执行及结果 |

调试会话记录开会时的修订号。新建轮次时检查当前 Agent 仍可用且修订匹配，再取执行快照。若修订已变，保留旧对话并提示新建会话。只把 agent_id 设为指向 agents.id 的外键。agents.revision 会更新，不能用它恢复旧草稿。正式发布后的会话再绑定不可变版本。

D06 以 question 和成功后的 answer 为可读历史的来源。运行中或失败时 answer 允许为空。向模型发请求时再按角色组装 Message，system 取自本次执行配置。多个 SSE delta 可组成一条回答，done 和 error 属于执行事件。只读 turns 无法复盘工具调用的全部细节。后续由运行事件记录执行过程，工具调用和结果按调用 ID 关联。确实需要独立查询、引用或编辑消息时再考虑消息表。

### 用反例检验约束

| 情况 | 预期行为 | 落地位置 |
| --- | --- | --- |
| 提交成功但 HTTP 响应丢失 | 相同会话、请求 ID 和相同输入返回原轮。相同 ID 换了输入返回冲突 | 会话内请求 ID 唯一。服务先识别重试，再检查新任务资格。接入身份后先校验会话归属 |
| 同一会话两个标签同时发送不同任务 | 只允许一个活跃轮次，避免两轮依赖相同的旧上下文 | 建轮短事务锁会话行，数据库用活跃状态的部分唯一索引兜底 |
| 两轮创建时间相同 | 历史顺序仍然确定 | turn_no 为会话内单调递增正整数，(session_id, turn_no) 唯一。锁定会话后分配 |
| 本轮失败或取消 | 保留输入与状态供查看，不拼入后续成功历史 | 只取成功轮。完成时以状态条件更新，防止迟到的结果覆盖终态 |

### 上下文窗口演算

假设 T1 成功，T2 失败，T3 是当前问题，上下文轮数为 2。先限定会话，筛选当前轮以前的成功记录，再按 turn_no 降序取 1 轮，恢复时间顺序。最终消息顺序为 system、T1.user、T1.assistant、T3.user。若上限为 1，只传 system 和 T3.user。只裁剪本次请求，保留数据库历史。

### 06.1-B · 手写两个模型（已验收）

学习者在 [runtime/models.py](../../apps/api/src/agent_studio/runtime/models.py) 手写模型，沿用 [Agent 模型](../../apps/api/src/agent_studio/agents/models.py) 的 Base、UUID、时区时间和服务端默认值。会话、轮次主键由 PostgreSQL 生成。request_id 由客户端生成并在重试时复用。turn_no 由服务在建轮事务中分配。二者都不设数据库默认值。

| 约束 | 规则 |
| --- | --- |
| 外键 | sessions.agent_id 指向 agents.id，turns.session_id 指向 sessions.id。保留默认删除行为，避免误删历史 |
| 数值检查 | agent_revision 与 turn_no 均大于 0 |
| 联合唯一 | 同一 session_id 内 request_id 和 turn_no 分别唯一 |
| 状态检查 | status 使用 VARCHAR(24)，默认 pending。活跃态为 pending、running，终态为 completed、failed、cancelled、timed_out、interrupted。活跃时 finished_at 为空，终态时必须有值 |
| 部分唯一索引 | 仅对活跃轮次的 session_id 强制唯一，pending 与 running 共用一个名额 |

状态检查只能判定单行的新值是否合法。后续服务用带旧状态条件的 UPDATE 控制状态迁移，避免迟到的结果再次改写终态。

### 06.1-B · 实际建表 SQL

在 apps/api 通过 `uv run --locked --offline python -` 加载 Agent、ConversationSession 和 Turn，分别用 SQLAlchemy 的 CreateTable 和 CreateIndex 编译 PostgreSQL 方言。前者输出表和表内约束，后者输出独立的部分唯一索引。以下只调整空白并补语句结束符。不要在目标库手动执行这份 SQL，交给 Alembic 管理。

```sql
CREATE TABLE sessions (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    agent_id UUID NOT NULL,
    agent_revision INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_sessions_agent_revision_positive CHECK (agent_revision >= 1),
    FOREIGN KEY(agent_id) REFERENCES agents (id)
);

CREATE TABLE turns (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    session_id UUID NOT NULL,
    turn_no INTEGER NOT NULL,
    request_id UUID NOT NULL,
    question TEXT NOT NULL,
    answer TEXT,
    status VARCHAR(24) DEFAULT 'pending' NOT NULL,
    error_code VARCHAR(64),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    finished_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id),
    CONSTRAINT uq_turns_session_request UNIQUE (session_id, request_id),
    CONSTRAINT uq_turns_session_turn_no UNIQUE (session_id, turn_no),
    CONSTRAINT ck_turns_turn_no_positive CHECK (turn_no >= 1),
    CONSTRAINT ck_turns_status CHECK (
            status IN (
                'pending',
                'running',
                'completed',
                'failed',
                'cancelled',
                'timed_out',
                'interrupted'
            )
            ),
    CONSTRAINT ck_turns_finished_at CHECK (
            (
                status IN ('pending', 'running')
                AND finished_at IS NULL
            )
            OR
            (
                status NOT IN ('pending', 'running')
                AND finished_at IS NOT NULL
            )
            ),
    FOREIGN KEY(session_id) REFERENCES sessions (id)
);

CREATE UNIQUE INDEX uq_turns_one_active_per_session ON turns (session_id) WHERE status IN ('pending', 'running');
```

### 06.1-C · 真实并发预验收

在 apps/api 通过 `uv run --locked --offline --env-file ../../infra/.env python -` 运行一次性检查。先只读核对双库并在内存用 Alembic produce_migrations 预览差异。预期升级按 sessions、turns、部分唯一索引的顺序新增对象，回退顺序相反。没有生成版本文件。

在 PostgreSQL 17.12 的 agent_studio_migrations 库创建独立的随机 schema，按 ORM 编译结果建表。两个 asyncpg 连接分别为 26914、26915。A 插入默认 pending 但暂不提交，B 向同一会话插入 running，使用不同的请求 ID 和轮次号。pg_blocking_pids 确认 B 等待 A。A 提交后 B 收到 23505，约束名为 uq_turns_one_active_per_session，仅 A 的记录落库。反向组合也被拒绝。换会话可复用请求 ID，旧轮完成后原会话允许新开一轮。

两个联合唯一约束分别触发 23505，四个 CHECK 分别触发 23514，两个外键分别触发 23503。临时 schema 已清理，隔离库 public.agents 仍为 6 条，开发库只读。两库均在 fedf19c9412e。这里验证了模型的 DDL，仍需核对正式迁移生成的对象。

### 06.1-C · 正式迁移与并发验收通过

[env.py](../../apps/api/migrations/env.py) 已导入 ConversationSession 和 Turn。[迁移 3913c9c288ed](../../apps/api/migrations/versions/3913c9c288ed_create_sessions_and_turns.py) 继承 fedf19c9412e，按 sessions、turns、部分唯一索引的顺序创建对象。降级函数按依赖逆序删除。本次只审查了降级代码，没有回退数据库。

接手时隔离库已升级，开发库仍在上一版本。复用已有迁移，在 apps/api 执行以下命令，两个 check 均未发现新操作。

```powershell
uv run --locked --offline alembic heads
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations check
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio upgrade 3913c9c288ed
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio check
```

在升级开发库前，用 `uv run --locked --offline --env-file ../../infra/.env python -` 执行一次性并发实验。隔离库两个连接 35002 和 35003 访问正式迁移建出的 public.turns。A 在事务中插入 pending，B 在同一会话插入 running。轮次号和请求 ID 都不同，两次都通过 pg_blocking_pids 确认 B 在等 A。

| A 的决定 | B 的结果 | 含义 |
| --- | --- | --- |
| 回滚 | 插入成功，返回 running，随后回滚 B | A 的记录消失，唯一性重新检查通过 |
| 提交 | 23505，命中 uq_turns_one_active_per_session | 只有一条活跃记录保留。清理时仅删除本次创建的记录 |

### 应用权限与真实事务

以下是本地开发库的实际授权，独立于 Alembic 迁移。部署新环境时需在建表后对相应应用角色配置权限。

```sql
GRANT SELECT ON public.sessions, public.turns TO studio_app;
GRANT INSERT (agent_id, agent_revision) ON public.sessions TO studio_app;
GRANT INSERT (session_id, turn_no, request_id, question, answer, status, error_code, finished_at) ON public.turns TO studio_app;
GRANT UPDATE (status, answer, error_code, finished_at) ON public.turns TO studio_app;
GRANT UPDATE (agent_revision) ON public.sessions TO studio_app;
```

仅有 SELECT 和列级 INSERT 时，实际执行 SELECT FOR UPDATE 返回 42501。为让 06.2 能锁定会话行，额外授予 sessions.agent_revision 一列的 UPDATE 权限。此授权也允许直接修改这一列，服务层应保持既有会话修订号不变。未来若增加专用于会话更新的字段，可将权限移到该列。

通过应用引擎以 studio_app 实测新建会话、锁定会话行、创建 Turn 和 pending → running → completed。尝试删除两表记录、改写 question 和 agent_id 都返回 42501。开发库验收事务已回滚，查询确认测试主键均不存在。

两库均为 3913c9c288ed。比对两表共 14 个字段、10 个约束和 5 个索引，定义一致。开发库和隔离库各保留原有 5 条和 6 条 Agent，会话和轮次均为 0。未请求模型。

### 面试复盘

**唯一索引已经可以防并发，为什么还要锁会话行？** 部分唯一索引限制同时存在的活跃记录。会话行锁让同一会话的请求有序执行幂等判断、活跃轮次检查和编号分配。06.2 会把这些操作放在一次短事务中，提交后释放锁，再等待模型。不同会话互不需要争抢同一行。

## 06.2-A · 创建会话、列表与历史查询（已验收）

在 `apps/api/src/agent_studio/runtime` 手写 schemas.py、service.py 和 router.py，并在 main.py 注册。调试接口采用共同前缀 `/api/agents/{agent_id}/sessions`。两个 GET 沿用 D04 的 page、page_size 和 items、total 分页约定。

| 方法和路径 | 行为 |
| --- | --- |
| POST 集合 | 仅接收 revision。在短事务内读取并以 FOR SHARE 锁定未归档的 Agent 行，检查版本和草稿，写入服务端读到的 agent_id 和 agent_revision。返回 201，初始会话没有 Turn |
| GET 集合 | 校验 Agent 存在且未归档，列出它的会话。按 created_at、id 倒序，保留旧修订号的会话 |
| GET /{session_id}/turns | 同时确认 Agent 未归档和会话归属，查不到返回 404。按 turn_no 升序返回该会话的所有状态。有效空会话返回 200 和空页 |

建会话时不调用模型。不要在已开启的事务中调用内部再次 begin 的 prepare_debug_snapshot。共享锁允许同时创建多个会话，直到事务结束前阻止同一 Agent 行被更新。已有会话的历史读取不要求当前修订号相同。列表查询与计数查询使用同样的过滤条件。当前 Agent 范围过滤无法代替后续的调用者身份鉴权。

启动前在 apps/api 用 `uv run --locked --offline python -` 通过 studio_app 检查开发库。sessions 和 turns 均为 0，依赖升级助手为 r2，已有草稿。实测 SQLAlchemy 的 `with_for_update(read=True)` 生成 FOR SHARE，成功读取后回滚，无写入。

检查时补齐 TurnPage、会话列表 404 契约，将历史排序修正为 turn_no 升序。发现两个 Uvicorn 实例同时监听 8200，停止旧的空闲实例后，新实例的 /openapi.json 与本地导出完全相同。仓库根目录 `pnpm api:generate`、`pnpm api:check`、`pnpm typecheck` 通过。

在 apps/api 以 `uv run --locked --offline --env-file ../../infra/.env python -` 运行一次性检查。使用真实 PostgreSQL 准备临时数据，经 httpx2 访问 127.0.0.1:8200 上的三个接口，共 42 次业务请求。201 有 4 次，200 有 11 次，404 有 9 次，409 有 4 次，422 有 14 次。覆盖旧版本保留、未保存草稿、非法参数、空会话、分页、归档、跨 Agent 隔离和七种轮次状态。乱序写入后分三页读回 1 至 6。仅清理本次临时数据，开发库前后均为 5 个 Agent、0 个 Session、0 个 Turn，未调用方舟。

## 06.2-B · 创建 Turn（已验收）

新增 POST /api/agents/{agent_id}/sessions/{session_id}/turns，接收客户端生成的 request_id 与去除首尾空白的 question。当前仅创建 pending 记录。后续仅在新建且提交成功后发起执行。

1. 同一短事务内先以 FOR SHARE 读取未归档的 Agent，再用 FOR UPDATE 锁定属于它的会话。保持统一加锁顺序。
2. 以 (session_id, request_id) 查询已存在的 Turn。相同问题返回原轮和 200，同一 ID 改了问题返回 409。先识别重试，避免第一次请求已经成功但响应丢失时被活跃状态误拦。
3. 仅对新请求校验会话修订号与当前草稿。拒绝已变化的配置和已有 pending、running 的会话。按所有状态计算本会话 max(turn_no) + 1，空会话从 1 开始。
4. 写入、flush、转换 TurnRead、提交后返回 201。行锁只能约束遵守加锁顺序的路径，联合唯一约束与部分唯一索引继续兜底。

### 实测记录

在 apps/api 以 `uv run --locked --offline --env-file ../../infra/.env python -` 通过 httpx2、asyncpg 执行一次性验收。开发库通过本机 8200 的应用账号验证 201 新建、去首尾空白后重放 200、同 ID 改问题 409、会话繁忙 409、跨 Agent 404 和空白问题 422。前四个响应后，独立连接对 Agent 和 Session 执行 FOR UPDATE NOWAIT 均成功。

并发实验使用临时 Uvicorn 实例和真实 PostgreSQL 隔离库，隔离库使用管理角色，不更改开发服务配置。先锁住目标会话，观察 pg_stat_activity 与 pg_blocking_pids，确认每组 8 个请求都在等待行锁再放行。相同 Agent 的另一会话用同一请求 ID 能独立创建。建轮过程中 Agent 的共享锁也通过竞争探针确认。

| 8 路竞争场景 | 接口结果 | 数据库 |
| --- | --- | --- |
| 同会话、相同 ID、相同问题 | 1 次 201，7 次 200，返回同一 Turn | 1 条 |
| 同会话、不同 ID | 1 次 201，7 次 409 | 1 条 |

用 SQL 准备 running、completed、failed 数据，验证活跃时阻止新任务，结束后按 2、3 继续编号。旧会话在配置更新后重放已成功的请求返回原 ID 与最新状态，新请求返回 409。此处只验证建轮，未运行模型，也未验证状态迁移函数。实验结束后临时实例连接池借出数为 0。开发库与隔离库的 Agent、Session、Turn 数量分别恢复为 5/0/0 和 6/0/0。

根目录 `pnpm api:generate`、`pnpm api:check`、`pnpm typecheck` 与 `git diff --check` 通过。在线契约与导出一致，POST turns 已声明 200、201、404、409、422。

## 06.2-C · 状态迁移与并发一致性（已验收）

在 runtime/service.py 实现两个内部函数，不开放任意修改状态的 HTTP 接口。每次迁移在独立短事务中执行 UPDATE ... WHERE id = ... AND status ... RETURNING，返回 TurnRead 或 None。没有返回行表示当前调用未改变记录，调用方不得继续执行模型或重复发布完成事件。并发任务各使用独立的 AsyncSession。

- start_turn 仅允许 pending 到 running。
- finish_turn 允许从 running 进入 completed、failed、cancelled、timed_out 或 interrupted。取消也可从 pending 发起，06.4-B 为服务关闭补充了 pending 到 interrupted。终态、finished_at、answer 和 error_code 一次写入。成功保留非空正文，其他终态不写成功回答。终态不能再次迁移。

### PostgreSQL 17.12 并发实测

在 apps/api 用 `uv run --locked --offline --env-file ../../infra/.env python -` 通过标准输入执行临时验收脚本，使用迁移账号连接隔离库 agent_studio_migrations。先用独立事务锁住目标 Turn，每个竞争者用单独的 AsyncSession 调用真实服务函数。观察连接从 pg_stat_activity 确认所有 UPDATE 同时等待锁后再放行。

| 场景 | 实际结果 |
| --- | --- |
| 10 路同时启动 | 1 路返回 running，9 路返回 None |
| completed 与 cancelled 竞争，failed 与 completed 竞争 | 两组各有一次写入。本次分别由 completed、failed 胜出，业务不保证固定优先级 |
| 3 路同时取消 pending | 1 路返回 cancelled，2 路返回 None |
| 启动排在取消前，取消排在启动前 | 第一组依次返回 running、cancelled，第二组返回 cancelled、None。两组最后都为 cancelled |
| 终态和内容 | 5 种终态均覆盖。独立连接回读状态、正文、错误码和结束时间与返回值一致。迟到的成功、失败、取消和再次启动均无法覆盖 |
| 前置条件与资源 | pending 直接完成或失败无效。9 组非法参数被拒绝。连续建轮 1～9，FOR UPDATE NOWAIT 成功，连接池借出数归零 |

两次实验均按临时 ID 清理，Agent、Session、Turn 数量恢复为 6/0/0，实验连接归零。未调用模型，未改 HTTP 契约。06.4 再接执行与 SSE 订阅，处理取消信号及终态事件的一致提交。

**面试追问**　为什么启动和取消都能成功？两个 UPDATE 的前置条件不同。pending 可以启动，running 仍可取消。如果取消先提交，启动已找不到 pending 行。状态保护防止迟到的结果覆盖终态，停止已发出的模型请求还需要运行时主动取消。

## 06.3 · 多轮上下文管理与历史裁剪（已验收）

1. 在 runtime/context.py 从当前 Turn 取得会话 ID 和轮号。上限包含当前轮，必须大于等于 1。等于 1 时直接返回空历史。其余情况在短事务中选择同会话、轮号更小、已成功且有有效正文的问答，按轮号降序取最近 N−1 轮。
2. 先恢复轮次正序，再将每对问答展开为 user、assistant。查询结束后释放连接。历史不含 system 或当前问题。裁剪只影响本次请求。
3. chat.py 中 stream_reply 透传可选历史给 build_payload，后者依次放入 system、历史、当前 user。原有调用默认空历史。06.4 再接入执行流程。

在 apps/api 通过 `uv run --locked --offline --env-file ../../infra/.env python -` 执行临时脚本。使用 PostgreSQL 17.12 隔离库 agent_studio_migrations，通过真实服务函数交错创建同一 Agent 的两个会话，各 6 轮。甲的 T3 失败、T5 取消，乙的 T2 超时、T4 中断。两个 T6 都在运行。

| 当前轮 | context_rounds | 按发送顺序保留的历史 |
| --- | --- | --- |
| 甲 T1、甲 T2 | 6、20 | 空、仅 T1。已存在的后续记录没有进入历史 |
| 甲 T6 | 1、2、3、99 | 空、T4、T2 和 T4、T1 和 T2 和 T4 |
| 乙 T6 | 3、99 | T3 和 T5、T1 和 T3 和 T5 |

0 和 −1 抛 ValueError。窗口为 1 或非法时连接池借出次数为 0。成功回答非空白由 finish_turn 校验，历史查询另排除 NULL。先筛选成功轮再截取窗口，避免失败轮挤掉可用历史。先反转轮次再拆成消息，避免把回答排到问题前面。轮数只限制问答对数量，无法保证 Token 总量。

通过 prepare_debug_snapshot 读取草稿，在临时进程内使用占位凭据和本机 HTTP 接收端。真实 SDK 发出的 POST /api/v3/chat/completions 请求中，甲 T6 的消息顺序为 system、甲问2、甲答2、甲问4、甲答4、甲问6。模型、max_tokens=256、stream 和 include_usage 符合预期。默认单轮请求只有 system、user，非流式 build_payload 也保持兼容。捕获两次请求时连接池借出数均为 0。接收端捕获后主动返回 400 结束请求，未调用方舟，未验证模型输出。

裁剪后仍有 12 轮，清理后 Agent、Session、Turn 恢复为 6/0/0，实验连接数为 0。HTTP 契约无变化。

## 06.4 · Turn 执行与 SSE 订阅（进行中）

- A 事件持久化。turn_events 用 (turn_id, sequence) 排序，序号从 1 开始。delta 保存可展示文本，terminal 保存终态和允许展示的元数据。通过部分唯一索引限制每轮至多一条 terminal。写入者先锁同一 Turn，再分配序号。finish_turn 在更新成功后于同一事务追加终态，竞争失败时不写事件。
- B 后台执行。建轮提交后只调度新轮，独立任务通过 start_turn 获得执行权，检查会话修订号、加载配置与历史，流式消费并保存文本，最后持久化回答或错误。任务独享数据库会话，等待模型时不占连接。
- C SSE 与显式取消。订阅校验 Agent、Session、Turn 归属，按游标升序读取已提交事件。断开订阅只结束读取。显式取消赢得状态迁移后停止对应任务，已结束的轮次保留原结果。D09 再验收进程重启与取消传播。

### 06.4-A · 迁移和授权（已验收）

在 apps/api 生成并核对 [5e4189ffc3a1](../../apps/api/migrations/versions/5e4189ffc3a1_create_turn_events.py)。只新增 turn_events、联合主键、外键、正序号约束和部分唯一索引 uq_turn_events_one_terminal。索引仅在 TurnEvent.__table_args__ 声明一次。

```powershell
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations revision --autogenerate -m "create turn events"
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade 5e4189ffc3a1
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations check
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio upgrade 5e4189ffc3a1
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio check
```

两库 check 无差异。仅在隔离库确认新表为空后额外执行 `downgrade 3913c9c288ed`，再升级和检查。降级会删除事件表。开发库单独授权，部署新环境时需按实际应用角色执行。

```sql
GRANT SELECT ON public.turn_events TO studio_app;
GRANT INSERT (turn_id, sequence, event_type, payload) ON public.turn_events TO studio_app;
```

用开发库 studio_app 在外层回滚事务内调用真实服务，读到 1 delta、2 terminal。修改、删除、自行写 created_at 均返回 42501，回滚后核对临时 ID 无残留。隔离库沿用迁移账号，不扩展该库应用权限。

### 并发与原子性

在 apps/api 使用 `uv run --locked --offline --env-file ../../infra/.env python -` 运行临时脚本。隔离库 PostgreSQL 17.12，先锁住 Turn，逐个任务独立使用 AsyncSession，确认 pg_stat_activity 中所有连接等待锁后放行。

| 实验 | 实际结果 |
| --- | --- |
| 12 路追加 delta | 12 条内容全部保留，序号连续 1～12。序号反映获得锁的顺序 |
| 9 路完成、取消、失败竞争 | 仅 1 路赢得更新，本次为 completed。序号 13 是唯一终态 |
| 7 路文本和 1 路取消竞争 | 本次 4 条文本先写入，第 5 条为 cancelled 终态，后续写入被拒绝。并发时允许先写入的文本数量变化 |
| 直接违反数据库约束 | 第二条终态、重复序号分别命中部分唯一索引和联合主键，均为 23505。序号 0 返回 23514 |
| 模拟终态插入失败 | 在独立外层事务中预置冲突终态，调用 finish_turn 触发 23505。保存点回滚后为 running，answer、error_code、finished_at 均为 NULL。撤销预置记录后原 delta 仍在，重试成功写入第 2 条终态 |
| 其他边界 | pending 可直接取消，五种终态均有对应事件。FOR UPDATE NOWAIT 通过。隔离库 Agent、Session、Turn、TurnEvent 恢复 6/0/0/0，连接池借出数和实验连接数归零 |

**面试追问**　为什么有唯一索引还需要行锁和事务？索引只保证每轮至多一条终态。所有写入者先锁同一条 Turn 才能安全计算下一个序号。状态条件阻止迟到的增量，统一事务保证终态事件写入失败时状态也回滚。

### 06.4-B · 后台执行（已验收）

在单个 API 进程内按 turn_id 持有 asyncio.Task。仅当 create_turn 返回 created=True 才调度，执行器仍以 start_turn 的返回值确认执行权。传 session_factory 和 ID，按会话锁定的 revision 读取草稿快照。短事务读历史、写事件，等待模型期间不借用连接。按上游顺序逐个处理 delta，只有收到完成信号才提交完整回答。正常退出前先回收任务再释放引擎。显式取消由 06.4-C 先提交取消终态，再停止对应任务。

在 apps/api 使用 `uv run --locked --offline --env-file ../../infra/.env python -` 加载临时脚本。以独立 Uvicorn 实例运行真实 FastAPI 应用，临时进程连接 agent_studio_migrations，创建独立 Agent 和会话。接入调度后，POST 新轮会实际触发模型请求。以下方舟额度仅授权一次，已用完。

| 场景 | 实测结果 |
| --- | --- |
| 真实方舟 | 同一 request_id 并发 6 路，一次 201、五次 200，均为同一个 Turn。仅一次 submit，传输层只放行一次请求，方舟 HTTP 200。改问题复用 ID 返回 409，完成后原请求重放返回 200 |
| 结果核对 | 9 条 delta 合计 71 字符，与 turns.answer、历史接口和重放结果逐字一致。序号 10 是唯一 terminal，状态 completed |
| 时间和资源 | 以发起并发请求为起点，约 62 ms 收到 201，2312 ms 在数据库首次观察到事件，2515 ms 观察到执行结束。等待上游响应的 45 次采样借出连接均为 0。任务引用归零，行锁 NOWAIT 通过，关闭后连接池归零。以上时间不代表浏览器首字时间 |
| 本机故障注入 | 本地 HTTP 503 和延迟响应分别进入 failed / MODEL_UNAVAILABLE、timed_out / MODEL_TIMEOUT，各一条终态。未向方舟追加请求 |

**关停故障**　复现了取消协程后任务字典已空、上游连接已关闭，数据库仍有 running 和 pending，活跃轮次唯一索引会阻止继续建轮。修复后 shutdown 保留任务 ID，取消并等待本进程任务，使用新会话对被取消的任务调用 finish_turn。两种活跃状态都能进入 interrupted，错误码 SERVER_SHUTDOWN。重新验收后各有一条 terminal，两会话都能创建第 2 轮。已有 completed 和 cancelled 未被覆盖。即使 shutdown 报错，lifespan 也会释放引擎。

**面试追问**　为什么在任务管理器处理服务关停？协程第一次执行前就可能被取消，协程内部的异常处理覆盖不到。强杀、断电等未执行 lifespan 清理的情况仍需 D09 启动恢复。隔离库各次实验后 Agent、Session、Turn、TurnEvent 数量恢复至 6/0/0/0。本步 HTTP 契约无变化。

### 06.4-C · SSE 订阅、事件补读与显式取消（已验收）

以 `/api/agents/{agent_id}/sessions/{session_id}/turns/{turn_id}` 为前缀。GET events 和 POST cancel 共用归属校验，包含未归档的 Agent、Session 和 Turn。SSE 响应发出前处理 404。按 sequence 升序分批读取大于 after 的已提交事件，事件 id 使用 sequence，游标只随实际发出的事件前进。每批短事务先查状态再查增量，离开事务才 yield 或等待。读到 terminal 即结束，已读完终态的重连应及时结束。断开只结束订阅。

显式取消先通过 finish_turn 写 cancelled 和 terminal，仅更新成功者调用管理器 cancel。没有更新时重读当前结果，保持已提交的终态。

修正 read_event_batch 原先先读事件、再开启新事务读取状态的顺序。即使两次查询处在同一个 READ COMMITTED 事务里，先读到空批次、再读到新提交的终态也可能漏发最后一条事件。先读状态再读事件能保证看到终态时也能读取同事务提交的事件。after 限制为非负 PostgreSQL Integer。

为编辑器补充两个只读投影。会话列表返回首问标题和活跃标记，无需按会话逐个查询。成功终态从 ReplyDone 保存模型、结束原因及可选用量，历史通过外连接返回 result。旧记录缺失时为 null。没有新表或迁移。

在 apps/api 用 `uv run --locked --offline --env-file ../../infra/.env python -` 启动临时 Uvicorn 和本机可控 HTTP 上游，使用真实 SDK、SSE 和 PostgreSQL 隔离库。未调用方舟。

- 第 1 条断开，Turn 仍为 running，after=1 补回后 7 条，正文与历史一致。终态游标立即读到空流。216 条记录跨三批，隐藏一条内部事件，after=100 与完整结果的后缀一致。
- 6 路并发取消仅写一个 terminal，上游连接关闭，已完成任务再次取消也保持 completed。错误 Agent、Session、Turn 返回 404，非法游标返回 422。
- 空闲时轮询会短暂借用连接，批次之间归还。结束后后台任务和借出连接归零。临时数据清理后为 6/0/0/0。根目录 pnpm api:generate、pnpm api:check 和 pnpm typecheck 通过。
- 独立空闲订阅观察到两批之间 94～110 ms 无借出连接。断开后连续 400 ms 没有新增借用或归还，Turn 仍是 running。显式取消后清理数据。

### 06.5 · Studio 多轮调试（已验收）

| 模块 | 责任 |
| --- | --- |
| [sdk/sse.ts](../../packages/sdk/src/sse.ts) | 共用 UTF-8 解码与完整帧切分，提前退出时取消读取 |
| [sdk/runtime.ts](../../packages/sdk/src/runtime.ts) | 基于 OpenAPI 类型处理会话、轮次、取消及 SSE 事件 |
| [useConversation.ts](../../apps/studio/src/features/editor/useConversation.ts) | 当前会话、输入暂存、创建请求 ID、订阅游标、断流重连与停止 |
| [SessionPicker.vue](../../apps/studio/src/features/editor/SessionPicker.vue) | 分页历史列表、新对话入口、修订号和活跃状态 |
| [DraftPreview.vue](../../apps/studio/src/features/editor/DraftPreview.vue) | 多轮渲染、草稿保存后发送、阅读位置与输入交互 |

会话在第一次发送时创建。当前标签页仅在 sessionStorage 保存会话 ID 和修订号，未发送的输入仅在当前编辑器内存中保留。断流时从已消费的 id 最多自动重试三次，再提供手动重连。刷新或重新选中活跃会话时，先读已保存轮次，再从 0 重建本轮增量。取消或失败的片段只在当前页面临时展示，重新读取历史按 turns.answer 展示，仅成功问答进入下一次上下文。

在根目录执行 `pnpm --dir apps/studio run build` 和 `pnpm test:studio`。生产构建通过，既有流解析用例 16/16。通过临时 `uv run --locked --offline --with playwright --env-file ../../infra/.env python -` 脚本在 apps/api 使用本机 Chrome 加载生产构建。HTTP、SSE、数据库与 SDK 使用项目实现，上游由本机发送可控流，示例 Token 用于校验展示。未向方舟发出新请求。

- 首帧后强制断流，浏览器从 after=1 再订阅，首段只出现一次。连续追问时第二次上游请求包含 system、上一轮问答和新问题。刷新仍显示两轮和各自用量。
- 切到其他会话时原任务继续，切回可恢复生成并停止。刻意丢弃成功建轮的 HTTP 响应，点击重试复用相同 request_id，上游只执行一次。
- 保存新 Prompt 后通过 r2 新会话发送，只有 system 和新问题。历史能回看 r1。检查 320、375、390、440、768、1080 和桌面宽度，修正窄屏标题及隐藏后恢复滚动位置。开发服务 5176 实测可打开历史会话菜单。
- 隔离库清理后 Agent、Session、Turn、TurnEvent 为 6/0/0/0。真实方舟调用凭据和观测结果沿用 06.4-B，未重复付费。浏览器首段从本次建轮请求开始计时，只展示当前新发起的请求。

**面试追问**　请求响应丢失和流式连接中断有什么区别？前者用同一 request_id 重放创建请求，避免重复执行。后者保留 turn_id 和最后消费的 sequence，只补读缺失事件，不再次建轮。
