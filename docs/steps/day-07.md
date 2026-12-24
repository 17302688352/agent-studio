# D07 · 从模型调用到 Agent Loop

目标是在一次 Turn 内跑通「查 Vue 的 npm latest，再查这个版本的 GitHub 变更，列出两条修复并给出处」。还要能直接回答无需工具的问题。沿用 [D06](day-06.md) 的建轮、执行权、事件补读、取消和唯一终态。

| STEP | 预计时间 | 交付和验收 |
| --- | --- | --- |
| 07.1 依赖查询工具 | 1.5 h | 从 D02 实验提取两个本地只读工具。验证包名、版本、来源、查询时间和精简证据 |
| 07.2 注册与分发 | 1 h | 从同一参数模型生成 JSON Schema、校验模型入参；只调用已注册且允许使用的工具，非法参数不发 HTTP |
| 07.3 流式工具调用 | 1.5 h | 按 index 拼接工具分片，保留调用 ID。完整接收后校验，允许纯工具决策没有正文 |
| 07.4 有界决策循环 | 2 h | 保留 assistant.tool_calls，逐个用 tool_call_id 回填，再次请求模型。普通回答、证据不足、预算用尽和取消都可退出 |
| 07.5 接入 Studio 与验收 | 1 h | 助手实现时间线。展示工具名、耗时、摘要和出处。核对模型决策数、工具次数、Token 和唯一终态 |

合计约 7 小时。D07 先串行执行同批工具，按调用 ID 对应结果。每次请求模型前检查决策次数。D08 统一接入 Harness 的总时限、并发、超时、重试和配置。D11 复用查询能力接入 MCP。

## 07.1 · 真实依赖查询工具（已验收）

在 apps/api 使用 `uv run --locked --offline python -`，经标准输入执行临时 httpx2 探测。uv 离线只约束环境解析，以下均为真实 HTTP GET。2026-12-24 04:17 UTC 的本次观察如下。未使用方舟。

