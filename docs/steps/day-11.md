# D11 · MCP 双端、运行时和 Studio 完整交付

[实战计划](../../agent-studio-v1-plan.md) · [D10 技能](day-10.md) · [D12 RAG 语料](day-12.md) · [进度](../progress.md)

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

前五步预计 6.75～8.75 小时。11.5 结束时按实际互通情况复估后五步。11.10 验收后再结束 D11，余项写进进度，不能移到 D12 或产品打磨阶段。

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

**正式模块已迁移，运行接入待实现。** 协议、Client 和 Server 位于 [agent_studio/mcp](../../apps/api/src/agent_studio/mcp/)。探针和两个命令行入口保留，scripts.mcp_protocol 仅兼容旧导入。Runtime 后续依赖发现、列举、调用和关闭操作，保留 D07 本地实现和 D10 Skill。11.6 增加 HTTP 传输时，Loop 无需知道连接类型。

迁移后复验原探针与 Server 入口、正式 Client 并发启动、发现与列举，正常退出且 pending 为空。相同诊断命令的 npm 仍返回 Vue 3.5.48，GitHub 返回 TOOL_RATE_LIMITED，核对匿名 API 额度剩余 0。已用受控结果确认诊断入口成功返回 0、工具失败返回 1。待配额恢复后补验迁移后的 GitHub 成功路径。

### 11.4-A 动态工具目录已验收

[catalog.py](../../apps/api/src/agent_studio/mcp/catalog.py) 使用服务 ID 和原始名称做授权键。完整原名参与 UUIDv5，最多 27 个清洗后的字符用于可读前缀，整体不超过 64 个 ASCII 字符。展示名和模型别名不用于授权。11.7～11.9 由 Studio 保存的服务目录和 Agent 绑定提供数据。

在 apps/api 用 `uv run --locked --offline python -u -` 启动两个独立的自建 stdio Server，以两个固定 UUID 模拟平台持久化的服务 ID。各自发现两个同名工具，共四个模型别名。倒序重建和新解释器重算保持一致。空权限、跨服务错配、部分及全部授权符合预期。比较原始 Schema、嵌套引用、枚举、必填、额外字段和版本正则，双向修改副本互不影响。

临时验收代码从别名查回 server_id 和 remote_name，再从连接表选择 Client。A 查询 npm Vue 3.5.48，B 查询对应 GitHub 标签，核对只有目标 Client 的请求序号递增。GitHub 返回 TOOL_RATE_LIMITED，两进程退出码均为 0，pending 均为空。另用 B 的稳定 ID 启动新连接并单独授权 npm，返回 Vite 8.4.6。未调用方舟。

内联边界验收覆盖两种清洗后同名、超长相同前缀、中文和表情、6 种非法元数据、已授权与未授权的重复声明。仅在受控实验中强制两个工具生成同一别名，确认拒绝覆盖。目录按服务构建，跨服务注册时仍需由 Registry 拒绝冲突。冻结 dataclass 只能防止属性重新赋值，Schema 副本仍需按只读方式使用。

### 11.4-B 当前动手

在 apps/api 已执行 `uv add "jsonschema>=4.22,<5" "referencing>=0.35,<1"`，`uv lock --check --offline` 通过。用发现的两份 Schema 独立验证合法参数及 required、enum、additionalProperties、pattern 拒绝路径。只发送发现和列举两个 RPC。另验证非法 Schema 和未解析引用会抛错。这些结果只覆盖依赖和 Schema，Registry 尚未接入。

