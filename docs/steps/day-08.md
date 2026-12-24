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

## 08.2 · 总时限、工具时限与取消传播（待手写）

1. [tasks.py](../../apps/api/src/agent_studio/runtime/tasks.py) 在 submit 去重后、创建后台任务前获取事件循环单调时间。08.2 先使用默认 ExecutionLimits，为每个新 Turn 创建一个 RunBudget 传给 execute_turn。08.4 通过快照获取配置时仍保留最初的起点。
2. [executor.py](../../apps/api/src/agent_studio/runtime/executor.py) 领取执行权后，先检查预算是否已用尽，再用 asyncio.timeout_at 包住配置读取、历史、模型、工具及事件消费。排队与领取执行权的耗时计入预算，领取本身仍在超时作用域外。普通无工具分支也申请一次决策。保留 aclosing，离开超时范围后调用 finish_turn。仅运行中的 Turn 可写入 timed_out。
3. [loop.py](../../apps/api/src/agent_studio/runtime/loop.py) 用共享 take_decision 取代局部 range 计数。最后一次直接回答允许完成，请求工具且无剩余决策则停止。每个工具尝试前调用 tool_deadline，仅当它早于根截止点时启用局部定时器。工具超时通过已有 tool_error 回填，外部 CancelledError 继续向上传播。
4. 区分 AGENT_TIMEOUT、MODEL_TIMEOUT、TOOL_TIMEOUT 和用户取消。订阅断开只停止读取。工具尝试耗时含内部多次 HTTP 操作，HTTP 客户端的超时仍可更早触发。

在本地用 asyncio.sleep 演示了两层 timeout_at 和 task.cancel 三条控制流，均先进入 finally 清理。仅局部超时后可继续。尚未在实际 Runtime 验证。下一次在隔离库检查停止后没有新增调用、任务和连接释放、终态唯一、工具回填与上下文裁剪。
