# D09 · Harness 生命周期与 Middleware

按[实战计划](../../agent-studio-v1-plan.md)依次推进生命周期、Middleware 设计与执行链、审计脱敏和策略拦截、Studio 诊断、综合验收。已验收至 09.6。

## 09.1 · 进程退出后，谁负责结束 Turn？（已验收）

PostgreSQL 保存的是 Turn 状态与事件。执行任务在 API 进程的事件循环中，由 TurnTaskManager 持有引用。进程异常退出时，数据库里已经提交的记录仍然存在。

| 发生的事 | 现有行为与目标 |
| --- | --- |
| 页面断开 SSE | 只结束订阅。任务继续，重新订阅时用原 turn_id 和最后消费的 sequence 作为 after |
| 用户点击停止 | 取消接口先竞争 cancelled 终态，成功后请求取消本地任务，取消沿等待链传给子任务 |
| 服务正常关闭 | lifespan 退出时，shutdown 取消并等待本进程持有的任务，将仍可结束的取消任务标记为 interrupted / SERVER_SHUTDOWN |
| 进程异常消失 | 退出清理可能完全不执行。下一次启动时须收尾遗留的 pending、running，标记 interrupted / SERVER_RESTARTED |

### 修改前的故障复现

在 apps/api 通过 `uv run --locked --offline --env-file ../../infra/.env python -u -` 运行临时父子进程实验。数据库只连接 agent_studio_migrations。用本地异步生成器控制模型增量，在两个会话中分别创建待调度任务和实际运行的任务。后者通过 FastAPI 路由和任务管理器写入两条 delta，再让临时子进程以退出码 17 直接结束，跳过 shutdown。未调用方舟，也未停止开发服务。

重新进入应用 lifespan 后，任务表大小为 0，数据库仍有 pending、running 各一条。两个会话用新 request_id 提问均返回 409。运行中断的那一轮用 after=1 读到了第 2 条 delta，库中没有 terminal，继续等待 400 ms 仍无新事件。实验结束后仅清理本次临时记录，隔离库恢复为 6 个 Agent、0 会话、0 Turn、0 事件。

### 手写范围与验收约定

1. [runtime/service.py](../../apps/api/src/agent_studio/runtime/service.py) 增加 interrupt_stale_turns。在短事务中取出活跃 Turn 的 ID，结束查询事务后逐个复用 finish_turn。只统计实际成功转换的记录。每个 Turn 的状态和 terminal 在同一事务提交。
2. [main.py](../../apps/api/src/agent_studio/main.py) 在 lifespan 的 try 内、yield 前执行清理。清理失败时让启动失败，仍由 finally 负责资源释放。只在独占同一数据库的单 API 进程启动阶段运行。不能在多 worker 环境中无条件扫描全部活跃任务。
3. 验收时复现同一故障。已有增量保留，after=1 依次读到第 2 条 delta 和第 3 条 terminal。确认第二次启动无重复写入，已结束任务不变，旧请求幂等，新提问可继续。禁止自动重跑模型或工具。
4. 离线 TestClient 只测试路由，不执行启动清理。真实启动实验单独使用隔离库。

### 修复与验收

首次复现暴露了一个只有遗留数据存在时才触发的问题。循环仍在查询事务里，finish_turn 再次对同一 Session 执行 begin，SQLAlchemy 抛出 InvalidRequestError。将循环移出查询事务，保留每轮单独提交的设计。清理复杂度与遗留轮次数成正比，适用于 V1 单进程启动。

沿用上面的临时 Python 命令，在隔离库、独立子进程和临时 Uvicorn 服务上验证。仅故障控制使用本机增量生成器或回环 SSE 服务，未调用方舟。

