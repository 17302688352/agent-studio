# D11 · MCP 双端、运行时和 Studio 完整交付

[实战计划](../../agent-studio-v1-plan.md) · [D10 技能](day-10.md) · [D12 RAG 语料](day-12.md) · [进度](../progress.md)

**复习入口**　先看[用 GitLab 复盘一次完整调用](#用-gitlab-复盘一次完整调用)。11.1～11.6 记录学习时的阶段实现。当前 Studio 的工具权限以 11.9 的关系表为准，HTTP 凭据与握手以 11.10 的 GitLab 实测为准。

本章可跨多个学习日，覆盖 stdio、Streamable HTTP、平台管理和第三方接入。用户问「Vue 的 npm latest 是多少」，Agent 通过 stdio 调用独立服务中的 get_npm_latest，拿到来源可核验的结果。随后把同一条链路扩展到 GitHub 发布记录。保留 D07 本地调用作为对照。

| STEP | 动手内容 | 能观察到什么 | 时间 |
| --- | --- | --- | ---: |
| 11.1 | 画清调用链，构造三条 JSON-RPC 请求 | 方法、ID、元数据、参数和消息边界 | 45 分钟 |
| 11.2 | Python 独立入口，手写 stdio Server 的发现、列举和工具分发 | 在不启动 FastAPI 和模型的情况下查询 npm、GitHub | 90 分钟 |
| 11.3 | 可复用的 asyncio stdio Client | 真实双向调用、并发匹配、超时取消与进程回收 | 90 分钟 |
| 11.4 | 动态工具适配、权限和 Loop 接入 | 同名工具能区分，新工具无需手写 Pydantic 模型，复用现有预算和审计 | 约 2～3 小时 |
| 11.5 | 独立 SDK 双端验证、真实模型与本地工具对照 | 记录协议版本、时间线、耗时、Token、失败分类和释放证据 | 约 1～2 小时 |
| 11.6 | Streamable HTTP 与连接授权 | 与 stdio 共用调用契约，能定位拒绝、超时和断连 | 按实测 |
| 11.7 | PostgreSQL 持久化与管理 API | 连接、工具目录、刷新差异与引用关系可追溯 | 按实测 |
| 11.8 | Studio MCP 管理中心 | 浏览器中可增改、启停、删除、连通测试、刷新和试调 | 按实测 |
| 11.9 | Agent 逐工具绑定、授权与 Skill 联动 | 草稿可恢复，运行时可撤权，时间线能定位真实服务 | 按实测 |
| 11.10 | 第三方服务端到端验收 | 无需修改业务代码，验证真实使用、故障与恢复 | 按实测 |

11.5 已确认 stdio 工具适配和执行链可复用。后五步预计再用 12～17 小时，11.6 和 11.7 各约 3～4 小时，11.8 约 2～3 小时，11.9 约 3～4 小时，11.10 约 1～2 小时。第三方认证与断连恢复是主要不确定项。11.10 验收后再结束 D11，余项写进进度，不能移到 D12 或产品打磨阶段。

## 11.1 · 一次调用经过哪些边界

### 从 D07 迁移

当前 [ToolRegistry](../../apps/api/src/agent_studio/tools/registry.py) 将一个工具名分发到绑定的 Python 函数。[npm 与 GitHub 业务实现](../../apps/api/src/agent_studio/tools/dependencies.py) 继续负责访问上游。D11 计划让独立进程持有业务函数，Host 侧的 handler 负责转换协议和调用 Client。两个入口仍位于 apps/api，跨进程经标准流交换消息。

```mermaid
sequenceDiagram
    participant H as Host / Agent Runtime
    participant C as MCP Client
    participant S as stdio MCP Server
    participant M as 方舟
    participant N as npm
    H->>C: 启动受信任的本地服务
    C->>S: server/discover
    S-->>C: 支持的版本和能力
    C->>S: tools/list
    S-->>C: 名称、描述、inputSchema
    C-->>H: 可供筛选的定义
    H->>M: 问题和已授权工具
    M-->>H: tool call，附模型调用 ID
    H->>H: 白名单、参数校验、预算和审计
    H->>C: 平台工具名映射到服务端工具名
    C->>S: tools/call，附 RPC ID
    S->>N: HTTPS 查询
    N-->>S: 包信息
    S-->>C: 同一 RPC ID 的结果
    C-->>H: 转换为平台工具结果
    H->>M: 按模型调用 ID 回填
    M-->>H: 生成回答
```

Host 负责用户交互、权限和上下文。一个 Client 面向一个服务端。Server 发布能力，工具可以调用外部 API。发现可在进程启动时完成并复用，不能把用户的一轮对话和子进程寿命绑定。平台对外的 SSE 仍只负责向 Studio 推送执行事件。参见[官方架构](https://modelcontextprotocol.io/docs/learn/architecture)和[协议基础](https://modelcontextprotocol.io/specification/2026-07-28/basic)。

### 两代协议如何区分

- 本次选用 [2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning)。每条客户端请求的 params._meta 必须携带协议版本与 clientCapabilities，clientInfo 为建议字段。Server 必须实现 server/discover。项目主动先探测，已知版本和能力的客户端可以直接调用。服务端不能依赖上一条请求隐式记住版本和能力。
- [2025-11-25 生命周期](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)需要先 initialize，收到响应并确认版本后发送 notifications/initialized，再开展业务请求。兼容既有 SDK 时单独处理这一流程。
- 本项目把计划中的「初始化」落实为启动子进程、探测能力和检查协议版本。不要把两代流程拼成一次握手。工具能力声明也不等于应用对当前 Agent 授权。

### 报文练习

参考[协议字段](https://modelcontextprotocol.io/specification/2026-07-28/basic)、[发现结果结构](https://modelcontextprotocol.io/specification/2026-07-28/schema)与[工具规范](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)。下方为教学样例，按阅读需要缩进。实际 [stdio](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio) 使用 UTF-8，每条消息只占一行。

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientCapabilities": {},
      "io.modelcontextprotocol/clientInfo": {"name": "agent-studio", "version": "0.1.0"}
    },
    "name": "get_npm_latest",
    "arguments": {"package": "vue"}
  }
}
```

同一工具在三个位置有不同形态。工具发现给出 inputSchema，包含 JSON Schema 的对象、必填字段、枚举等约束。方舟的 function.parameters 接收转换后的 Schema，function.arguments 返回 JSON 字符串。MCP 的 params.arguments 要传解析并校验过的对象。不要把字符串再次 JSON 编码，也不要把整段对话发给工具服务器。

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "result": {
    "resultType": "complete",
    "content": [{"type": "text", "text": "vue 3.5.48"}],
    "structuredContent": {"package": "vue", "version": "3.5.48", "source": "https://registry.npmjs.org/vue/latest"},
    "isError": false
  }
}
```

示例用本次直连结果演示形状。请求和响应通过 id 关联，未完成的请求不可复用相同 id。通知不带 id，也不等待回复。响应在顶层二选一返回 result 或 error。下表中每个 ID 只承担一种关联职责。

| 位置 | 用途 |
| --- | --- |
| Turn.request_id | 同一次用户提交的网络重试复用，避免创建重复 Turn |
| 模型 tool_call.id | 将一条工具结果填回对应的模型调用 |
| JSON-RPC id | Client 找到等待这次 RPC 的 Future，允许结果乱序返回 |

如果一次只读工具执行需要重试，模型调用 ID 可保持不变，新的 RPC 重新分配 ID。重试由 Harness 和工具幂等性决定。RPC ID 本身没有业务去重语义。

| 观察到的结果 | 如何判定 |
| --- | --- |
| 顶层 error，例如不支持的方法 | 协议错误，定位方法、版本或请求形状 |
| result.isError 为 true | 通信完成，工具执行失败，按可公开信息向模型解释 |
| stdout 到达 EOF、等待截止 | 传输或执行预算问题，清理挂起请求，不能把进程退出当成工具成功 |

### 学习者动手

在 apps/api/scripts/mcp_probe.py 手写请求构造和单行编码，按顺序生成 server/discover、tools/list、tools/call。先只生成请求供检查，下一步让独立子进程真正响应。每条各用一个 ID。方法名和参数由上层传入，协议元数据由构造函数统一注入。业务代码只传 package，不接收模型指定的启动命令或凭据。

验收命令在 apps/api 执行 `uv run --locked python -m scripts.mcp_probe`。预期恰好三行，每行可单独解析，最后一行的 arguments 在反序列化后为 dict。不要在 stdout 混入调试日志，日志写 stderr。与 Node.js child_process.spawn 类比，stdout 的一次 data 事件可能是半条或多条消息，按行解析后再按 id 分发。

### 已测与未测

助手在 apps/api 用 `uv run --locked --offline python -u -` 内联调用原 ToolRegistry。直接查询 npm 返回 vue 3.5.48，原始 Schema 只允许 vue 和 vite，禁止额外字段。另用 asyncio 启动临时 Python 回显子进程，304 字节单行样例原样返回，退出码 0。