| 来源 | HTTP | 本次响应 | 观测耗时 |
| --- | --- | --- | --- |
| [npm vue](https://registry.npmjs.org/vue/latest) | 200 | vue 3.5.48 | 1025 ms |
| [npm vite](https://registry.npmjs.org/vite/latest) | 200 | vite 8.4.5 | 1049 ms |
| [Vue Release](https://api.github.com/repos/vuejs/core/releases/tags/v3.5.48) | 200 | tag 正确，正文引导阅读 CHANGELOG | 1370 ms |
| [Vite Release](https://api.github.com/repos/vitejs/vite/releases/tags/v8.4.5) | 200 | tag 正确，正文包含具体变更 | 1307 ms |
| [Vue 固定 tag 的 CHANGELOG](https://raw.githubusercontent.com/vuejs/core/v3.5.48/CHANGELOG.md) | 200 | 170923 字节，3.5.48 章节后接 3.5.47 | 1818 ms |

latest 随时间变化。用本表中的固定版本复核解析逻辑，工具实际查询时以本次 npm 响应为准。耗时仅代表这一次网络请求。

### 手写范围

在 `apps/api/src/agent_studio/tools/dependencies.py` 复用 [D02 参数模型和异步请求思路](../../apps/api/scripts/ark_tool_call.py)，保留原脚本。使用 NpmLatestArgs 和 GithubReleaseArgs 拒绝额外字段，包名仅允许 vue、vite。第一版只支持三段数字稳定版。仓库映射由服务端维护，外部返回内容作为数据，不能据此访问任意 URL。

1. get_npm_latest 核对响应 name，返回 package、version、source、queried_at。使用带时区的 UTC 时间。
2. get_github_release 按映射和精确 tag 查询 Release，核对 tag_name，保留 html_url、published_at。Vite 读正文，Vue 读取固定 tag 的 CHANGELOG，按二级标题截取对应版本，保留该段内的三级标题。提取少量变更条目，返回实际证据链接和查询时间。
3. 查不到目标 tag 或章节时保留明确的缺失信息。禁止改用别的版本。工具只返回结构化结果，不接数据库、模型或 SSE。

### 07.1 验收与复盘

在 apps/api 用 `uv run --locked --offline python -` 通过标准输入运行定向检查。直接调用 [dependencies.py](../../apps/api/src/agent_studio/tools/dependencies.py)，观察 httpx2 返回的原始内容，再独立对照工具输出。2026-12-24 05:34 UTC，正常路径 6 次 GET 全部返回 200。未调用方舟。

| npm 包及版本 | GitHub 对照 | 原始条目数 | 返回条目数 | 整份工具结果 JSON 字节数 |
| --- | --- | ---: | ---: | ---: |
| vue 3.5.48 | [版本日志](https://raw.githubusercontent.com/vuejs/core/v3.5.48/CHANGELOG.md) | 18 | 5 | 1491 |
| vite 8.4.6 | [本次 latest](https://github.com/vitejs/vite/releases/tag/v8.4.6) | 12 | 5 | 1369 |
| vite 8.4.5 | [固定旧版本](https://github.com/vitejs/vite/releases/tag/v8.4.5) | 19 | 5 | 1358 |

核对 npm 名称、版本、精确 tag、发布时间、Release 地址、证据来源、UTC 查询时间和变更内容。初版章节提取函数可用，但调用方直接返回 170923 字节的 Vue 全文。接入提取后，保留目标版本下的三级标题，仅取前 5 条列表项，每条最多 300 字符。该上限只减少模型输入，下载量没有变化。

15 组不合法参数由 Pydantic 拒绝，未发送网络请求。真实查询 Vue v0.0.99999 返回 HTTP 404，目前由 httpx2 抛出 HTTPStatusError。额外通过本地替换响应验证包名或标签不一致时拒绝，缺失目标章节返回空列表，350 字符条目截成 300 字符。无需数据库迁移或变更 OpenAPI。

**面试追问**　为什么不直接查 GitHub 最新发布？两次实测间 Vite 的 npm latest 从 8.4.5 更新到了 8.4.6。将第一次查到的版本传给第二个工具并校验标签，能让结论和证据指向同一版本。Release 存在也不保证它包含具体变更。

## 07.2 · Tool Registry、Schema 校验与分发（已验收）

在 `apps/api/src/agent_studio/tools/registry.py` 定义 ToolSpec 和 ToolRegistry，在 `tools/__init__.py` 提供 build_tool_registry() 组装两个本地工具。每个注册表只包含本次允许使用的工具。definitions() 从同一份参数模型生成模型可见的 JSON Schema，execute(name, arguments) 仅在注册表内查找，用 model_validate_json 校验完整参数字符串，成功后 await 对应 handler。

重复注册是开发配置错误，立即抛 ValueError。运行时区分未知工具、参数错误、来源 404、上游失败和数据不匹配。返回可序列化的结构化结果，不把原始异常、凭据或堆栈传给模型。空 changes 表示没有可核对的条目。07.3 再解析流式分片，07.4 由循环处理调用 ID 和回填。

### 07.2 验收与复盘

在 apps/api 用 `uv run --locked --offline python -` 通过标准输入执行临时验收。直接调用 [build_tool_registry](../../apps/api/src/agent_studio/tools/__init__.py) 和 [注册表](../../apps/api/src/agent_studio/tools/registry.py)。没有请求方舟或改变 HTTP 契约。

- 两个定义均可 JSON 序列化，parameters 等于对应的 model_json_schema()。命名类型别名 PackageName 的枚举位于 $defs，package 通过 $ref 引用。检查了必填字段、版本正则及额外字段限制。仅在另一张临时注册表中新增带数值上下限的工具，确认动态 Schema 和实际调用都生效。重复名称抛 ValueError，原绑定未改变。
- 10 组错误 JSON 或非法参数和 1 个未开放工具都未发出 HTTP 请求。未知工具优先返回 TOOL_NOT_FOUND。
- 2026-12-24 05:59 UTC，通过 execute 将 npm 的实际版本传给 GitHub 工具。Vue 3.5.48、Vite 8.4.6 共 5 个 GET 返回 200，精确标签匹配，各返回 5 条变更。Vue v0.0.99999 的真实 404 映射为 TOOL_DATA_NOT_FOUND。
- 临时进程内注入读超时、连接失败、503 和包名不符，分别得到 TOOL_TIMEOUT、TOOL_UNAVAILABLE、TOOL_UPSTREAM_ERROR、TOOL_INVALID_RESPONSE。未泄漏原始错误内容。取消与未预期的 RuntimeError 均向外传播。

**面试追问**　模型看不到某个工具时，为什么执行前还要检查？模型可以生成列表外的名字。definitions 和 execute 共享本次允许的注册表，前者描述可选工具，后者决定能否实际执行。

## 07.3 · 流式工具调用与分片组装（已验收）

单次请求保持单 choice，每次新决策建立独立缓冲区。按 delta.tool_calls 中的 index 分桶，按出现顺序拼接 arguments。后续分片的 id、name 可以为空，不能覆盖已有值。流结束后按 index 排序并保留调用 ID。缺失身份信息、重复 ID 或结束原因与工具分片不一致时拒绝执行。

在 tools/calls.py 实现组装器，在 chat.py 将一次模型决策与原有文本流接口分开。工具分支允许空正文，需继续读取无 choices 的用量分片。工具请求仅作为内部事件交给下一步的 Loop。完整参数仍交由注册表解析和校验。普通 SSE 保留原有 ReplyDelta 和 ReplyDone 契约。

### 真实请求拆解

在 apps/api 通过 `uv run --locked --offline python -` 运行临时验收，传入注册表的两个工具定义，模型 deepseek-v4-1-flash-economy-261017。传输层限制为一次方舟请求，无 SDK 自动重试。2026-12-24 06:56 UTC，方舟返回 HTTP 200，接受含 $defs 和 $ref 的定义。下面的序号从 1 开始，指 SDK 产出的 chunk。

| 分片序号 | 观察到的数据 |
| --- | --- |
| 13 | index 0、调用 ID、get_npm_latest，参数为空串 |
| 14～20 | 依次收到 `{"`、`package`、`": `、`"`、`vue`、`"`、`}`，均没有重复携带 ID 和工具名 |
| 21 | finish_reason 为 tool_calls，包含本次用量。输入 603，输出 73，总计 676 |

调用方只收到一个 ToolCallsReady。将 `{"package": "vue"}` 传给注册表，实际请求 npm 得到 vue 3.5.48。临时脚本在内存中把 assistant.tool_calls 的 id 和 tool.tool_call_id 配对，得到 system → user → assistant → tool。没有第二次请求，也没有模型生成的最终回答。尚未改动线上 Turn 执行器。

### 边界与兼容性

- 复现一个 index 收到两个不同 ID 时原缓冲区被覆盖的问题。修复后拒绝冲突 ID，忽略后续空 ID，空白身份与重复调用 ID 同样被拒绝。
- 单独用临时的本地 HTTP 传输和真实 SDK 解析 14 组受控流，含交错的两个同名调用、逆序分片、工具名分段、纯工具、混合文本、尾部独立用量和缺失用量。9 组无效流被拒绝，所有流关闭。参数 JSON 未闭合时由注册表返回 TOOL_INVALID_ARGUMENTS，避免错误请求外部工具。真实请求未覆盖多工具和独立尾部用量，两者由本地流验证。
- 在 apps/api 执行 `uv run --locked --offline pytest -q tests/test_stream_reply.py tests/test_chat_sse.py`，25 项通过。普通 SSE 入口保持原协议。

## 07.4-A · 执行工具与回填消息（已验收）

沿用同一条 Turn，只在内存的 messages 列表扩展本次决策历史。[append_tool_results](../../apps/api/src/agent_studio/runtime/loop.py) 将一个 ToolCallsReady 还原为 **一条** assistant 消息，再通过 registry.execute 顺序执行，逐个追加 tool 消息。参数保留原始字符串，结果用 json.dumps(..., ensure_ascii=False) 序列化一次，成功和可预期失败都按原 ID 回填。若本次决策有前置正文，保留在 assistant.content，不能与最终回答混淆。

在 apps/api 用 `uv run --locked --offline python -` 从标准输入执行临时验收。手工构造 ToolCallsReady，调用实际注册表并观察 HTTP 响应。没有调用方舟，模型自主选择多个工具和收到结果后的回答留待 07.4-B。

- 同一批 get_npm_latest 查询 Vue 3.5.48 和 Vite 8.4.6，均返回 200。消息数从 2 增至 5，call_z、call_a 按原顺序配对。原历史不变，带空格的参数字符串原样保留，结果解析一次得到对象。
- 用这两个版本查 GitHub Release，消息从 5 增至 8。两次均为 403，GitHub 的 /rate_limit 显示匿名 core 额度剩余 0/60。按各自 ID 回填 TOOL_UPSTREAM_ERROR，本轮没有拿到发布说明。
- 另一组先传未知工具、非法参数和有效查询，仅有效项发出 HTTP。下一批混合 GitHub 403 与 npm 200，失败后继续执行，消息数 2 → 6 → 9。空正文和前置中文均按原值保留。

**面试追问**　如何区分 index、id 与 name？index 在一次模型决策内区分交错片段，id 将每个工具结果关联到原调用，name 用来查注册表。同名工具可以在同一次决策中被调用多次。

## 07.4-B · 有界决策循环与 Runtime 接入（已验收）

在 runtime/loop.py 实现 run_agent_loop。每个 Turn 创建一次 messages 和工具定义，每次调用 [stream_decision](../../apps/api/src/agent_studio/chat.py) 重置本次正文。用 aclosing 关闭决策流后再执行工具。每个决策末尾累计一次 usage，缺失任意一次用量时总量标记为未知。只有 ReplyDone 才交付最终正文和累计用量。

本步建议上限为 5 次模型决策。同批两个工具只消耗一次决策。最后一次仍请求工具时直接报告 MAX_ITERATIONS_EXCEEDED，避免执行无法交回模型的工具。最后一次直接回答仍能成功。工具失败回填后允许模型说明证据缺口。

[execute_turn](../../apps/api/src/agent_studio/runtime/executor.py) 继续负责执行权、事件持久化、取消和唯一终态。先只给明确选择的调试 Agent 开放两个只读工具。现有 delta 会直接进入最终回答，因此工具路径暂存每次决策的正文，确认是最终回答再交付，代价是首字延后。其余会话沿用实时流。07.5 再区分过程与回答事件，D08 统一执行预算。

在 apps/api 用 `uv run --locked --offline --env-file ../../infra/.env python -u -` 实测。隔离库创建临时助手、会话和 Turn，通过 TurnTaskManager 调度真实执行器，结束时按 ID 清理。

- 三次方舟请求均 200，输入消息数 2 → 4 → 6，工具请求与回填 ID 逐次匹配。npm 返回 Vue 3.5.48，GitHub 403，模型明确缺少变更证据。累计 676 + 845 + 1009 = 2530 Token（输入 2243，输出 287），与终态一致。35 个事件连续且只有一个终态，正文与落库结果一致。5 个 HTTP 响应、3 个 SDK 客户端及决策流均关闭，连接池借出 0。
- 回放首个真实决策，执行器上限改为 1，得到唯一 failed 终态 MAX_ITERATIONS_EXCEEDED，未新增工具或模型请求。另一次真实决策使用 658 Token，在 npm 请求期间关停任务管理器，得到唯一 interrupted 终态，任务引用和连接释放。

**面试追问**　工具失败时为什么还能完成 Turn？工具失败也是模型可以使用的观测结果。只要还有预算，模型就可以说明证据缺口并结束。达到决策上限且仍需工具时，执行器才以预算错误结束。

## 07.5 · Studio 执行时间线（已验收）

本地在 apps/api/.env.runtime 中设置 `STUDIO_TOOL_AGENT_ID=<调试助手的 UUID>`，也可通过进程环境变量指定。文件已被 Git 忽略。未指定或 ID 不匹配时仍走普通流。当前绑定为开发库的依赖升级助手。D08 再将执行限制移入配置。

### 一次提问的交互

1. Studio 创建 Turn，随后通过 SSE 订阅这条任务。执行器从数据库读草稿和历史，交给 [run_agent_loop](../../apps/api/src/agent_studio/runtime/loop.py)。
2. 模型请求工具时，程序校验参数并查询外部服务。工具成功和失败都会生成一条带原调用 ID 的 tool 消息。模型在下一次决策中才看得到这条结果。
3. 每个模型或工具在开始和结束时各生成一个 step。执行器通过短事务将它写入原有 turn_events 表，与 delta、terminal 共用递增序号和终态保护。记录耗时、单次 Token 和可展示摘要，不存完整参数或工具响应。耗时是本次步骤的实际经过时间，包含消费模型流的时间。
4. 有步骤通道时，正文随 delta 实时显示。若该次决策随后请求工具或达到上限，前端与执行器同步清空本次临时正文，最终回答只含最后一次回答的内容。没有步骤通道的直接调用保留 07.4-B 的缓冲行为。
5. [SDK](../../packages/sdk/src/runtime.ts) 解析事件。[useConversation](../../apps/studio/src/features/editor/useConversation.ts) 按 key 更新节点，断线用事件序号续读。[RunTimeline](../../apps/studio/src/features/editor/RunTimeline.vue) 默认运行时展开、结束时收起，手动操作优先。刷新后历史接口批量加载本页已结束 Turn 的步骤快照，运行中的 Turn 从序号 0 重放。

### 实测和限制

- Studio 依赖升级助手 r2，真实方舟 3 次，单次 734、843、1040 Token，共 2617（输入 2293、输出 324）。npm 查询 Vue 3.5.48 成功，GitHub 403，最终明确没有变更证据。开发库保留这条演示会话，10 个 step、45 个 delta、1 个 terminal。浏览器完成状态、展开节点、来源地址、错误详情、刷新恢复、390 px 和 1440 px 布局已检查。
- 浏览器演示时 GitHub 错误为 TOOL_UPSTREAM_ERROR。后续补充 HTTP 403 且 x-ratelimit-remaining 为 0 的判断，直接调用真实工具确认返回 TOOL_RATE_LIMITED。旧事件保留原记录。当前没有在完整循环内取得成功的 GitHub 发布说明。
- 隔离库额外验证真实上限为 1。方舟一次提出 Vue 和 Vite 两项工具请求，684 Token，程序没有执行它们，唯一终态为 failed。另一轮直接回答用 688 Token，允许完成。两次均无多余调用。结合 07.4-B 和浏览器验收，本次共 9 次方舟请求、7177 Token。隔离库清理后 Agent、Session、Turn、TurnEvent 数量为 6、0、0、0。
- 临时受控决策验证前置正文隔离、工具参数错误、末次回答、两次上限耗尽、历史读取与 after=3 补读，未调用模型。根目录 `pnpm api:generate`、`pnpm api:check`、`pnpm --dir apps/studio run build` 和 `pnpm test:studio` 通过。16 项既有前端测试覆盖基础流解析，时间线通过浏览器与隔离库验证。

**面试追问**　为何事件序号和步骤 key 要分开？序号决定断线后从哪里继续，同一步骤的开始和结束拥有不同序号。key 让界面将这两条记录显示为同一行。工具协议的调用 ID 则负责将结果返回给对应的模型请求。