- 异常退出后，连续两次启动分别清理 2、0 条。原来 pending 的任务仅有一条 terminal，running 的任务保留两条 delta 再追加一条 terminal。既有 completed 轮次及事件不变，迟到增量与重复终态均被拒绝。旧 request_id 返回 200 和原轮次，两个会话用新 ID 均返回 201。
- 重启后真实 HTTP 订阅 after=1 收到序号 2 的 beta 和序号 3 的 interrupted / SERVER_RESTARTED，after=3 正常结束且无正文。另一次运行中读取第 1 帧后断开连接，任务仍为 running。后台完成后补读第 2、3 帧，最终回答 firstsecond 无重复。
- 6 个并发取消请求都拿到 cancelled，只有一次取消传播和一条终态。正常关停留下 interrupted / SERVER_SHUTDOWN。另用真实 OpenAI 兼容 SDK 连接本机 SSE 服务，收到第一段后取消，服务端观察到 TCP EOF，SDK 客户端关闭，任务表和连接池借出数归零。
- 在第二条终态事件 flush 之后、事务提交之前注入异常，启动被阻止。第一轮已提交，第二轮状态和事件同时回滚。下次启动仅处理 1 条，第一轮未被改写。隔离库最终恢复为 6 个 Agent、0 会话、0 Turn、0 事件。
- [共享客户端](../../apps/api/tests/conftest.py) 使用 closing(TestClient(app)) 关闭客户端，避免进入应用 lifespan。移除工作流的占位 DB_PASSWORD。在 apps/api 运行 `uv run --locked --offline python -`，临时拦截 main.build_app_engine 和 asyncpg.connect 并调用 pytest.main(["-q"])。66 项通过，两处调用均为 0。此项为本地验证，远程工作流待推送。

**面试追问**　为什么不直接重放执行？进程退出前，外部操作可能已经成功，数据库却来不及记录回执。自动重试有重复执行风险。先可靠结束旧轮次，保留可补读事件，再由用户决定是否发起新请求。

## 09.2 · Middleware 与洋葱模型（已确认）

在 [execute_single_tool](../../apps/api/src/agent_studio/runtime/loop.py) 的一次工具调用中，外层审计需要看到成功、策略拒绝、异常和取消。内层策略负责决定是否执行。下一步用一个函数表示余下的调用链，每层可以等待它返回，也可以直接返回拒绝结果。

| 场景 | 实际顺序与约束 |
| --- | --- |
| 正常 | 审计进入 → 策略放行 → 工具 → 策略返回 → 审计收尾 |
| 拒绝 | 审计进入 → 策略返回 TOOL_FORBIDDEN → 审计收尾。工具分发、许可申请、重试都不发生 |
| 异常或取消 | 沿已进入的层逆序执行 finally。不要在 finally 中 return，不要把取消转换为工具结果 |

建议在工具逻辑调用外包裹审计和策略，重试循环留在内部。一次模型工具调用对应一条最终结果，即使底层有多次 HTTP 尝试。每个并发调用拥有自己的上下文和 next，不能共用可变游标。执行预算仍由根 Turn 共享。

模型返回的是异步流。计时或清理要覆盖流消费和关闭，仅获取异步生成器对象时，模型可能还未发出请求。09.3 先从有明确返回值的工具调用学习组合，再处理流式消费边界。

## 09.3 · 手写异步执行链（已验收）

1. 在 apps/api/src/agent_studio/runtime/middleware.py 定义 Next、Middleware 和 run_chain。每次分发为当前层构造无参的 next_call，闭包保存该层是否已经放行。短路时允许调用零次，重复调用要在触发下游副作用之前报错。
2. 在 [loop.py](../../apps/api/src/agent_studio/runtime/loop.py) 中沿 run_agent_loop → append_tool_results → execute_single_tool 传入默认空序列 tool_middlewares。每个子任务独立创建 ToolContext，只传调用 ID、名称与决策轮次。由末端函数捕获实际参数、注册表与预算。
3. 保持时间线开始与结束上报在链外，许可申请和重试在链内。拒绝时沿用工具错误结果，异常和取消继续向上抛。09.4 再装配审计与权限策略。

### 09.3 实测

在 apps/api 通过 `uv run --locked --offline python -u -` 执行一次性验收。uv 离线只约束依赖解析。模型决策、审计和拦截策略由验收进程注入，真实执行路径经过 run_agent_loop、TaskGroup、run_chain、工具重试和注册表。没有调用方舟、GitHub 或数据库。