11.1 已验收。在 apps/api 通过 `uv run --locked --offline python -u -` 启动子进程 `python -m scripts.mcp_probe` 并捕获原始字节。Windows 管道默认文本编码为 GBK，原先 print 输出 812 字节、3 个 CRLF。改成直接写 stdout.buffer 后三行依次为 255、250、304 字节，共 809 字节，3 个 LF、0 个 CR，stderr 为空。逐条解析验证方法、ID、元数据和对象参数。另在子进程强制 GBK 文本环境，临时传入中文、表情及正文换行，UTF-8 往返完整，元数据相互独立。尚无 MCP 服务端响应，未调用方舟、未安装 SDK。

**面试追问**　如果你的模型厂商明天更换，哪两处会受影响？模型工具声明和结果回填适配会变。MCP Server 继续提供同一套工具，平台白名单和执行预算仍由 Host 掌握。

## 11.2 · 手写 stdio Server

在 apps/api/scripts/mcp_server.py 实现独立入口。第一版串行处理，一行对应一条消息。进程启动时用 build_tool_registry 显式开放 get_npm_latest 和 get_github_release。把双方共用的 PROTOCOL_VERSION 和 encode_message 移到同目录 mcp_protocol.py，探针和服务端分别导入。暂不接 FastAPI、模型或数据库。

| 边界 | 输入与输出 |
| --- | --- |
| main | stdin.buffer 逐行读到 EOF，按 UTF-8 解码，解析 JSON。每次响应单独写 stdout.buffer 并 flush。诊断只走 stderr |
| dispatch | 先识别请求与通知。校验请求 ID、方法、协议版本和客户端能力，按方法分发。已知请求的响应原样带回 ID，合法通知无响应 |
| server/discover | 返回 supportedVersions 和 capabilities.tools。所有成功结果统一补 resultType 和 _meta 中的 serverInfo |
| tools/list | registry.list_tools() 从注册的 ToolSpec 直接生成 inputSchema，与模型侧 parameters 共用 Pydantic 模型，保留 $defs 和 required |
| tools/call | name 和 arguments 交给 registry.execute。只在适配该函数时把对象转成 JSON 字符串。成功后把 data 同时放入 structuredContent 和序列化的文本块 |

参照[版本协商](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning)和[工具错误分层](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)。无法解析 JSON 返回 -32700，请求结构非法返回 -32600，未知方法返回 -32601。缺少必要元数据、未知工具、arguments 形状错误返回 -32602。版本不支持返回 -32022 并带 data.supported 和 data.requested。已知工具的业务入参校验或外部查询失败返回 result.isError 为 true，文本块中只放注册表提供的公开错误。

在 apps/api 的 PowerShell 中用以下命令复现三条固定请求。通过 cmd 管道传递原始字节，避免旧版 PowerShell 对标准流进行文本转换。

```powershell
uv run --locked cmd.exe /d /c 'python -m scripts.mcp_probe | python -u -m scripts.mcp_server'
```

### 11.2 验收记录

在 apps/api 执行 `uv run --locked --offline python -u -`，用临时父进程启动 `python -m scripts.mcp_server`。uv 的 offline 只约束依赖解析。工具实际联网，未请求方舟，未新增测试文件。

- 保持 stdin 打开，逐条写入探针消息，每次都能立刻开始读取对应响应。用 npm 返回的 Vue 3.5.48 发起第四条请求，核对 GitHub 发布标签 v3.5.48、同一标签下的 CHANGELOG.md 和 5 条变更。文本块解析后等于 structuredContent。关闭 stdin 后进程退出码为 0，stdout 无余留，stderr 为空。
- 独立构造 36 条输入，收到 35 条响应。无 ID 通知没有回复。协议错误共 26 条，包含解析失败 2 条、请求结构错误 10 条、未知方法 1 条、参数或未知工具 12 条、版本不支持 1 条。工具错误包含 6 条业务参数校验失败和真实查询 v9999.0.0 未找到。最后两条用 ID 0 和中文字符串重新发现及列举工具，Schema 与模型侧一致。
- 三条请求一次性送入 `python -u -m scripts.mcp_server` 复验，按序返回能力、2 个工具、Vue 3.5.48，退出码 0。

