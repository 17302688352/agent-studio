# D08 · Harness 执行预算

目标是让一次用户提问中的所有工作遵守同一份执行限制。沿用 [D07 的真实工具和时间线](day-07.md)，按[实战计划](../../agent-studio-v1-plan.md)逐项留下证据。预计 7 小时，按实测进度调整。

| STEP | 预计 | 手写内容与验收 |
| --- | --- | --- |
| 08.1 共享预算 | 1 h | 区分不可变配置和单次运行状态。验证决策计数、独立 Turn 互不影响、截止时间不会顺延 |
| 08.2 总时限与工具时限 | 1.5 h | 从接收执行时记录起点，覆盖等待、模型、工具和退避。对照单工具超时与整轮超时，检查唯一终态及资源释放 |
| 08.3 并发与只读重试 | 2 h | 同批工具并发上限从 1 调至 2，逆序完成仍按 ID 配对。仅可恢复的只读故障重试，退避不占并发许可，取消立即传播 |
| 08.4 草稿与 Studio | 1.5 h | 六项限制写入草稿和执行快照，旧草稿使用默认值。学习者手写后端，助手实现编辑器、契约与时间线联调 |
| 08.5 验收与复盘 | 1 h | 补齐六项实验记录，复用已通过结果。核对上下文为 2 时只带上一轮成功问答及本次输入，解释不同停止原因 |

## 08.1 · 设计与手写范围

模型提出动作，Loop 组织下一步，Harness 决定还能否执行、能占用多少资源。Executor 负责把结果写入数据库。Middleware 的钩子、重启清理与更完整的取消竞争放在 D09。

当前 [executor.py](../../apps/api/src/agent_studio/runtime/executor.py) 固定 6 轮上下文、5 次模型决策。[chat.py](../../apps/api/src/agent_studio/chat.py) 限制单次模型请求，[工具实现](../../apps/api/src/agent_studio/tools/dependencies.py) 配置 HTTP 超时。一次 GitHub 工具可能连续请求 Release 和 CHANGELOG，单个 HTTP 请求的限制无法保证整个工具或 Turn 按时停止。

在 apps/api/src/agent_studio/runtime/harness.py 手写以下内容。此步不发模型请求，不改数据库。

- ExecutionLimits 使用冻结的 Pydantic 模型。建议起始值为 max_iterations 5、context_rounds 6、agent_timeout_seconds 60、tool_timeout_seconds 10、tool_concurrency 2、tool_retries 1。最后一项表示首次尝试之外允许的次数，可以为 0。以上是开发起点，08.4 再对外开放。
- RunBudget 由一次根执行持有。传入 limits 和 started_at，保存绝对 deadline 与已用决策数。所有时间都用同一事件循环的单调时钟。每个独立 Turn 新建预算，未来子执行复用根预算。
- remaining_seconds() 返回非负秒数。take_decision() 在发出请求前同步检查期限和次数，成功才加一并返回从 1 开始的编号。has_decisions 属性只读，不扣次数。tool_deadline() 返回总截止时间和本次尝试截止时间中的较早者，到期禁止启动新尝试。
- 定义 AgentTimeoutError，错误码 AGENT_TIMEOUT。将 IterationLimitError 从 loop.py 移到 harness.py，保留 MAX_ITERATIONS_EXCEEDED。同步更新 loop.py 与 executor.py 的导入，避免反向依赖。08.2 才替换旧循环的局部计数。

### 先算清楚，再接入

从接收执行的时刻算起，假定总时限为 10 秒。第 8 秒开始一个单次上限 5 秒的工具，最多还有 2 秒。重试额度为 2 不会延长任何期限。若第 9 秒出现可恢复错误，退避会继续消耗这 1 秒。若到第 10 秒仍未完成，由整轮超时收尾。

预算对象只计算和准入，无法自行中断正在等待的 HTTP 请求。08.2 在执行器里用异步超时范围中断在途工作，清理和终态写入放在超时范围外。到期时避免内外两个定时器争用同一截止点，工具时限严格早于总时限才启用局部超时。保持用户取消和模型自身超时的不同语义。

### 08.1 验收通过

在 apps/api 使用 `uv run --locked --offline python -` 运行临时检查，未请求模型或访问数据库。