- 空链直接返回 handler 的结果。正常顺序为 A 入 → B 入 → C 入 → handler → C 出 → B 出 → A 出。占满许可后让 B 拒绝，A 仍完成收尾，C 和注册表均未执行。
- 同一层先后两次放行或并发两次放行，各得到一次 RuntimeError，末端副作用各只有一次。handler 抛出的原异常对象沿原链返回，三层 finally 按 C、B、A 执行。
- 等待许可、工具在途和 503 退避期间分别取消，取消均传播到调用方，许可正确归还，退避取消后没有第二次请求。
- 16 个任务同时进入同一组中间件，每个任务使用独立的冻结上下文，工具峰值 3，调用 ID 和回填结果逐条匹配。回环 HTTP 连续返回 503、503、200，间隔约 258、510 ms。中间件只进入和退出各一次，时间线为一次 running → success。
- 混合批次按 Vue、GitHub、Vite 发出决策。真实 npm 分别返回 Vue 3.5.48 和 Vite 8.4.6，均为 HTTP 200。临时策略返回 TOOL_FORBIDDEN，GitHub 请求为 0。Vite 先于 Vue 完成，下一次决策收到的工具消息维持原始顺序。两条 HTTP 响应与客户端均已关闭。

**面试追问**　为什么 called 放在 dispatch 内部，且写在 await 前面？每层只保护自己的下游入口。同一事件循环中检查和标记之间没有让出执行权，第二次进入会被拒绝。这项保证仅覆盖当前调用链，跨请求重放仍依赖业务幂等。

## 09.4 · 工具审计、脱敏与权限（已验收）

[执行器](../../apps/api/src/agent_studio/runtime/executor.py)每轮读取一次服务端配置。指定的工具 Agent 使用同一份不可变集合过滤工具定义和校验实际调用。未配置白名单时兼容两个内置工具，显式空集合关闭全部工具。本地目前仅开放 npm，环境文件不提交。

[工具中间件](../../apps/api/src/agent_studio/runtime/tool_middleware.py)按审计 → 授权 → 许可与重试 → 工具分发的顺序执行。外层 finally 对每次逻辑请求只记录一次事件名、Agent、Turn、工具、决策轮次、结果和耗时。未知工具在审计与时间线统一显示为 unknown。执行器的兜底日志省略异常正文。当前审计输出到服务日志，尚未独立持久化。

在 apps/api 运行一次性验收命令 `uv run --locked --offline python -u -`，数据库场景增加 `--env-file ../../infra/.env`。离线选项只约束 uv。模型决策、重试故障和异常由验收进程注入，执行器、注册表、PostgreSQL 与 npm 使用真实链路。

- 24 个并发上下文逐条匹配。等待许可、工具执行、退避时取消均向上传播，每次各留一条 cancelled，许可归还。连续两次超时后成功，三次尝试只记一条 success。
- 只公布 npm 的同一批决策中，Vue 3.5.48、Vite 8.4.6 均返回 HTTP 200。GitHub 与未知工具均返回 TOOL_FORBIDDEN，未发出外部请求。工具业务失败、抛异常分别记 error 和 exception。
- 参数、调用 ID、返回体和异常中的测试标记均未进入审计记录。额外检查未知名称未写入时间线、工具异常正文未进入执行器日志，结束时连接池借出数为 0。

**面试追问**　工具定义已经过滤，为什么还要校验执行权限？定义只提示模型有哪些选择，模型仍可能生成其他名称。像前端隐藏按钮后还需要后端鉴权一样，服务端必须在实际分发前检查权限。

## 09.5 · Studio 运行诊断（已验收）

[useConversation](../../apps/studio/src/features/editor/useConversation.ts) 管理事件游标与重连次数。DraftPreview 提供连接反馈，DebugReply 在最近一轮中断且输入框为空时允许取回原问题，RunTimeline 将权限拦截与工具失败独立显示。沿用已有 HTTP 和 SSE 字段。

运行 `pnpm --dir apps/studio run build` 通过类型检查和构建。在临时服务加载产物，配合真实数据库、真实 npm、受控模型输出和 SSE 故障注入，未调用方舟。

