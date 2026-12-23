# D05 · Studio 工作区

| 步骤 | 交付内容 |
| --- | --- |
| 05.1 | 工作区、Agent 列表和基本信息，已验收 |
| 05.2 | 双栏编辑器、模型选择、Prompt、生成参数、草稿保存与冲突处理，已提交 `0b1460b` |
| 05.3 | 学习者手写草稿调试接口，校验修订号，在模型请求前结束数据库读取事务，已提交 `9375181` |
| 05.4 | 接入真实 SSE 调试，展示修订号、模型、耗时与 Token，已确认并提交 `1c13318` |
| 05.5 | 全链路验收，保留首批问题、预期和实测表现，已确认并提交 `75b4a7b` |

## 05.1 · 从页面跟到接口

在根目录分别运行 `pnpm dev:api` 与 `pnpm dev:studio`。打开 [Agents](http://127.0.0.1:5176/agents)。开发服务通过 Vite 代理转发同源 /api 和 /health 请求。

1. [main.ts](../../apps/studio/src/main.ts) 加载主题和路由。[AppShell.vue](../../apps/studio/src/app/AppShell.vue) 负责侧栏、窄屏导航、运行环境与 API 状态。原模型调试页独立保留在 [/debug](http://127.0.0.1:5176/debug)。
2. [AgentList.vue](../../apps/studio/src/features/agents/AgentList.vue) 根据 URL 的 page 和 page_size 获取分页数据。默认每页 10 条。切页或卸载时取消旧读取。末页归档后若页码失效，回到最后一个有效页。
3. [AgentForm.vue](../../apps/studio/src/features/agents/AgentForm.vue) 共用创建与编辑校验。创建成功打开 /agents/:id，按 id 重新读取基本信息。修改时带上读取时的 revision。表单提交中禁止重复提交。
4. [SDK](../../packages/sdk/src/agents.ts) 通过 @agent-studio/sdk/agents 导出业务请求函数，复用生成的 OpenAPI 声明。[HTTP 层](../../packages/sdk/src/http.ts) 处理 JSON、取消信号和错误状态。Vue 组件负责交互反馈。
5. [主题](../../apps/studio/src/styles/theme.css) 统一语义色和 TDesign 按钮。桌面显示时间与修订号，窄屏优先保留名称与修订号。列表数字 r2 表示第二次修订，不能据此推断发布状态。

### 验收记录

- Chrome 对接真实 FastAPI 和开发库。空白、101 字名称无法提交。创建 201，打开详情 GET 200，修改 PATCH 200。第二个页面携带旧修订号触发冲突，仍可复制未保存内容。
- 通过 ?page_size=1 使用两条真实数据验证上一页、下一页。浏览器离线时出现重试入口，恢复后数据重新加载。归档取消后记录仍可见，确认后 POST 200，刷新后仅保留原有的依赖升级助手 r2。超出范围的页码自动回到第一页。
- 仅创建一条临时 Agent，已逻辑归档。没有改动原 Agent 或调用方舟。未清空用户数据库，零条记录的空状态未在真实库实测。
- 桌面和 390px 窄屏检查布局与导航，320px 实测无横向溢出。根目录执行 `pnpm --dir apps/studio run build`，vue-tsc 与 Vite 均通过。

### 05.1 工作区视觉改版

首版提交为 `831c874`。新版保留了真实请求与 TDesign 表单，用画廊和列表呈现同一批数据。侧栏、快速前往、编辑器和未来能力库的关系见[界面与导航](../studio-design.md)。

使用现有的一条 Agent 在浏览器检查了桌面、窄屏、切换视图、侧栏收起、模块查找和示例预填，取消创建，未写入数据库。类型检查与生产构建通过。新版多条画廊及空库未用真实数据重验。

### 面试追问

为什么翻页要取消旧请求，写入还要校验 revision？翻页在客户端取消旧读取，可以避免迟到的结果替换新页面。写请求到达服务器后，客户端中止等待也可能已经完成提交。数据库仍需通过条件 UPDATE 保证并发安全。

## 05.2 · 草稿编辑与版本冲突

在智能体列表点击封面进入 [AgentEditor.vue](../../apps/studio/src/features/editor/AgentEditor.vue)。宽屏自动收起侧栏，编辑区和预览区独立滚动。可用宽度不超过 820px 时切换为配置和预览两个视图，保留同一份输入。名称旁的铅笔可修改基本信息。

- [SDK](../../packages/sdk/src/agents.ts) 使用 OpenAPI 生成的模型，提供模型列表、草稿读取和完整 PUT 保存。前端只保存 model_key。首次创建默认选择第一个可用模型，提示词留空，最大输出预设 1024，明确保存前不写库。
- [useAgentDraft.ts](../../apps/studio/src/features/editor/useAgentDraft.ts) 区分已保存快照、当前输入、冲突时读回的最新快照。并行加载后核对基本信息和草稿 revision。修改基本信息会递增共享修订号，本地未保存的草稿继续保留。
- [DraftPreview.vue](../../apps/studio/src/features/editor/DraftPreview.vue) 提供开场外观和当前 PUT 请求体预览。独立模型调试页仍调用 /api/chat/stream。05.3 将按指定修订号读取草稿，05.4 再让编辑器发送调试请求。
- Ctrl/Cmd + S 显式保存。专注编辑支持 Esc 返回。页面内离开可选择保存并离开、继续编辑或放弃修改。浏览器刷新使用 beforeunload 提醒，未保存内容不持久化到本地。

### 浏览器实测

用临时智能体完成真实接口验收。空白提示词和 0、2.5、4097 均禁用保存。1 和 4096 可保存，快捷键保存 4096 后刷新读到 r2。两个窗口从 r2 开始，一个将上限改为 2048 并保存到 r3，另一个修改提示词后遇到 409。对比弹窗确认后仍停留在待保存状态，选择保存并离开，另一窗口刷新读到 r4，提示词与 2048 同时保留。

接着将本地上限改为 1536，先更新描述到 r5，再从 320px 的预览页保存草稿到 r6。验收对象已归档，原有依赖升级助手仍为 r2。独立调试页检查了示例、事件流和窄屏运行详情，未请求付费模型。根目录执行 `pnpm --dir apps/studio run build` 通过。

### 面试追问

为什么收到 409 不能直接换新 revision 重试？PUT 会覆盖完整草稿。若只替换修订号，另一个窗口刚修改的 Token 上限也会被旧值覆盖。编辑器以原始快照为基准，仅把本地改过的字段带到最新版本。若同一字段两边都有修改，用户比较后选择保留本地或放弃。Prompt 按整段处理，不做逐行合并。确认保留只更新编辑内容，用户再次保存时仍由数据库检查 revision。

## 05.3 · 基于已保存草稿的单轮流式调试（已验收）

目标为 `POST /api/agents/{agent_id}/debug/stream`。请求体只包含 revision 和 question。revision 用于确认当前保存的草稿，开发库不保存历史草稿。已开始的运行使用读取时的配置。

| 阶段 | 实现与验收目标 |
| --- | --- |
| A · 运行快照 | 复用 get_agent_draft，短事务读出同一行的 revision 与 draft。先校验资源、版本、草稿和模型，再生成不含凭据的不可变配置。用真实数据库检查成功、过期和读事务结束，不调用方舟 |
| B · 模型与 SSE | 让既有流式调用接受本次模型、系统提示词和输出上限。保留独立调试默认行为，复用取消和错误处理 |
| C · 注册与验收 | 流开始前完成业务校验，响应标识实际修订号。核对 HTTP 错误、SSE 事件和 OpenAPI，获授权后用真实模型验收 |

前端编辑器接入见下文 05.4。

### A · 真实数据库验收通过

在仓库根目录用 `uv run --locked --offline --directory apps/api python -` 从标准输入执行一次性检查，使用应用的引擎和 Session 工厂，并在该引擎上监听事务与连接池事件。用 `git diff --check` 检查已跟踪文件的改动，未发现空白错误。

在本地 PostgreSQL 直接查询「依赖升级助手」，将查询结果和服务端模型配置与 `prepare_debug_snapshot` 的返回值逐项比对。Agent ID、revision 2、由 ark-default 解析的模型 ID、115 字符的完整系统提示词和 max_tokens 1024 均匹配。快照拒绝字段赋值。传入 revision 1 触发 `AgentRevisionConflictError`。HTTP 状态码留到 C 验收。

在 Session 仍打开时观察 SQLAlchemy 事件。成功路径经过 checkout → begin → commit → checkin，冲突路径经过 checkout → begin → rollback → checkin。两次退出后 `in_transaction()` 均为 False，独立验收连接池的借出数均为 0。后续查询复用了同一 PostgreSQL 后端连接。全程只读，未调用模型。

### B · 模型请求体验收通过

学习者在 [chat.py](../../apps/api/src/agent_studio/chat.py) 中给 `build_payload` 增加系统提示词与可选输出上限，给 `stream_reply` 增加模型选择和配置透传。通过 `uv run --locked --offline --directory apps/api python -` 在本地拦截 httpx2 发送前的 SDK 请求体，未向方舟发送请求。

| 场景 | 实际请求 |
| --- | --- |
| 独立调试 | 默认模型、原 27 字符提示词，省略 max_tokens |
| 依赖升级助手 revision 2 | 模型 ID 与快照一致、115 字符提示词与数据库全文一致、max_tokens 为 1024 |

两者均包含原问题、stream 为 true 和 stream_options.include_usage 为 true。因当前两者模型相同，额外在本地传入不同模型名，确认覆盖生效。

### C · 注册路由与验收

从 main.py 提取 [chat_http.py](../../apps/api/src/agent_studio/chat_http.py)，避免 agents/router.py 反向导入应用入口。普通聊天与 Agent 调试共用 `sse_response(events, headers=...)`。它接收异步生成器，负责事件编码、安全错误提示、关闭生成器和 SSE 响应头。现有关闭用例改为直接传入生成器。

- `uv run --locked --offline --directory apps/api python -m scripts.export_openapi --check` 通过，提取公共代码未改变原有接口契约。
- `uv run --locked --offline --directory apps/api python -m pytest -q tests/test_chat_sse.py::test_closing_sse_closes_business_generator` 通过，提前关闭 SSE 时业务生成器也关闭。

[agents/router.py](../../apps/api/src/agent_studio/agents/router.py) 先 await 运行快照，再创建事件流。成功响应通过 X-Agent-Revision 标识实际修订号。学习者已验收旧版本 409 和真实模型流式响应。在根目录运行 `pnpm api:generate` 与 `pnpm api:check` 均通过。

通过 `uv run --locked --offline --directory apps/api python -` 一次性核对 16 种错误响应。对本地 8200 发出 13 个请求，覆盖版本冲突、2000 字与最大合法版本进入业务分支、空白、超长、非法版本、额外配置、缺字段、非法及不存在的 ID。另用真实 PostgreSQL 外层事务、保存点和 ASGI 入口验证未保存草稿 409、已归档 404、模型不可用 503。16 项均为 JSON，回滚后临时记录数为 0。未重复调用模型。

面试时可以解释为什么业务校验要在创建 SSE 响应之前完成。响应头发出后 HTTP 状态码已经确定。提前校验可以用明确的 HTTP 错误阻止无效调用，流中的模型故障则通过 error 事件交给前端。

## 05.4 · 编辑器单轮调试（已确认）

- [AgentEditor.vue](../../apps/studio/src/features/editor/AgentEditor.vue) 管理草稿与冲突。[DraftPreview.vue](../../apps/studio/src/features/editor/DraftPreview.vue) 保留开场山景与草稿 JSON，加入问题输入、保存并发送、停止、回填与清空。切换视图时保留输入和本次结果。
- [chat-stream.ts](../../apps/studio/src/chat-stream.ts) 根据调试目标选择端点。Agent 模式仅提交 question 和 revision，按 X-Agent-Revision 核对本次版本。[use-debug-run.ts](../../apps/studio/src/use-debug-run.ts) 复用计时、事件消费与取消。组装问题时不携带上一轮消息。
- [DebugReply.vue](../../apps/studio/src/features/editor/DebugReply.vue) 使用 markdown-it 渲染，禁用原始 HTML 和图片加载，链接仅接受 HTTP(S)。完成状态可展开查看模型、首段、Token 和结束原因。

运行 `pnpm --dir apps/studio build`，类型检查与生产构建通过。Edge 实测桌面和 390 × 844 窄屏、调试和 JSON 切换、修改输出上限后显示保存并发送、恢复配置、一次真实请求、展开详情及回填问题。未保存测试改动，数据库仍为 r2。没有额外付费请求验证停止和保存后发送，也未触发浏览器双窗口调试冲突。

### 真实样本

输入为「Vue 2 项目升级到 Vue 3 前，优先检查哪三项风险？请用三个短句回答。」预期覆盖依赖生态、破坏性 API、工具链，控制为三个短句。依赖升级助手 r2 实际覆盖三项，使用编号、代码和加粗，但回答偏长且另附说明，格式约束未完全满足。模型 deepseek-v4-1-flash-economy-261017，首段 4375 ms，总耗时 6.50 s，输入 124、输出 391、合计 515 tokens，结束原因 stop。本次为单样本观测，不能代表稳定性能。

## 05.5 · 综合验收与首批评测样本

### 证据与范围

| 验收点 | 证据 |
| --- | --- |
| 列表、创建、修改、归档、加载失败恢复 | 沿用 05.1 实际操作 |
| 刷新后读回配置、并发保存冲突和离开保护 | 沿用 05.2 的双窗口操作。空白输入在请求校验阶段拦截 |
| 读取指定修订、及时归还连接、异常分流 | 05.3 的事务观察、接口边界和契约检查 |
| 从编辑器到方舟并返回 SSE | 05.4 用户确认。保留一次真实请求作为观察样本，不重复消费额度 |
| 浏览器端凭据边界 | 在根目录使用 `uv run --locked --offline --directory apps/api python -` 只在内存比较当前方舟密钥，Studio 源码 30 个文件、已有构建产物 13 个文件、SDK 源码 3 个文件均无匹配。此次只检查该密钥字面值 |
| 流式调用回归 | `pnpm test:studio` 通过 16 项，含本次新增的请求字段与响应版本、版本不符时取消读取、409 不自动重试。使用本地响应验证传输行为，不计入模型评测 |

### 如何阅读评测样本

[dependency-upgrade.json](../evals/dependency-upgrade.json) 中每条问题独立发送。用稳定 ID 对齐不同运行，用 expected 逐项判定，observation 为 null 表示未运行。已用 Node 读取 JSON，确认四个 ID 唯一、每条有问题与预期、唯一真实样本的用量加总一致。保留的是回答摘要和人工判断，未留存原始 SSE。提示词摘要值来自验收时仍为 r2 的草稿，便于核对配置，不能还原历史草稿。

| ID | 验证目标 | 05.5 结果 |
| --- | --- | --- |
| upgrade-01 | 覆盖三类风险，严格遵循三个短句 | 执行正常，内容通过，格式未通过。属于观测后整理的开发样本 |
| upgrade-02 | 能否区分实时查询与已有知识 | 待运行。D07 加入 npm 工具后对照实际工具返回，避免写死易变化的版本号 |
| upgrade-03 | 信息不足时主动澄清 | 待运行 |
| upgrade-04 | 从给定记录提取稳定版，严格控制输出 | 待运行 |

下一次比较前固定问题、判断标准、模型与输出上限，只改变一个因素，例如系统提示词。已用于调试的题目不放入 D18 留出集。避免用这一次请求估算整体通过率。

### 面试复盘

**怎样解释一次请求正常结束，但业务验收仍有失败项？** HTTP 200 说明流式响应已开始，done 记录了服务端完成事件，stop 是模型的结束原因。三者均不判断业务内容。upgrade-01 的回答覆盖了三类风险，但末尾加了说明，违反了格式要求。应保留问题和判定依据，改动 Prompt 后对比结果。

**修订号、幂等请求 ID 和事件序号分别解决什么问题？** revision 确认使用哪份配置。同一版本可以接受多个不同问题，不能用它去重。D06 要用请求 ID 识别同一会话内的重复提交，用轮内事件序号定位已消费的进度。浏览器重新订阅时不应重新调用模型。

### 进度复估

D01～D05 的计划交付项已覆盖，保留 20 天目标与全部 P0。剩余 15 个计划学习日按每天 6～8 小时约为 90～120 小时。没有逐日工时记录，暂按计划天数估算。D06 优先验收会话隔离、幂等和历史裁剪，再接 UI。D09 复估取消、补读与执行控制进度。