- 默认配置、最小正值、零重试和冻结校验通过。21 个无效输入被拒绝，包含负数、越界的零、类型错误、非有限浮点数与未知字段。
- 同一事件循环内 32 个协程共享 3 个名额，成功编号为 1、2、3，其他 29 个收到 MAX_ITERATIONS_EXCEEDED，独立预算从 1 开始。同步检查和扣减只保证当前单事件循环内不会在中途切换协程。
- 总时限 60 秒，工具上限 10 秒。模拟已用 58 秒，连续计算剩余时间从约 2 秒降至 1.953 秒，工具截止点始终与整轮相同。真实等待超过 80 ms 的短预算后，剩余为 0，决策和工具申请都抛出 AGENT_TIMEOUT，计数不变。
- 磁盘上的 loop.py 原有同名异常仍存在，已移除并将 executor.py 和 loop.py 都改为从 harness.py 导入。验证三个模块引用同一异常类。只看类名或错误码不能保证 Python 的 except 能匹配。

## 08.2 · 总时限、工具时限与取消传播（已验收）

1. [tasks.py](../../apps/api/src/agent_studio/runtime/tasks.py) 在 submit 去重后、创建后台任务前获取事件循环单调时间。08.2 先使用默认 ExecutionLimits，为每个新 Turn 创建一个 RunBudget 传给 execute_turn。08.4 通过快照获取配置时仍保留最初的起点。
2. [executor.py](../../apps/api/src/agent_studio/runtime/executor.py) 领取执行权后，先检查预算是否已用尽，再用 asyncio.timeout_at 包住配置读取、历史、模型、工具及事件消费。排队与领取执行权的耗时计入预算，领取本身仍在超时作用域外。普通无工具分支也申请一次决策。保留 aclosing，离开超时范围后调用 finish_turn。仅运行中的 Turn 可写入 timed_out。
3. [loop.py](../../apps/api/src/agent_studio/runtime/loop.py) 用共享 take_decision 取代局部 range 计数。最后一次直接回答允许完成，请求工具且无剩余决策则停止。每个工具尝试前调用 tool_deadline，仅当它早于根截止点时启用局部定时器。工具超时通过已有 tool_error 回填，外部 CancelledError 继续向上传播。
4. 区分 AGENT_TIMEOUT、MODEL_TIMEOUT、TOOL_TIMEOUT 和用户取消。订阅断开只停止读取。工具尝试耗时含内部多次 HTTP 操作，HTTP 客户端的超时仍可更早触发。

### 08.2 实测

在 apps/api 使用 `uv run --locked --offline --env-file ../../infra/.env python -u -` 执行一次性验收。uv 离线只约束依赖解析。临时修改只对验收进程生效，开发服务的默认超时未变。

- 真实方舟两次 HTTP 200。将工具时限临时设为 50 ms，npm 查询约 61 ms 后完成取消和清理。下一次模型请求收到原 ID 对应的 TOOL_TIMEOUT，模型说明没有查到版本，Turn 正常完成。655 + 729 = 1384 Token，19 个事件，2 个决策流、2 个 SDK 客户端和 3 个 HTTP 客户端均已关闭。
- 隔离库配合本机受控 HTTP 和 SSE 服务，使用实际 SDK、执行器和任务管理器。本机直连排除代理对断开观测的影响。10 个场景分别为同批慢工具超时后快工具成功、工具中整轮到期、模型流中整轮到期、模型自身超时、工具与模型流中分别通过取消接口停止、末次预算耗尽、普通对话超时和成功、领取时已过期。检查事件连续、唯一终态、晚写无效、无额外请求、任务表与连接池清空。另测上下文轮数为 2，真实 SDK 请求体仅含系统提示、最近一轮成功问答与本次问题。
- 6 轮 PostgreSQL 行锁竞争，cancelled 胜出 4 次，timed_out 胜出 2 次。每轮仅一条 terminal，终态后 delta 被拒绝。临时验收记录已清理。Studio 的整轮超时提示改为区分 AGENT_TIMEOUT，`pnpm --dir apps/studio run typecheck` 通过。
- 回归修复：决策上限为 1 时，原先时间线虽已标记 limit，仍分发工具一次。恢复 ReplyDone 分支之后、分发之前的 has_decisions 检查，同一输入分发从 1 次降到 0 次。