- 桌面展开历史可看到两次工具请求、一次拦截，详情显示未执行原因与 TOOL_FORBIDDEN。服务重启后的下一轮可以取回问题，焦点回到输入框，主动发送才创建第 3 轮。
- 首段正文到达后断线，3 次自动重连失败，390px 窄屏仍保留正文和手动重连入口。实际订阅游标为 `[0, 2, 2, 2, 2]`，最终回答完整且无重复。数据库三轮依次为 completed、interrupted、completed，清理后隔离库恢复原状。

**面试追问**　为什么断线能重连，重启中断只能取回问题？断线时任务可能仍在运行，可以继续读取同一轮事件。中断是终态，自动重发可能重复执行已经产生副作用的工具。

## 09.6 · 综合验收与执行链复盘

### 从一个问题看清四个概念

假设用户问“Vue 最新版是多少，有什么变更？”这属于一个 Session 里的一个 Turn。模型先要求查资料，收到结果后再回答。因此这轮有两次模型决策。两次工具请求中，一次实际执行，一次被拒绝。工具重试次数、模型决策次数和用户提问轮次分别统计。

| 谁负责 | 要回答的问题 | 项目入口 |
| --- | --- | --- |
| Runtime | 谁接单、谁执行、怎么记录和恢复进度？ | [任务管理](../../apps/api/src/agent_studio/runtime/tasks.py)、[执行器](../../apps/api/src/agent_studio/runtime/executor.py) |
| Agent Loop | 模型要直接回答，还是先用工具、看结果、再决定？ | [决策循环](../../apps/api/src/agent_studio/runtime/loop.py) |
| Harness | 最多花多少时间和资源，何时停止，退出时谁收尾？ | [执行预算](../../apps/api/src/agent_studio/runtime/harness.py)、执行器、任务管理与生命周期 |
| Middleware | 每次工具请求前后，哪些规则必须统一执行？ | [执行链](../../apps/api/src/agent_studio/runtime/middleware.py)、[审计与权限](../../apps/api/src/agent_studio/runtime/tool_middleware.py) |

Harness 是一组执行控制机制。项目中的 RunBudget 负责计数、截止时间和并发许可。超时定时器、重试、取消、启动清理分别由执行器、工具调用和任务生命周期实现。Middleware 是组织横切逻辑的方法，目前只接在工具调用边界。

### 从点击发送到看到答案

1. Studio 用 request_id 提交问题。后端锁定会话，先查同一请求是否已创建，再检查修订与活跃轮次。已存在的同一请求拿回原 Turn。后台任务通过条件更新将 pending 改成 running，取得执行权。
2. 执行器按会话修订读取草稿，生成本轮快照。工具权限来自服务端配置。按当前轮也占一轮的规则，默认上下文 6 轮最多带入前 5 轮已完成问答。读取结束后释放数据库连接。
3. 每次请求模型消耗一次决策机会。底层把流式工具参数按 index 拼好，保留调用 ID。若本次已用完决策机会却还要求工具，直接结束，避免执行无法再交给模型的操作。
4. 同批调用交给 TaskGroup。审计开始 → 权限检查 → 申请许可 → 注册表校验参数并执行 → 释放许可 → 必要时退避重试 → 审计收尾。策略可直接返回拒绝，外层 finally 仍执行。工具并发数限制同时执行的尝试，等待许可和退避也消耗总时间。
5. 将原 assistant.tool_calls 和每个带 tool_call_id 的 tool 结果追加到消息列表，再次请求模型。回填遵循原调用顺序。工具错误可交给模型说明证据缺口，未处理的程序异常会结束整轮。每次决策的用量分别累加，任意一次缺失则整轮用量未知。
6. 执行中持续提交 step 和 delta。结束时用条件更新竞争终态，胜方把状态和 terminal 一起提交。Studio 独立按序号订阅，网络断开只影响观察进度。回放历史时，工具决策前的临时正文不能混入最终答案。

### 实测与自动化

