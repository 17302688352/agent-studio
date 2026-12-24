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

## 07.3 · 流式工具调用与分片组装（待手写）

本机 openai 3.74.1 的 ChatCompletionChunk 已用手工构造的交错分片核对字段，未实测方舟的分片形状和 Schema 接受情况。单次请求保持单 choice，每次新决策建立独立缓冲区。按 delta.tool_calls 中的 index 分桶，按出现顺序拼接 arguments。后续分片的 id、name 可以为空，不能覆盖已有值。流结束后按 index 排序并保留 tool_call_id。缺失身份信息、重复 ID 或结束原因与工具分片不一致时拒绝执行。

在 tools/calls.py 实现组装器，在 chat.py 将一次模型决策与原有文本流接口分开。工具分支允许空正文，需继续读取无 choices 的用量分片。工具请求仅作为内部事件交给下一步的 Loop。完整参数仍交由注册表解析和校验。普通 SSE 保留原有 ReplyDelta 和 ReplyDone 契约。

### 后续接入点

[chat.py](../../apps/api/src/agent_studio/chat.py) 目前只收文本且要求非空回答，纯工具调用需有独立的决策结果。[executor.py](../../apps/api/src/agent_studio/runtime/executor.py) 继续管理一个 Turn 的生命周期。模型一次结束、工具一次完成都不能单独触发 Turn 完成。中间工具消息仅用于本轮，历史仍按成功问答裁剪。