**面试追问**　为什么实际用时可能略大于配置值？到期时 asyncio 通知任务取消，协程在可取消的位置响应，释放资源和写入终态也需要时间。只把当前超时范围发起的取消转为超时错误，用户取消继续向外传播。

## 08.3-A · 工具许可、失败重试与指数退避（已验收）

1. 在 RunBudget 上创建一个工具信号量。每次尝试先等待许可，再通过 execute_tool_attempt 计算本次时限。排队和退避都消耗整轮时间，退避不占工具许可。
2. ToolSpec 增加默认关闭的只读标识，给两个只读查询显式开启。由注册表根据白名单错误码判断是否可重试。建议先覆盖 TOOL_TIMEOUT 和明确的临时故障（如 502、503、504），普通 4xx、额度耗尽、参数错误、未知工具和写操作不自动重试。
3. 每个调用一次初始尝试，最多额外执行 tool_retries 次。第 n 次重试前等待 min(0.25 × 2 ** (n - 1), 2.0) 秒。剩余时间不足以完成等待时放弃此次重试，保留最后的错误。取消和整轮超时必须穿透等待与执行。

### 实测记录

在 apps/api 使用 `uv run --locked --offline python -` 运行临时验收。未调用方舟，未操作数据库。原实现从工具参数模型读取 tool_retries，两个已注册工具均在参数校验前触发 AttributeError。改为读取 budget.limits.tool_retries 后，非法参数按预期返回 TOOL_INVALID_ARGUMENTS。用构造的单次决策调用真实 npm，Vue 3.5.48 查询一次成功，按原 ID 回填一条结果。

- 本机回环 HTTP 服务配合实际注册表和 httpx2 验证故障。额外次数 0、1、2 对应最多 1、2、3 次尝试。503 → 504 → 200 恢复成功，504 → 404 立即停止。超时后第二次成功，写操作遇到 503 只请求一次。普通 403、配额耗尽、404、500 均不重试，参数错误与未知工具没有发 HTTP 请求。
- 连续 503 实测 5 个退避间隔约为 0.266、0.500、1.000、2.015、2.016 秒。实际等待含事件循环唤醒延迟。单许可下 A 首次失败后，B 在 1.634 ms 时已完成，A 在 252.004 ms 时再次开始。短间隔使用 perf_counter 测量，截止时间仍使用事件循环时钟。
- 等待许可、HTTP 请求中、退避期间三个位置分别取消，均向上传播且许可可重新获取。剩余约 174 ms 时不等待 250 ms，保留最后一次错误。截止后不再分发。在途 HTTP 遇到根超时停止，慢连接已关闭。

**面试追问**　一次工具调用为什么可能产生多个 HTTP 请求，却只该回填一条结果？重试属于同一个模型调用 ID 的内部尝试。模型收到最终结果，重试次数和耗时可单独记录在执行时间线上。

## 08.3-B · TaskGroup、结果顺序与数据库安全（待手写）

1. 将 [loop.py](../../apps/api/src/agent_studio/runtime/loop.py) 中单个调用的执行与步骤上报提取成协程。每个子任务接收 index 和 call，共享 budget 和 registry，返回一个工具结果。子任务不修改 messages，不在外层重复申请许可。
2. 用 asyncio.TaskGroup 为同批调用创建任务，按原顺序保存任务引用。退出任务组后用 zip(..., strict=True) 配对原调用和任务，按原 ID 回填。预期的工具失败保留为结果，整轮超时在任务组边界用 except* 识别并还原为 AgentTimeoutError。
3. [executor.py](../../apps/api/src/agent_studio/runtime/executor.py) 的 record_step 每次通过 session_factory 打开独立短会话，复用 append_progress 的事务与行锁。禁止并发操作同一 AsyncSession。若 Turn 已结束，停止同组其余工作，不能因子任务单独收到 CancelledError 而误以为整组已取消。
4. 用同一对快慢请求验证并发上限 1 和 2，检查实际重叠时间、结果 ID、事件序号、部分失败、整组取消、唯一终态与连接归还。08.4 再接草稿配置与时间线。