在 apps/api 用 `uv run --locked --offline --env-file ../../infra/.env python -u -` 运行一次性实验，使用隔离库 agent_studio_migrations、真实服务代码和进程内 ASGI 请求。本步未调用方舟。实验结束清理本次创建的记录，库内恢复为 6 个 Agent、0 会话、0 Turn、0 事件。

- **竞态**　先锁住目标 Turn，交替让完成写入和取消接口排队。用 pg_blocking_pids 确认两个连接均被阻塞，再释放锁。8 轮中完成和取消各胜 4 轮。每轮均为两段正文和一条终态，答案与状态一致，迟到增量被拒绝，重放同一 request_id 返回原记录。after=1 收到 2、3，after=3 返回空。
- **生命周期**　连续两次清理遗留任务，分别处理 1、0 条，可补读 SERVER_RESTARTED。另用受控挂起工具，分别触发六路并发取消和进程正常关停，得到 cancelled 和 interrupted。每轮工具 finally 均执行，各一条取消审计、一条终态，任务表与连接池借出数归零。
- **混合工具**　受控决策请求 npm 和 GitHub，GitHub 先被拦截，只有 npm 真实发出一次请求，HTTP 200，Vue 3.5.48。第二次决策按原顺序收到两条结果。读取第 1 帧后关闭订阅，后台继续完成，重新订阅补齐至第 10 帧，拼接正文与数据库一致。
- **离线回归**　根目录 `pnpm test` 跑过 API 和 Studio。随后补上 SDK 跨两次决策的测试，用 `uv run --locked --offline python -u -` 包装 pytest.main 并拦截应用引擎创建和 asyncpg.connect，最终 API 76 项通过，两处调用均为 0。Studio 16 项通过，`pnpm api:check` 通过。沿用 09.5 构建和浏览器记录。本步未触发远程 CI。

新增 [中间件测试](../../apps/api/tests/test_middleware.py) 6 项、[生命周期测试](../../apps/api/tests/test_turn_lifecycle.py) 3 项、[SDK 与 Loop 联测](../../apps/api/tests/test_stream_reply.py) 1 项。最后一项使用受控流分片与工具返回，保留真实 SDK 编解码，断言两次请求的 Token 用量 14 + 28 = 42。这些是测试数据。

### 面试追问

**一个工具尝试了三次，为什么只有一条审计？** 中间件包住整个逻辑调用，权限和审计各执行一次。每次尝试重新申请许可，退避期间释放。只有明确只读且出现规定的暂时性故障才重试。

**工具超时和整轮超时有什么区别？** 工具尝试的截止点取自身时限和整轮截止点中较早者。工具先超时可返回 TOOL_TIMEOUT，尚有预算才考虑重试。两者重合时由外层定时器结束整轮，记 timed_out。

**TaskGroup 与 Promise.all 的主要差别？** 子任务抛出未处理的普通异常时，TaskGroup 会取消并等待其他子任务。Promise.all 拒绝后其他请求默认仍在运行。这里权限拒绝是正常的结构化结果，不会取消同批的 npm 请求。

**为什么不能只调用 task.cancel()？** 它只向本进程协程请求取消，且需要协程配合。最终归属由数据库条件更新裁定。取消胜出才通知后台停工，完成先提交则取消接口返回已有结果。外部已产生的副作用仍需业务幂等或补偿。

**一条终态是否意味着工具恰好执行一次？** 只能说明数据库里该轮只有一个最终结果。远端可能已处理请求但回执丢失。涉及写操作时须将稳定业务幂等键交给下游，并保留可查询的执行结果。

**能直接开多个 API worker 吗？** 当前任务表在本机内存，启动清理假设独占数据库中的活跃任务。多实例需要执行者归属、可过期租约和跨进程取消通知，清理只接管已失去所有者的任务。

### D09 进度检查

按 20 个学习日计算还剩 11 天，预计 66～88 小时。D06～D09 的验收项已经覆盖。实际累计工时未记录，暂按原计划保留所有 P0。D10 先用两套 Skill 对照按需加载与预加载，继续复用已有工具权限、执行预算和时间线，D14 再按检索实测与交付余量复估。