学习者修改 [tools/registry.py](../../apps/api/src/agent_studio/tools/registry.py)，新增 mcp/adapter.py。本地 ToolSpec 和 MCP 适配器提供一致的参数描述与调用方法。Registry 保留 definitions、list_tools、execute、can_retry 及统一结果，旧 Pydantic 模型、Skill 和本地 handler 继续工作。注册时按 [MCP Schema 规则](https://modelcontextprotocol.io/specification/2026-07-28/basic) 检查方言与结构，复用 Draft202012Validator。使用空 referencing.Registry 限制解析来源，保留文档内引用，禁止自动联网。请求时先验证模型参数，失败不得发出 tools/call。使用本轮授权目录和已建立连接，关闭仍由连接持有者负责。

### 11.4 运行接入与验收范围

1. **发现与命名**　将服务稳定 ID 与原始工具名作为工具身份，生成模型可用的唯一名称并保存反向映射。不同服务、本地工具和 Skill 内部工具同名时不覆盖。展示名称变化不改变原授权。
2. **校验与执行**　复用 Tool Registry 的定义、分发与结果接口。本地工具沿用 Pydantic，MCP 工具按发现的 inputSchema 动态校验，保留引用、枚举和必填字段。未知或不支持的 Schema 给出原因。禁止为每个外部工具手写参数类或专用分支。
3. **权限与 Skill**　先计算本轮可用业务工具，再筛选 Skill，最后注册内部读取工具。保存绑定、依赖检查、工具发布给模型、Middleware 拦截共用同一授权规则。为旧 Skill 保留明确的业务名映射，不按同名自动授权。仅有 MCP 工具的 Agent 也能进入 Loop。
4. **执行控制**　调用复用 Harness 的剩余预算、并发、取消和审计。区分协议、连接及工具业务错误，只有平台确认只读且故障可重试时才重试。明确连接归属和释放点，避免每次工具调用单独启动进程。时间线记录脱敏服务标识、工具名、耗时和结果。

验收使用本地与 MCP 同名工具、一个新增动态工具、非法参数及未授权请求。验证调用命中预期服务，拒绝时没有发出工具请求，旧版 Skill 仍可用。记录本地工具与 MCP 工具的选择、参数、结果和错误差异。

## 11.5 · SDK 互通和真实模型验收

- 记录双方支持的协议版本与 SDK 版本。分别用独立 SDK 客户端访问自建 Server、自研 Client 访问兼容的独立服务，完成发现、列举、真实调用和错误返回。互通受阻时记录具体缺口。
- 经学习者授权后，从 Studio 让真实 Agent 查 npm，再根据返回版本查 GitHub。关联模型调用 ID、MCP 请求 ID 和 Turn 时间线，核对实际来源、权限、延迟、累计 Token 和进程回收。保留 D07 同题对照，区分真实调用和受控故障。
- 复盘客户端如何匹配响应、谁释放连接、SDK 能替代哪些内部实现。11.6 复用客户端接口，避免另建一套工具注册和执行链。

## 11.6 · Streamable HTTP 与连接授权

- 部署能实际访问的 Streamable HTTP 对端，复用 11.3 的调用接口和 11.4 的工具适配。至少对照一次 stdio 与 HTTP 的发现、调用、结构化结果和失败分类。兼容的 SDK 可承担传输细节，保留已验收的上层契约。
- 服务端管理允许访问的目标、认证方式和凭据引用。校验目标地址与重定向，限制连接、请求时限和响应体积。浏览器、草稿、时间线和日志均不包含密钥。按部署环境限制管理入口，D16 前沿用本机管理边界。
- 验证授权成功与失效、超时、断线、重新连接和关闭。重连后重新检查能力。区分本地停止等待、对端停止执行和结果未知，禁止因断线自动重放有副作用的调用。

## 11.7 · 服务、工具目录与管理 API

- **数据归属**　服务记录持有稳定 ID、展示名、传输方式、受控启动配置或远端地址、凭据引用、启停及修订号。工具目录保存原名、描述、Schema、摘要及最近发现时间。连接对象只在进程内维护，重启从持久配置重新连接。
- **管理操作**　提供创建、查询、编辑、启停、删除、引用查询、连通测试、发现与刷新、单工具试调。保留旧数据，配套迁移和应用角色权限。生成 OpenAPI 与 TypeScript，Studio 经 SDK 调用。试调同样做授权、参数校验、预算和审计。
- **变化处理**　远端发现放在数据库事务外，成功后检查修订并原子更新目录。刷新失败保留上次成功快照并显示失效原因。新增项默认未授权，移除或参数不兼容时阻止旧绑定执行并提示复核。服务目标替换后重新确认授权。被引用的服务先处理引用再删除。
- **验收**　重启 API 后可重读配置和目录，两个并发编辑不会互相覆盖。实测刷新失败、同名冲突、Schema 变化和引用阻止删除。

## 11.8 · Studio 管理中心

- 在能力库新增 MCP 服务列表，展示连接方式、启用状态、连通状态、工具数和刷新时间。支持创建、编辑、测试连接、启停与删除。stdio 选择服务端受信任的启动配置，不接收任意命令。
- 服务详情提供工具搜索、参数说明、单工具试调、引用关系和失败反馈。刷新时展示新增、变更、移除及授权影响。对停用、删除和有副作用的试调明确影响并确认。
- 在真实浏览器完成创建、刷新页面、编辑、试调、断连恢复和删除未引用服务。记录请求、结果与错误恢复，检查窄屏和表单未保存提示。

## 11.9 · Agent 绑定与 Skill 联动

- 编辑器按服务逐项选择工具，保存稳定服务 ID、工具名及确认过的定义版本。沿用草稿 revision、重置和冲突合并。旧草稿不自动获得权限，服务刷新不得扩大已授权集合。
- 运行时用 Agent 绑定、当前服务策略和可用目录算出有效工具，再做 Skill 依赖检查。发现、模型可见定义、实际分发和审计使用一致的工具身份。每次分发前核对停用及撤权，保留 D15 发布快照需要的版本信息。
- 使用两个 Agent 验收不同权限。真实 Skill 调用获准工具，未授权 Agent 无法调用。撤权后必需依赖缺失的 Skill 不可用，可选依赖缺失的 Skill 仍可用。时间线能看出服务、原工具、结果、耗时和失败原因。

## 11.10 · D11 完成条件

1. 选择一个此前没有专用适配代码、协议兼容的真实第三方 MCP 服务。记录服务、协议版本、传输和所选工具。通过 Studio 配置连接、测试、发现、试调、授权给 Agent 并保存，刷新后重读。全程不为这个服务修改 Python 或前端业务代码。
2. 经授权后从 Studio 发起真实模型对话，明确禁用同名本地替代路径。用时间线、请求记录和可核验的业务结果证明命中第三方。再撤权并验证后端拦截、对端未收到调用。
3. 对照 11.3～11.9 已有证据，补验重连、Schema 变化、超时、取消、连接释放及旧 Agent 兼容。故障注入单列，不替代第三方实测。集中补必要回归测试，记录设计取舍、失败案例与面试追问。
4. 将通过项和未通过项写入[进度](../progress.md)。缺少外部授权或兼容端点时标明具体阻塞，保留待验收状态。D11 确认后补 [10.6 技能管理](day-10.md)，随后进入 [D12](day-12.md)。