**故障复盘**　两端共用误填的 2026-12-27，探针能成功，却会拒绝按[官方版本](https://modelcontextprotocol.io/specification/versioning)构造的请求。已恢复 2026-07-28。另修正无 ID 通知的处理顺序、元数据类型、未知工具的错误分类。服务端当前串行执行，通知仅忽略，尚未验证独立 SDK 互通、执行中取消或并发乱序。

## 11.3 · 手写可复用的 stdio Client

正式实现见 [client.py](../../apps/api/src/agent_studio/mcp/client.py) 和 [protocol.py](../../apps/api/src/agent_studio/mcp/protocol.py)。探针与客户端诊断脚本复用正式模块。按 [asyncio 子进程](https://docs.python.org/3.12/library/asyncio-subprocess.html) 和 [stdio 关闭顺序](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio) 实现。

1. start 默认启动现有受信任模块，stdin、stdout 使用 PIPE。stderr 继承父进程。启动唯一的后台读任务。把进程启动参数与 RPC 分开，后续能选择服务端维护的启动配置。
2. request 先分配递增 ID 并登记 Future，再写入完整一行并 drain。超时覆盖写入和等回复。finally 清理自己的 pending 项。
3. 读循环按 ID 分发响应。顶层 error 转为带 code 的异常，result.isError 保留给调用方。已超时的迟到响应忽略。异常 EOF 停止接单，唤醒全部等待者。
4. close 先停止接单、关闭 stdin，读任务继续排空 stdout。限时等待进程退出，必要时 kill 后继续 wait，收尾读任务和待处理 Future。重复关闭应安全。
5. 暴露 discover、list_tools、call_tool 和 close。调用方只传业务参数和剩余时限，消息编码、请求 ID、子进程和管道留在实现内部。只保留一套响应分发逻辑。单个请求停止等待与服务端实际停止执行分别记录。

### 11.3 运行记录

- 在 apps/api 执行 `uv run --locked --offline python -m scripts.mcp_client`。迁移前由自研 Client 真实发现两个工具，npm 返回 Vue 3.5.48，GitHub 返回 v3.5.48 和 5 条变更。未调用方舟。
- 在 apps/api 通过 `uv run --locked --offline python -u -` 做临时进程验收。真实串行 Server 上有 16 个同时等待的请求，结果及错误均对应正确。协议异常携带 -32601 或 -32602，业务参数错误保留 isError。
- 单独启动受控 Python 对端。12 条逆序回复全部匹配，单条超时和单条主动取消后的迟到响应都未串给后续请求。进程以 17 退出时 5 个等待者都收到 ConnectionError。拒绝不兼容版本与缺少 tools 能力的响应。错误报文后排空 512000 字节。模拟阻塞退出时取消一名关闭等待者，回收任务仍在 3 秒后强制结束进程，最后无悬挂任务。
- 复现并发启动导致两个进程和读任务争抢、启动与关闭交错导致漏收子进程。用同一把锁保护创建和清理时获取进程引用的动作。复测两个场景各启动一个进程，退出码均为 0，进程和读取任务引用均清空。锁不包围普通请求。
- 取消目前仅停止 Client 等待，服务端仍可能继续执行。延迟抵达的响应因原 ID 已移除而被忽略。远端取消与第三方互通尚未验收。

## 11.4 · 动态工具进入正式运行链

**正式模块和内置 stdio 服务运行接入已验收。** 协议、Client 和 Server 位于 [agent_studio/mcp](../../apps/api/src/agent_studio/mcp/)。探针和两个命令行入口保留，scripts.mcp_protocol 仅兼容旧导入。Runtime 依赖发现、列举、调用和关闭操作，保留 D07 本地实现和 D10 Skill。11.6 增加 HTTP 传输时，Loop 无需知道连接类型。

迁移后复验原探针与 Server 入口、正式 Client 并发启动、发现与列举，正常退出且 pending 为空。相同诊断命令的 npm 仍返回 Vue 3.5.48，GitHub 返回 TOOL_RATE_LIMITED，核对匿名 API 额度剩余 0。已用受控结果确认诊断入口成功返回 0、工具失败返回 1。配额恢复后已在 11.4-B 补验 GitHub 成功路径。

### 11.4-A 动态工具目录已验收

[catalog.py](../../apps/api/src/agent_studio/mcp/catalog.py) 使用服务 ID 和原始名称做授权键。完整原名参与 UUIDv5，最多 27 个清洗后的字符用于可读前缀，整体不超过 64 个 ASCII 字符。展示名和模型别名不用于授权。11.7～11.9 由 Studio 保存的服务目录和 Agent 绑定提供数据。

在 apps/api 用 `uv run --locked --offline python -u -` 启动两个独立的自建 stdio Server，以两个固定 UUID 模拟平台持久化的服务 ID。各自发现两个同名工具，共四个模型别名。倒序重建和新解释器重算保持一致。空权限、跨服务错配、部分及全部授权符合预期。比较原始 Schema、嵌套引用、枚举、必填、额外字段和版本正则，双向修改副本互不影响。

临时验收代码从别名查回 server_id 和 remote_name，再从连接表选择 Client。A 查询 npm Vue 3.5.48，B 查询对应 GitHub 标签，核对只有目标 Client 的请求序号递增。GitHub 返回 TOOL_RATE_LIMITED，两进程退出码均为 0，pending 均为空。另用 B 的稳定 ID 启动新连接并单独授权 npm，返回 Vite 8.4.6。未调用方舟。

内联边界验收覆盖两种清洗后同名、超长相同前缀、中文和表情、6 种非法元数据、已授权与未授权的重复声明。仅在受控实验中强制两个工具生成同一别名，确认拒绝覆盖。目录按服务构建，跨服务注册时仍需由 Registry 拒绝冲突。冻结 dataclass 只能防止属性重新赋值，Schema 副本仍需按只读方式使用。

### 11.4-B 动态参数校验和统一分发已验收

在 apps/api 已执行 `uv add "jsonschema>=4.22,<5" "referencing>=0.35,<1"`，`uv lock --check --offline` 通过。用发现的两份 Schema 独立验证合法参数及 required、enum、additionalProperties、pattern 拒绝路径。只发送发现和列举两个 RPC。另验证非法 Schema 和未解析引用会抛错。这一步单独核验依赖和 Schema。

改造 [tools/registry.py](../../apps/api/src/agent_studio/tools/registry.py)，新增 [mcp/adapter.py](../../apps/api/src/agent_studio/mcp/adapter.py)。本地 ToolSpec 和 MCP 适配器提供一致的参数描述与调用方法。Registry 保留 definitions、list_tools、execute、can_retry 及统一结果，旧 Pydantic 模型、Skill 和本地 handler 继续工作。注册时按 [MCP Schema 规则](https://modelcontextprotocol.io/specification/2026-07-28/basic) 检查方言与结构，复用 Draft202012Validator。使用空 referencing.Registry 限制解析来源，保留文档内引用，禁止自动联网。请求时先验证模型参数，失败不得发出 tools/call。使用本轮授权目录和已建立连接，关闭仍由连接持有者负责。

**故障复盘**　原 invoke 和 _parse_result 重复解析，纯文本结果会变成空字典，列表会被拒绝。现只解析一次，优先取结构化结果，非对象值放入 value，只有文本时合并到 text。失败时只从内置服务映射已知错误码，外部错误原文不交给模型。超时和连接错误各自分类。MCP 默认不自动重试，避免重复提交有副作用的操作。

在 apps/api 用 `uv run --locked --offline python -u -` 运行临时验收。一个注册表同时容纳两项本地工具、两项 MCP 工具和两个 Skill 工具。真实库只读验证 dependency-upgrade-review 1.0.0 正文与 references/checklist.md。8 组非法输入没有发出 RPC。两条 npm 路径均返回 Vue 3.5.48，自建 MCP 返回 GitHub v3.5.48 和 5 条变更，未知工具返回协议错误，关闭连接后返回不可用。进程正常退出、等待项与借出数据库连接均为 0。

另用受控 search 工具验证新 Schema 无需新增参数类，非法方言、结构、断裂引用及参数被拒绝。验证文本、列表、布尔值、空值、缺失结果、连接异常、错误文本脱敏和任务取消。这部分没有连接第三方服务。

### 11.4-C 从授权到时间线已验收

**配置与归属**　当前由服务端在 apps/api/.env.runtime 或环境变量指定内置 stdio 服务的授权。保持原有本地授权不变。示例 UUID 仅作说明，实际使用已有 Agent 的 ID。

```dotenv
STUDIO_MCP_GRANTS='{"11111111-1111-4111-8111-111111111111":["get_npm_latest"]}'
STUDIO_MCP_SKILL_ALIASES='{"get_npm_latest":"get_npm_latest"}'
```

第一项按 Agent 授予该服务的原始工具名。第二项左侧是旧技能依赖，右侧是授权目录里的远端名称。两者即使同名也要显式设置。只设置映射不能获得权限。已授权的本地实现优先满足同名旧依赖。未配置 MCP 时不启子进程。建议配置变更后重启 API，新增工具需要重新发现。授权由每次请求及新 Turn 重新读取，已开始的 Turn 使用本轮注册表。11.7～11.9 将持久化配置和逐工具授权接入 Studio。

| 顺序 | 发生什么 | 为什么 |
| --- | --- | --- |
| 1 | FastAPI lifespan 创建 [MCPRuntime](../../apps/api/src/agent_studio/mcp/runtime.py)，按配置启动独立进程并发现工具 | 一个 API 进程共享连接，避免每次调用都创建进程。发现失败时关闭这条连接，保留本地能力 |
| 2 | 依赖检查、草稿保存和 Turn 使用 resolve_tool_access，取授权与可用目录的交集 | 先确定真实能执行的业务工具，再筛选技能，防止技能声明自行扩大权限 |
| 3 | [executor](../../apps/api/src/agent_studio/runtime/executor.py) 按轮组装注册表，按需加入 Skill 读取器。显式激活在第 0 轮完成 | 连接可共享，已激活的技能、读过的资料和预算不能串轮。别名映射只说明如何调用 |
| 4 | Loop 发布注册表定义，模型返回工具名和参数。审计包裹策略，策略通过后 Harness 才申请许可并计时 | 模型即使猜出未授权名称，也无法绕过白名单；审计能看见拦截 |
| 5 | Registry 调用 adapter，在本地验证后用原名发出 RPC。Client 按 RPC ID 匹配，Loop 按模型调用 ID 回填 | 两个 ID 服务于不同边界，收到结果后由下一次模型决策生成回答 |
| 6 | 工具来源取自注册表，执行事件经 SSE 发出并保存在 PostgreSQL，历史按 step.key 合并 | 支持刷新后恢复。时间线只展示受控字段，不含完整参数、技能正文和远端内容 |
| 7 | API 关停先等 Turn 结束，再关闭 MCP，最后释放数据库池 | 仍在执行的任务可能等待 RPC 或写入终态，需要保留这两类资源 |

**真实验收**　在 apps/api 执行 `uv run --locked --offline --env-file ../../infra/.env python -u -`。临时进程将 ASGI 应用的数据库引擎指向 agent_studio_migrations，使用真实 lifespan、FastAPI 路由、后台任务、方舟、stdio 和 npm。权限只设置在验收进程，未改用户本地配置。

- 创建临时技能 npm-version-check，必需依赖为 get_npm_latest。两个临时 Agent 各自查询依赖并保存草稿。未授权方不可用、保存返回 422。仅授权 MCP 一方可用、保存返回 200。4 次手动构造的越权调用在中间件被拦截，没有发送工具 RPC。
- 一条真实 Turn 的执行顺序为显式激活技能 5 ms → 首次模型决策 2999 ms → MCP 查 Vue 1351 ms → 第二次模型决策 1289 ms。结果 vue 3.5.48。方舟输入 2332、输出 104、共 2436 Token。SSE 返回 8 条步骤事件和 1 个终态，历史合并为 4 步。审计与历史携带相同服务 ID。移除临时授权后依赖检查变为不可用。
- 清理两个 Agent、技能版本和策略、会话、Turn 与事件。关闭时子进程退出码 0，任务表、pending 和借出的数据库连接均为空。另验空配置无子进程、缺少显式映射、同名本地优先、超时不重试及取消释放许可。迟到响应不影响下一次列举。当前取消停止 Client 等待，无法中断服务端已发出的 HTTP 请求。
- 根目录 `pnpm api:generate`、`pnpm api:check`、`pnpm --dir apps/studio run typecheck` 通过。使用 Vite SSR 渲染 RunTimeline，确认 MCP 和本地工具标签可区分。浏览器点击与独立 SDK 互通留至 11.5。apps/api 运行 `uv run --locked --offline python -m pytest -q tests/test_middleware.py tests/test_harness.py tests/test_turn_lifecycle.py`，13 项通过。

**面试追问**　为什么模型只看见已授权工具仍需要执行时拦截？工具列表只影响模型如何选择，执行前检查才决定平台会不会发请求。为什么不用整份工具目录满足 Skill 依赖？服务可提供某项能力，不代表该 Agent 拥有权限。

## 11.5 · 独立 SDK 互通与 Studio 实测

用另一套协议实现分别检查自研两端，再用 Studio 的真实对话确认模型选了什么工具、调用发到哪里、结果怎样进入下一次决策。

### 先把模型拿掉，交叉检查两端

在 apps/api 运行 `uv run --locked python -m scripts.check_mcp_interop`。已缓存依赖时可以加 `--offline`，只限制 uv 解析依赖，脚本仍会访问真实 npm。开发依赖锁定 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 2.4.1。该命令不消耗模型 Token，不加入日常离线 CI。

| 独立进程组合 | 发现及调用 | 故障实测 |
| --- | --- | --- |
| 官方 Client → 自研 Server | 命中 2026-07-28，列出 npm、GitHub，调用 get_npm_latest 得到 vue 3.5.48 与来源 | 非法包名返回 isError，未知工具返回 JSON-RPC -32602 |
| 自研 Client → [SDK Server](../../apps/api/scripts/mcp_sdk_server.py) | 同一协议版本，SDK 自行生成 lookup_npm_version 的 Schema。平台动态注册并查询到同一版本及来源 | Registry 拒绝非法包名。绕过 Registry 单独发出错误报文，该 SDK 对非法参数和未知工具均返回 isError |

**实际踩坑**　自研两端都能接受缺少缓存声明的目录，官方 Client 首次列举工具时报校验错误。按 [MCP Schema](https://modelcontextprotocol.io/specification/2026-07-28/schema) 为发现及工具列表补充 `cacheScope: private` 和 `ttlMs: 0`，重新交叉验证通过。平台沿用 11.4 的启动发现机制，配置变更后需要重新发现，尚无实时刷新。协议对端独立，两套 Server 共用 npm 业务查询函数。此次只验证所用的 stdio 工具子集。

### 再接回 Studio，跟随一个 Turn

在隔离库 agent_studio_migrations 创建两个临时 Agent。仅在验收进程给一方设置 STUDIO_MCP_GRANTS，另一方用 STUDIO_TOOL_AGENT_ID 和 STUDIO_ALLOWED_TOOLS 授权本地实现。均只允许 npm、GitHub。两者使用同一提示词、deepseek-v4-1-flash-economy-261017、最多 4 次决策、总预算 95 秒、单工具 23 秒、输出上限 800 Token。浏览器打开临时 Studio 5186，经代理访问 API 8215，在编辑器的「调试」发送同题。

> 请先查 Vue 在 npm 上的 latest 版本，再用返回的精确版本查询 GitHub 发布记录。用两行简答，给出版本号和一条具体变更。

1. API 启动时由 lifespan 托管 stdio 子进程。新连接先发 server/discover 和 tools/list，本次分别占用 RPC #1、#2。此时还没有 Turn，也没有模型调用。
2. Studio 提交问题后创建 Turn，订阅 SSE。后台任务读取草稿、历史和授权，组装本轮 Registry。MCP 组只发布已授权的别名和参数 Schema，模型接触不到启动命令。
3. 第一次决策返回查 vue 的工具请求。审计、权限、预算和参数校验依次通过，适配器将别名还原为 get_npm_latest。Client 先登记等待者，再写入 #3。Server 查 npm 后回传 3.5.48，读循环按 #3 找到对应 Future。Loop 用模型原始 tool_call_id 回填结果。
4. 第二次决策已经知道版本，发出 get_github_release，#4 据此核对 v3.5.48 并读取对应 CHANGELOG。前后两次有数据依赖，先查版本能避免模型猜测。当前顺序由模型遵循提示词决定，强制业务顺序需要单独的确定性执行机制。
5. 第三次决策拿到两份证据，输出正文并停止。每步开始和结束均写事件，Studio 按步骤键合并，SSE 实时展示。刷新后进入调试，展开「执行过程」再点 GitHub，仍能看到相同摘要、RPC #4 和来源。

| 实测路径 | 决策 Token | npm / GitHub 耗时 | Turn 持久化耗时 | 结果 |
| --- | --- | --- | ---: | --- |
| 自研 stdio MCP | 760 + 944 + 1,552 = 3,256 | 1,226 / 2,328 ms | 8.395 s | Vue 3.5.48，#16640 |
| D07 本地函数 | 692 + 840 + 1,455 = 2,987 | 901 / 1,579 ms | 6.700 s | Vue 3.5.48，#16503 |

两组共 6 次方舟请求，输入 5,787、输出 456，合计 6,243 Token。两个变更都出现在工具截取的 [v3.5.48 更新日志](https://github.com/vuejs/core/blob/v3.5.48/CHANGELOG.md) 前五条内。单次对照受模型生成及上游网络影响，不能把耗时差归因于 stdio。表中以数据库 finished_at 减 created_at 计时，浏览器实时计时还包含界面与传输延迟。

### 怎样定位一次调用

- Turn ID 关联一次用户提问。模型的 tool_call_id 将工具结果配回对应请求，时间线只存其 SHA-256 前 12 位。RPC ID 匹配同一连接内的请求与响应。排障时结合 Turn、服务、步骤和摘要查询。MCP 组审计与历史中的两对值为 `ec2600767fde / #3`、`05fb8a4876e9 / #4`，本地工具没有 RPC 编号。
- [Client](../../apps/api/src/agent_studio/mcp/client.py) 写出请求后将编号存入当前任务的 ContextVar，类似 Node.js 的 AsyncLocalStorage。[Loop](../../apps/api/src/agent_studio/runtime/loop.py) 进入中间件前清空，结束时恢复。一个逻辑工具步骤只显示最近一次发出的 RPC。拒绝或本地校验失败没有 RPC。展示来源还需匹配内置服务身份、工具名和允许的 URL 前缀。
- 并发定向验收使用一条真实 stdio 连接同时查 vue 和 vite，两个 RPC 独立，另两次受控拒绝返回 TOOL_FORBIDDEN 和 TOOL_INVALID_ARGUMENTS，未多发请求。四条审计与步骤一致。替换为其他服务 ID 后，同名工具无法写入依赖来源。子进程退出码 0，pending 为 0。
- 两个 Turn 各 38 条连续事件，10 条 step、27 条 delta、1 条 terminal。临时 API 关闭后连接断开，pending 与后台任务均为 0，两个端口和子进程已回收。按临时 ID 清除 76 条事件、2 个 Turn、2 个会话、2 个 Agent，隔离库恢复至 6 个 Agent、0 个 Turn。
- 根目录 `pnpm api:generate`、`pnpm api:check`、`pnpm --dir apps/studio run build` 通过。apps/api 运行 `uv lock --check --offline` 和 `uv run --locked --offline python -m pytest -q tests/test_middleware.py tests/test_harness.py`，10 项通过。

**面试追问**　换成 SDK 后谁负责什么？SDK 可负责协议编码、传输、请求匹配与会话关闭。平台决定哪个 Agent 能看见和执行哪些工具、每次能用多少预算、结果如何回填、何时释放连接、哪些信息能进入历史。11.6 将沿用工具适配接口，HTTP、连接授权及断连恢复尚待验证。

## 11.6 · Streamable HTTP 与连接授权已验收

Agent 可以沿用原有工具注册和执行链，通过 HTTPS 向公网服务请求工具。连接丢失后，平台保留对本次结果的判断，恢复连接只处理新的调用。

### 在哪里配置

本步由部署者在 API 进程环境或 apps/api/.env.runtime 配置允许的 HTTP 服务。下面第一层键是服务 UUID，grants 内的键是 Agent UUID。示例使用占位 ID，启动前替换授权对象。未配置时保留旧行为。

```dotenv
STUDIO_MCP_HTTP_SERVERS='{"11111111-1111-4111-8111-111111111111":{"url":"https://docs.mcp.cloudflare.com/mcp","grants":{"22222222-2222-4222-8222-222222222222":["search_cloudflare_documentation"]}}}'
```

- 不填 credential_ref 使用匿名访问。私有服务可设置 `"credential_ref":"LOCAL"`，API 每次发请求时从进程环境 `MCP_BEARER_LOCAL` 读取令牌，缺失时拒绝连接。只配置引用，令牌不进入 URL、Agent 草稿、模型消息、前端或审计。不要把方舟凭据当作 MCP 令牌。此处支持预签发的 Bearer，尚未实现 OAuth 登录与刷新。
- 本地 SDK 联调可在 apps/api 运行 `uv run --locked python -m scripts.mcp_sdk_server --http-port 8316`，服务端与调用端从各自进程环境取得同一临时令牌。API 单独设置 `STUDIO_MCP_LOOPBACK_PORT=8316` 才允许 `http://127.0.0.1:8316/mcp`。该端点提供 lookup_npm_version。直接运行下方联调脚本可自动创建临时凭据、端口和服务。
- 每个服务持有独立连接池。新 Turn 重新计算 Agent 授权与已加载目录的交集。删除授权会收窄新一轮的可见工具，运行中的 Turn 保留原注册表。新增服务、首次发现失败、超出启动目录的工具或服务目标变更，当前需修正配置并重启 API。11.7 提供持久化与刷新，11.8～11.9 提供 Studio 管理和执行前复核。

### 从一次真实请求看执行顺序

1. FastAPI 启动 [MCPRuntime](../../apps/api/src/agent_studio/mcp/runtime.py)，并发准备各服务。仅对有授权的服务进行发现。同一工具在不同服务上使用独立别名，内置 stdio 身份保留。单个连接失败时其他服务仍可使用。
2. [HTTPTransport](../../apps/api/src/agent_studio/mcp/http_transport.py) 校验目标，解析 DNS，拒绝非公网地址，连接已检查的 IP，同时保留原 Host 和 TLS 主机名校验。拒绝 URL 凭据、查询串、自动跳转和环境代理。每服务最多 8 个连接，连接和等待连接池各限 5 秒。JSON 与 SSE 都限制为每次响应 1 MiB，拒绝压缩响应。生产部署还需在网络层限制出站目的地。参见 [MCP 安全实践](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices)。
3. [StreamableHTTPClient](../../apps/api/src/agent_studio/mcp/http_client.py) 在 15 秒内完成 server/discover 和 tools/list，核对协议与工具能力，最多读取 8 页。SDK 2.4.1 从开发依赖移入运行依赖，复用其 HTTP 元数据校验、头字段编码和参数映射。平台负责连接、请求限额、响应校验及恢复。
4. 本次公网服务列出两个工具，指定 Agent 只获得 search_cloudflare_documentation。Agent Loop 第一次决策选中它，审计、策略、执行预算及动态 Schema 校验通过后，Adapter 恢复原始工具名。平台控制哪些 Agent 能调用，远端 Bearer 控制当前连接能访问什么。两项都要通过。
5. 每次请求向同一端点 POST 一条 JSON-RPC。请求头包含 MCP-Protocol-Version、Mcp-Method，调用工具还带 Mcp-Name。返回 application/json 时直接取结果。返回 text/event-stream 时跳过进度通知，直到收到匹配 ID 的最终响应。此流属于单次 RPC，Studio 订阅的 Turn SSE 则覆盖整轮执行，两者独立。依据 [2026-07-28 Streamable HTTP 规范](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)，本步只接入这一代工具请求，不建立旧版 MCP-Session-Id 会话。
6. Adapter 优先提取 structuredContent，Loop 按模型原始 tool_call_id 回填。方舟第二次决策输出回答。历史步骤与审计新增 mcp_transport，保留服务 ID、RPC 编号和模型调用摘要。旧记录缺少传输字段时仍能展示。应用退出先停 Turn，再关 HTTP 连接池和 stdio 进程。

### 为什么断线后不能立刻重试

假设远端已经创建一笔订单，响应发到一半时连接断了。客户端只能确认自己没有收到完整响应，无法推断订单是否存在。

| 观察到的情况 | 平台动作 |
| --- | --- |
| 本地权限或参数校验失败 | 不发工具 RPC |
| 凭据缺失、HTTP 401 或 403 | 返回 TOOL_AUTH_FAILED，恢复凭据后下次调用重新发现 |
| 发送请求体前连接失败或等待超时 | 返回不可用或超时。MCP 工具不走 Harness 自动重试 |
| 已开始发工具请求体，随后超时、断线或响应损坏 | 返回 TOOL_OUTCOME_UNKNOWN，记录步骤并结束本轮，防止模型再次调用。先核对远端记录 |
| 用户主动取消 | 传播 CancelledError，释放本地许可并关闭请求流。对端是否提交需要单独确认 |
| 恢复后的首批新调用 | 用 asyncio.Lock 合并并发重连。重新校验目标、协议能力与完整工具目录，变化时暂停旧工具。连接代数防止旧请求迟到的异常误伤新连接 |

**面试追问**　为什么 JSON-RPC ID 不能保证只执行一次？它只用于匹配这条请求与响应。要安全重试写操作，还需要业务幂等键、对端去重及状态查询。重连解决通信可用性，无法撤销已经发生的业务变更。

### 验收证据

- **真实方舟与公网**　在 apps/api 通过 `uv run --locked --offline python -u -` 使用临时进程配置，调用正式 run_agent_loop、策略、审计和 [Cloudflare 文档 MCP](https://developers.cloudflare.com/agents/model-context-protocol/cloudflare/servers-for-cloudflare/)。问题为「Cloudflare Workers 的用途是什么？」。第一次决策 606 Token，RPC #3 耗时 2,652 ms，第二次决策 5,961 Token，回答附 Workers 文档链接。合计输入 6,437、输出 130、总计 6,567 Token。退出后连接池已关闭，客户端与目录映射为空。未修改个人配置，未写入数据库。
- **真实传输与认证**　在 apps/api 运行 `uv run --locked --offline python -m scripts.check_mcp_http`。同一 Registry 中 stdio 和认证 HTTP 分别查到 vue 3.5.48，来源相同，非法包名在本地被拒。切换错误令牌后 #4 被拒，恢复后 #5、#6 重新发现，#7 成功。公网检索成功。另用独立 SDK 进程验证无令牌 401、异常 Origin 403、发现 JSON、工具 SSE 先返回 notifications/progress 再返回最终结果，客户端解析正确。两个服务同名工具分开授权。进程退出码 0，端口可重新绑定，日志无临时令牌。公网服务为匿名访问，认证在本机独立服务验证。
- **受控故障**　`uv run --locked --offline python -m pytest -q tests/test_mcp_http.py tests/test_harness.py tests/test_middleware.py` 共 15 项通过。测试在真实回环 TCP 上读取完整请求体后中断响应或延迟返回。配置 3 次重试仍只收到一次原调用，两次后续调用只做一次重新发现。另验主动取消、许可释放、目录变更、拒绝重定向、响应上限、地址校验及关闭后拒绝新调用。
- **回归**　`uv lock --check --offline`、`uv run --locked --offline python -m scripts.check_mcp_interop` 通过。两个联调脚本依赖公网，--offline 只限制 uv 安装依赖。根目录运行 `pnpm api:generate`、`pnpm api:check`、`pnpm --dir apps/studio run build` 通过，Vite SSR 核对认证失败、结果未知标签。本次未走浏览器整轮，管理页面按 11.8 交付。

## 11.7 · 服务、工具目录与管理 API 已验收

平台把服务配置和上次成功发现的目录保存在 PostgreSQL。即使对端离线，管理端也能查看工具和上次失败原因。管理操作按需创建短期连接，操作结束立即关闭。11.6 的环境授权仍单独用于 Agent 运行，新增服务不会自动加入模型的工具列表。11.8 做 Studio 管理，11.9 再开放草稿绑定写入、执行前复核与撤权。

### 数据由谁维护

| [数据表](../../apps/api/src/agent_studio/mcp/models.py) | 记录内容 | 设计原因 |
| --- | --- | --- |
| mcp_servers | 稳定 UUID、名称、传输方式、目标、凭据引用、启用状态、revision、最近成功发现时间、最近失败码 | 一条服务记录是配置和目录共同的并发控制点。名称忽略大小写唯一 |
| mcp_tools | 服务 ID 和原始工具名组成主键，保存描述、input_schema、fingerprint、definition_id | 不同服务可以有同名工具。发现时间取所属服务的 discovered_at，同一批工具共用时间 |
| agent_mcp_tools | 服务 ID、Agent ID、工具原名和当时确认的 definition_id | 外键限制删除被引用服务。远端工具消失时保留绑定供复核。当前应用角色只有读取权 |

修订号防止并发覆盖，摘要判断定义是否改变，定义 ID 记录管理员确认的具体版本。三者不能混用。例子是把同一服务刷新十次，revision 会变化十次，未变化工具的 definition_id 保持不变。工具移除后原样重建，摘要可能一样，定义 ID 一定重新生成。

### 可直接使用的接口

打开 [Swagger](http://127.0.0.1:8200/docs) 的 MCP 分组。以下相对路径从 `/api/mcp/servers` 开始。写操作使用刚读到的 revision。发生 409 时重新读取服务、比较变化并交给操作者确认，避免自动覆盖别人的更新。

| 请求 | 用途 |
| --- | --- |
| POST 根路径 | 创建服务，返回 201 和 revision 1，仅保存配置 |
| GET 根路径 | page 和 page_size 分页，返回工具数，省略 Schema |
| GET /{sid} | 返回配置及上次成功目录，无需访问对端 |
| PUT /{sid} | 全量编辑配置。修改传输方式、目标或凭据引用会清空旧目录，保留待复核的引用 |
| PATCH /{sid}/enabled | 设置 enabled。停用后拒绝测试、发现、刷新和试调 |
| GET /{sid}/references | 读取 Agent ID、工具名、确认版本及 current、changed、removed、disabled、stale 状态 |
| DELETE /{sid}?revision=… | 无引用才允许删除，连同目录一起删除，返回 204 |
| POST /{sid}/test | 验证连接、协议、目录可解析性，返回耗时与工具数 |
| POST /{sid}/discover | 只读预览候选目录和差异 |
| POST /{sid}/refresh | 重新发现并原子提交，返回新目录与差异 |
| POST /{sid}/trial | 指定 revision、tool_name、definition_id、arguments 和 confirm，真实调用一次 |

创建示例。stdio 固定为服务端内置入口，不接受命令行。HTTP 目标校验沿用 11.6 的公网 HTTPS 和指定回环端口限制。

```json
{"name":"依赖查询","transport":"stdio","target":"dependencies"}
```

```json
{"name":"Cloudflare 文档","transport":"http","target":"https://docs.mcp.cloudflare.com/mcp"}
```

创建后以 `{"revision":1}` 分别测试、预览和刷新。试调时使用刷新结果中的新 revision 与工具 definition_id，参数例如 `{"package":"vue"}`。管理面只允许本机，校验 Host、来源与请求字段。私有服务由部署者在 STUDIO_MCP_CREDENTIAL_TARGETS 中配置凭据引用到精确目标 URL 的映射。API 优先从进程环境读取 MCP_BEARER_ 加引用名，未设置时再查本地 `apps/api/.env.mcp`。保存和使用时都校验目标，不把业务密钥写入数据库。此阶段不向公网暴露管理入口。

#### GitLab.com 只读联调

在 `apps/api/.env.runtime` 的 `STUDIO_MCP_CREDENTIAL_TARGETS` JSON 对象中增加 `"GITLAB":"https://gitlab.com/api/v4/mcp"`，在被 Git 忽略的 `apps/api/.env.mcp` 中设置 `MCP_BEARER_GITLAB`。Studio 只填写凭据引用 `GITLAB`。目录可见、令牌可读仓库、Agent 获得工具授权分别检查。

HTTP 客户端收到 `server/discover` 的 `-32601` 时，改走 `initialize → notifications/initialized → tools/list`。目前兼容无会话 ID 的 2025-11-25 服务。原有 2026-07-28 发现路径保留，协议切换不重放工具调用。

实测 `POST /api/mcp/servers/{sid}/test` 和 `/refresh` 成功，GitLab 返回 59 个工具。通过 `/trial` 调用 `list_branches` 读取到两个分支。首次试调 `list_commits` 和直接调用 `get_commit` 均提示还需 `Code → Read`，已有的 `Commit → Read` 不足。更新本地令牌后两项均通过，详见 11.10。离线运行 `uv run --locked --offline python -m pytest -q tests/test_mcp_http.py`，7 项通过。

### 一次刷新如何跨越两次事务

1. **事务 A 读快照**。[service.py](../../apps/api/src/agent_studio/mcp/service.py) 使用 FOR SHARE 读取服务，确认启用状态和 revision，并读取同一版本的工具。转成纯数据对象后退出事务，归还连接。同一个 AsyncSession 还活着，底层连接已经可以被别的请求使用。
2. **事务外访问远端**。[operations.py](../../apps/api/src/agent_studio/mcp/operations.py) 建立连接，检查版本、能力和目录，验证 JSON Schema，计算摘要。摘要覆盖名称、描述、输入输出 Schema、annotations 和 execution，按键排序消除 JSON 对象属性次序的干扰。探测与预览在这里返回，刷新会重新取数，避免信任浏览器传回的 Schema。
3. **事务 B 先锁后比较**。对同一服务执行 SELECT FOR UPDATE，等待锁后用 populate_existing 读取数据库当前值。对比事务 A 的原始 revision。若已变化就返回 409。该检查也应用于失败记录，晚到的错误不能破坏已恢复的服务。
4. **原子发布**。按服务内工具原名比较，added 新建定义，changed 更换定义 ID，removed 删除工具记录，unchanged 保留原版本。只有成功批次才更新时间并清除 last_error。事务内同时推进 revision。失败时只更新失败码与 revision，保留旧目录和成功时间。数据库写入异常则回滚整个写事务。

假设两次请求都读到 r5。慢请求先出发，快请求先拿到写锁并提交 r6。慢请求随后取得锁，发现库里已是 r6，返回 409。规则是首个基于有效版本完成提交的请求获胜。行锁保护比较与写入之间的临界区，revision 识别网络等待期间发生的变化。删除同样先锁服务再查引用，由外键 RESTRICT 兜底。

### 试调路径

本机管理权限 → 明确确认执行 → 读取启用状态与已确认工具版本 → 事务外重新发现 → 核对远端定义摘要 → 短事务复核 revision → 注册这一个工具 → 审计和策略 → Harness 的 15 秒单次预算、零重试 → Schema 校验与实际 RPC → 返回 request_id、rpc_id、耗时和结构化结果。试调审计使用 mcp.trial.finished，跳过参数与结果正文，不伪造 Agent 或 Turn。停用可拦截尚未通过最终检查的调用，无法撤销已经发到远端的操作。

### 真实验收与故障复盘

- **数据库**　在 apps/api 执行 `uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade head`，同前缀执行 check、downgrade -1、upgrade head。再对 agent_studio 执行 upgrade head 和 check。两库均为 [436817e885ec](../../apps/api/migrations/versions/436817e885ec_create_mcp_servers_tools_and_references.py)。studio_app 对配置与目录有受限列写权限，无 TRUNCATE、改服务 ID 或写绑定权限。两库共六次越权写入返回 SQLSTATE 42501。首次创建遇到 ORM 自动插入空同步状态，改用显式 INSERT 列清单后通过。
- **真实管理接口**　在 apps/api 用 `uv run --locked --offline --env-file ../../infra/.env python -u -` 启动临时 Uvicorn，使用回环 HTTP、隔离库 studio_app 与独立会话。完成全部 11 个操作，验证非法命令、凭据与地址错配、非法来源、同名服务、停用、旧版本、缺少确认与非法参数。stdio 和带 Bearer 的 SDK 服务均查到 Vue 3.5.48，Cloudflare 公网检索实际返回文档，耗时 2,911 ms。审计与请求号一致。错误令牌刷新返回 502 和新 revision，保留旧目录及时间，恢复后刷新成功。未调用方舟。
- **真实竞争与受控故障**　用可延迟回包的本机 HTTP 对端模拟目录变化，数据库、路由、事务与锁均为真实实现。等待远端期间 checkedout 为 0，独立事务立即取得同一行 FOR UPDATE NOWAIT。并发编辑、并发刷新分别得到 200 和 409。编辑期间晚到的刷新失败、停用后晚到的成功均返回 409。注入重复主键触发 23505 后目录内容、版本、时间一同回滚。
- **引用与清理**　隔离库临时绑定 3 条，验证保留、变化、移除、同名重建、目标替换和删除拦截。移除引用后删除成功。两个独立工作进程先后启动，后者恢复 r2 和两个工具并重新调用 npm。为隔离库启动清理任务临时授予 turns 的 id 和 status 读取权，退出后已收回。两库新增三表均无验收残留，原有记录数量未变。
- **工程**　根目录 `pnpm api:generate`、`pnpm api:check`、`pnpm --dir apps/studio run typecheck` 通过。原有路径和模型契约无变动。apps/api 的 `uv run --locked --offline python -m pytest -q tests/test_middleware.py` 6 项通过。Windows 下验证 Uvicorn 的默认热重载 SelectorEventLoop 启动子进程报 NotImplementedError。根命令 `pnpm dev:api` 已指定 asyncio:new_event_loop，在当前 Python 3.12 下使用 ProactorEventLoop。原 8200 监听器曾无工作进程，隔离端口完成验收，联调前确认 /health 可用。

**面试追问**　为什么不用一个大事务保证一致性？PostgreSQL 事务无法回滚远端请求。把网络等待塞进行锁会占住连接并阻塞同服务的编辑。短事务配合修订号能拒绝过期快照，代价是冲突时需要重新发现。

## 11.8 · Studio MCP 管理中心已验收

从「能力库 → MCP 服务」或快速前往打开 [McpLibrary](../../apps/studio/src/features/mcp/McpLibrary.vue)。[SDK](../../packages/sdk/src/mcp.ts) 复用生成的 OpenAPI 类型，封装 11 个管理操作。浏览器只请求同源 Studio API，MCP 握手、会话和密钥均在 API 端处理。

1. [useMcp](../../apps/studio/src/features/mcp/useMcp.ts) 分页读取摘要，再并行获取选中服务的详情和引用。切换时取消旧读取，避免慢响应盖住当前服务。浏览目录只查 PostgreSQL，远端宕机时仍能读上一次保存的定义。
2. [ServerForm](../../apps/studio/src/features/mcp/ServerForm.vue) 保存名称、传输方式、受信启动配置或 HTTP 端点及凭据引用。改名保留目录，换连接前提示清空旧目录。修改携带 revision，冲突后放弃旧编辑并重新加载，不自动覆盖。
3. [ServerPanel](../../apps/studio/src/features/mcp/ServerPanel.vue) 分开处理连接测试、发现预览、保存目录。前两者不写目录。预览按新增、变化、移除、未变化分组，统计受影响的引用。保存只发 revision，API 重新读取远端，短事务校验版本并更新目录。远端在两次读取间可能变化，以提交后重读的目录为准。正式刷新失败也会推进版本，保留旧目录供查看，恢复连接并成功刷新后才开放试调。
4. [ToolTrial](../../apps/studio/src/features/mcp/ToolTrial.vue) 用必填属性生成 JSON 模板，用户确认后提交原始工具名、definition_id、revision 和参数。后端核对当前工具指纹和服务版本，复用 Registry、权限中间件与审计，最多执行一次。回执包含耗时、RPC 序号和请求 ID。连接丢失时结果可能未知，前端不重放。试调不经过模型，不创建 Turn，不写 Agent 授权。

### 浏览器实测

使用本机 Vite 5188 → FastAPI 8218 → PostgreSQL 隔离库 `agent_studio_migrations`，API 使用应用角色。真实外部请求仅查询公开数据，未调用方舟。

| 场景 | 结果 |
| --- | --- |
| stdio 内置依赖查询 | 发现并保存 2 个工具，展开 Schema，试调 get_npm_latest 得到 Vue 3.5.48，RPC #3，1223 ms |
| 本机带认证的 Streamable HTTP | 独立 SDK 端点发现 1 个工具，lookup_npm_version 返回 Vite 8.4.6，RPC #3，734 ms |
| 公网匿名 HTTP | Cloudflare 文档服务 2 个工具，窄屏检索 Cloudflare Workers overview 返回结构化片段，RPC #3，3988 ms |
| 断线与恢复 | SDK 预览完成后停服，提交失败，刷新页面仍有 1 个工具且试调禁用。恢复后握手成功仍需刷新，保存后恢复试调 |
| 并发及引用 | 两个标签同时打开 r4，一个停用到 r5，另一个保存被拒，重载仍停用。隔离库临时插入一条引用，显示工具和 Agent 链接并阻止删除，解除后可删除 |
| 交互 | 1280×760 双栏、390×844 列表和详情切换、工具检索、未保存保护、改名、启停、删除和页面重载。通过 `pnpm --dir apps/studio run build` |

**面试追问**　为什么试调前既查 definition_id 又比指纹？前者标识库里这一次定义，能区分同名工具被移除后重建。后者防止远端在上次保存之后静默改变参数或语义。两者都通过，也只允许本次确认的试调。11.9 再实现 Agent 逐工具绑定和运行前复核。

## 11.9 · Agent 绑定与 Skill 联动已验收

管理中心负责服务和目录。编辑器决定某个 Agent 能用其中哪些版本。运行时每次分发前重新检查，Skill 只能使用已经获得的能力。

**迁移与兼容**　两个数据库已升级到 [6bac042d592b](../../apps/api/migrations/versions/6bac042d592b_agent_mcp_grants.py)，为绑定增加可选的技能映射名和按 Agent 查询的索引，应用角色增加指定列 INSERT 与 DELETE，无 UPDATE。旧草稿没有 MCP 授权。11.4～11.6 的 STUDIO_MCP_GRANTS、STUDIO_MCP_HTTP_SERVERS 和 STUDIO_MCP_SKILL_ALIASES 只供独立诊断，Studio 不再启动这组连接或合并其权限。要沿用旧配置，在管理中心重新发现并在编辑器逐项确认。HTTP 凭据仍由服务端管理。原有本地工具权限独立生效，同名本地工具优先满足技能依赖。

### 一次请求的先后顺序

1. [编辑器](../../apps/studio/src/features/mcp/McpBindings.vue) 通过 `GET /api/agents/{id}/mcp-options` 获取候选元数据。选择后用 POST 预览技能依赖，技能库用 GET 检查已保存授权。预览无写权限。受信 stdio 预填同名映射，HTTP 可填写 Skill 声明的业务名，也可直接依赖完整的模型工具名。映射只改变名称，不转换参数，使用前须核对输入契约。
2. [保存草稿](../../apps/api/src/agent_studio/agents/service.py) 先按 revision 锁 Agent，再按服务 ID 排序加共享锁，读取最新定义，校验技能策略，更新草稿与授权后一起提交。只在 `agent_mcp_tools` 保存 server_id、原名、definition_id 和 skill_alias。省略 mcp_tools 保留旧选择，显式空数组撤销全部。归档释放引用。冲突时按服务与原名三方合并，双方都改动的授权以最新服务器版本为准。
3. 读取草稿时对 Agent 加共享锁，将两次查询组装成同一修订的纯数据快照。事务结束后，[load_access](../../apps/api/src/agent_studio/mcp/dynamic.py) 用快照与当前授权、启用且刷新有效的目录取交集，再按可用工具构建 Skill 目录。必需依赖缺失会阻止新绑定，既有技能允许保留供修复，不能因此阻止撤权。缺可选依赖仍能使用其余能力。
4. Loop 只向模型公布本轮允许的名称与 Schema。工具名由服务 UUID 和原名生成，映射只在技能提示中出现。审计、策略、并发许可与超时沿用原执行链。[BoundTool.invoke](../../apps/api/src/agent_studio/mcp/dynamic.py) 先用独立短会话检查授权，再按需握手和发现，比较实时指纹，复核数据库，最后通过已有适配器校验参数并发送一次 tools/call。网络等待期间不占数据库连接。工具完成或取消后关闭连接。
5. 步骤事件记录服务名、服务 ID、定义 ID、原名、模型调用引用、RPC 序号、耗时和受控结果摘要。SSE 与历史补读共用这些事件。第三方原始输出不写入时间线。模型拿到工具结果后继续决策。

### 设计取舍与面试追问

- 为什么不在应用启动时注册全部服务？逐次按需连接能及时应用新配置，避免空闲连接和跨 Agent 授权污染。代价是握手与发现计入工具超时。后续可按目标与凭据版本复用连接，保留每次分发的授权校验。
- 为什么检查两次？第一处拦住模型决策或并发排队期间的撤权。第二处拦住远端握手与发现期间的撤权。最后一次数据库检查与远端执行无法放进同一事务，已经发出的 RPC 无法通过撤权追回。运行中的模型可能仍看到本轮初始定义，新增权限从新 Turn 生效。
- 为什么不能按工具名自动换版？模型名保持稳定只解决寻址。定义 ID 区分同名重建，指纹识别尚未刷入数据库的远端变化。定义未变也不能保证远端内部行为没有改变。

### 实测记录

真实浏览器 5189 → FastAPI 8219 → 隔离库应用角色。禁用本地工具，临时为 dependency-upgrade-review 设置必需 npm、可选 GitHub，为 release-summary 设置两个可选依赖，开发库技能未修改。

| 场景 | 实测结果 |
| --- | --- |
| Agent A 在编辑器只选 npm，再绑定技能 | r3 刷新后保留选择。显式激活技能，方舟 deepseek-v4-1-flash-economy-261017 两次决策，stdio 的 get_npm_latest 返回 Vue 3.5.48，2.13 秒，RPC #3。输入 4000、输出 378。重载后时间线还原原定义和来源 |
| 决策中撤权 | 第二个真实 Turn 进入 model-1 running 后用草稿 API 撤权到 r4。模型仍选择旧工具，执行前 TOOL_FORBIDDEN，审计 denied、无 RPC 序号，模型说明无法访问。输入 3994、输出 295。两次 Turn 合计 8667 tokens |
| Agent B 与撤权后的 A | 必需依赖缺失时显式调用均为 SKILL_UNAVAILABLE，未请求模型。可选依赖缺失仍可用。新绑定缺依赖、重复工具和错误版本均返回 422 |
| 独立 SDK 的本机 HTTP 版本实验 | v1 查询 Vite 8.4.6。v2 增加参数和另一个工具，刷新前指纹差异触发 MCP_REVIEW_REQUIRED，刷新后旧版本拒绝。复核后只恢复原工具，新增工具未授权。将 tools/list 暂停后撤权再放行，远端 tools/call 计数维持在两次成功调用，网络等待与结束时借出连接均为 0 |
| 生命周期与竞争 | 停用、替换目标、还原同名服务依次显示 disabled、removed、changed。浏览器确认新版本到 r7，重置和撤权到 r8 后指定技能不可用。相同 revision 并发保存一胜一 409，归档释放引用。临时记录、进程和隔离库临时授权已清理 |

在 apps/api 按 11.7 的 Alembic 命令执行隔离库 upgrade、check、downgrade -1、upgrade，再对开发库 upgrade、check。根目录执行 `pnpm api:generate`、`pnpm api:check`、`pnpm --dir apps/studio run build`。后端 MCP HTTP、Turn 生命周期、Skill、Middleware 和 OpenAPI 的 23 项离线回归通过。默认 8200 热重载中曾超时，恢复后经 5176 实查开发库可选 2 个工具，原草稿授权 0 个。公网第三方服务从绑定到模型调用的完整验收留给 11.10。

## 11.10 · D11 完成条件

1. 选择一个此前没有专用适配代码、协议兼容的真实第三方 MCP 服务。记录服务、协议版本、传输和所选工具。通过 Studio 配置连接、测试、发现、试调、授权给 Agent 并保存，刷新后重读。全程不为这个服务修改 Python 或前端业务代码。
2. 经授权后从 Studio 发起真实模型对话，明确禁用同名本地替代路径。用时间线、请求记录和可核验的业务结果证明命中第三方。再撤权并验证后端拦截、对端未收到调用。
3. 对照 11.3～11.9 已有证据，补验重连、Schema 变化、超时、取消、连接释放及旧 Agent 兼容。故障注入单列，不替代第三方实测。集中补必要回归测试，记录设计取舍、失败案例与面试追问。
4. 将通过项和未通过项写入[进度](../progress.md)。缺少外部授权或兼容端点时标明具体阻塞，保留待验收状态。D11 确认后补 [10.6 技能管理](day-10.md)，随后进入 [D12](day-12.md)。

### GitLab 第三方实测记录

GitLab.com 通过 Streamable HTTP 协商到 2025-11-25。以下结果是验收时的快照，分支和工具数量会变化。

- 提交查询。通过 Studio 的试调 API 调用 `list_commits`，输入 `{"project_id":"<group>/<project>","ref_name":"master","first":5}`。默认分支是 main，指定 master 得到 5 条提交，首条为 aa7720fa。
- 代码变更。将返回的完整 SHA 传给 `get_commit`，传入同一 project_id 和 `"include":["diff"]`。先用 `"diff_detail":"stats"` 读统计，再用 `"diff_detail":"full_patch"` 读补丁。15 个文件共增加 915 行、删除 13 行。逐文件与本地 `git show` 对照，统计和补丁内容一致，核对时忽略末尾换行。
- 合并请求。当前无打开的 MR。读取已合并的 !6，调用 `get_merge_request` 时用 `"include":["diffs"]` 和 `"detail":"full_patch"`。设 `diffs_first=5`，第二页把 endCursor 传给 diffs_after。两页 diffHeadSha 一致，共 9 个不同文件，增加 359 行、删除 8 行，未发现截断。
- 真实对话。经 5176 代理调用 Studio API，临时 Agent 草稿保存后重读，仅授权 list_branches，本地工具 0 个。一次 Turn 的 SSE 历史依次为模型选工具、GitLab RPC 5 成功、模型回答 master 的短号 aa7720fa。两次推理共输入 1768、输出 135，合计 1903 Token。提交补丁和 MR 补丁仅用于试调，未发给模型。
- 撤权。移除草稿绑定后，旧快照加载到的远端工具为 0。直接调用撤权前保留的工具对象得到 TOOL_FORBIDDEN，在该次调用中未观察到外部 DNS 解析或连接尝试。临时 Agent、会话、Turn、13 条事件均已清理，保留 GitLab 服务及目录。此轮覆盖 API、SSE 和真实模型，未另做浏览器点击回归，也未让模型审查代码。

## 用 GitLab 复盘一次完整调用

**一句话**　模型负责提议去查哪个工具，Studio 后端负责决定能不能查、带什么身份去查、把结果交还给谁。GitLab 只处理它收到的协议请求。

### 先弄清是谁在和谁说话

| 角色 | 在本项目里是谁 | 负责什么 |
| --- | --- | --- |
| 操作者 | Studio 网页 | 配置连接、复核定义、按 Agent 授权，查看步骤和回答 |
| MCP Host | FastAPI 内的 Agent Runtime | 管理模型上下文、工具注册表、权限、预算、审计和工具结果 |
| MCP Client | 后端为本次调用建立的连接 | 协商协议、列举工具、关联请求和响应、关闭连接 |
| MCP Server | GitLab 的 MCP 端点 | 声明工具，按 GitLab 身份和项目权限执行查询 |
| 模型 | 方舟上的对话模型 | 根据问题和可见 Schema 选择工具、生成参数，再读结果组织答案 |

网页和 FastAPI 通过 HTTP 与 SSE 交互。模型通过 Tool Calling 提议调用。Client 与 Server 传输 JSON-RPC，stdio 通过子进程的标准输入输出传输，Streamable HTTP 通过 HTTP 请求并接收 JSON 或 SSE 响应。浏览器收到的步骤事件由平台持久化和补读，不能把它等同于远端 MCP 响应流。

### 为什么查一个分支会出现 RPC 5

用问题「master 现在指向哪个提交？」回放。项目默认分支为 main，省略目标分支就可能查错。下面是实际路径的简化表示，省略凭据、项目路径和协商字段。

~~~text
Studio 管理端                      先发现 59 个工具，给临时 Agent 只勾选 list_branches
Turn 启动                         读取草稿版本和当前授权，取交集，注册 1 个远端工具
方舟第一次决策                    返回模型工具名、参数和 tool_call_id
策略、预算、注册表                 还原服务 ID 和原名，检查当前授权
Client → GitLab  1                server/discover → -32601
Client → GitLab  2                initialize → 协商 2025-11-25
Client → GitLab  通知             notifications/initialized → HTTP 202
Client → GitLab  4                tools/list → 比对已保存的定义指纹
后端                              再查授权，用 JSON Schema 校验参数
Client → GitLab  5                tools/call(list_branches, arguments) → master 指向 aa7720fa
后端                              关闭连接，按 tool_call_id 回填 role=tool 消息
方舟第二次决策                    根据分支记录形成最终回答
Studio                            展示时间线、流式文本与用量，断线可按事件序号补读
~~~

这里的 5 是本项目 HTTP 传输层分配的序号。它对每次 POST 递增，初始化通知占用一次计数但报文没有 id。不同协议和分页数会改变序号。模型的 tool_call_id 配对模型消息，RPC id 配对单次协议请求，Turn ID 关联整轮记录，事件 sequence 用于断线补读。四者不能混用。

### 做过前端后端开发，怎样记住这条链

可以把 tools/list 想成远程接口目录，把 inputSchema 想成运行时可校验的入参声明。模型相当于一个能动态选择接口的调用方。TypeScript 编译通过不能保证它给的 JSON 合法，所以在 [Adapter](../../apps/api/src/agent_studio/mcp/adapter.py) 里仍要校验参数。返回值要回填给正确的模型调用。模型从未持有 GitLab 令牌。

| 问题 | 决定答案的地方 |
| --- | --- |
| 为什么能发现 59 个却只给模型 1 个？ | 管理目录描述服务能力。授权表按 Agent、服务 ID、原名和确认版本限制范围。[load_access](../../apps/api/src/agent_studio/mcp/dynamic.py) 用快照与实时授权取交集 |
| 为什么目录里有工具也会报权限不足？ | Studio 决定是否允许发出请求，GitLab 判断令牌的项目权限。实测读提交还需 Code → Read。补平台授权无法修复 GitLab 侧拒绝 |
| 为什么模型已经选中，还要检查两次？ | 模型思考与排队期间可能撤权，握手和发现期间也可能撤权。前者查库失败就不联网，后者可完成握手但不得发送 tools/call。已发出的请求无法靠撤销本地配置追回 |
| 为什么每次都重新发现？ | 已保存目录方便浏览和生成模型 Schema。调用前比较指纹，防止远端已变。代价是握手和发现耗时。每次调度独立开短会话，等待 GitLab 时不借用数据库连接 |
| 两个服务都有同名工具怎么办？ | 用服务 UUID 和原名生成模型可用的唯一名称，由本轮注册表反查原始身份。远端同名重建后 definition_id 已变，需重新确认。Skill 映射只对应名称，不能提权 |
| GitLab 写操作超时怎么办？ | 请求开始发送后发生断线或超时，远端可能已经执行。平台将不确定的结果标为 TOOL_OUTCOME_UNKNOWN，停止当前循环，先查业务状态。查询与写操作都不靠盲目重放恢复 |
| 开通了 list_branches 就只能看 master 吗？ | 当前是逐工具授权，参数范围仍受 GitLab 令牌和服务端规则限制。若产品要限定项目或分支，还需在分发前加业务参数策略。提示词不能充当访问控制 |

### 收尾证据与边界

- 本轮使用现有 GitLab 服务，经 5176 代理执行只读连接测试与 /trial。协商 2025-11-25，目录 59 项，连接测试 4406 ms。list_branches 使用 URL 编码的项目路径作为 id，search 为 ^master$，per_page 为 1。结果耗时 929 ms、RPC 5、短号 aa7720fa。两处耗时来自不同操作。与 git rev-parse --short=8 gitlab/master 一致，git show aa7720fa --shortstat 也复核了 15 个文件、+915/-13。此轮未向模型发送数据。
- 前次真实模型 Turn 通过 Studio API 调用，1903 Token 是那次的用量。试调能证明工具能用，模型决策、工具步骤与下一次模型回答才构成自动调用的证据。GitLab 端没有提供独立访问日志，撤权依据是客户端拒绝及未发起连接。11.9 的受控 HTTP 服务另有实际收包计数。
- GitLab 接入时补了通用握手和凭据兼容，未编写 GitLab 专用业务工具。当前兼容路径为无会话 ID 的 2025-11-25 服务，未覆盖一切协议变体。11.8、11.9 已分别实测浏览器管理、绑定与时间线，GitLab 案例用 Studio API 验收，未重复整套页面操作。
- [离线回归](../../apps/api/tests/test_mcp_http.py) 新增 4 种分发情形。只替代数据库授权返回值，回环 TCP 端实际统计方法。起步已撤权时零请求，发现期间撤权或 Schema 改变时零次 tools/call，有权且定义一致时调用一次。与原有重连、取消、超时、错误分类测试一起通过根目录 pnpm test。数据库并发和真实外部结果见 11.7～11.10 的实测记录。

**下一步**　[10.6 技能管理](day-10.md#skill-management) 以现有版本、引用资源和逐工具授权为基础，让用户在 Studio 编写可反复使用的任务步骤。
