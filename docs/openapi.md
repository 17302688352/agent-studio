# D04 · 04.5 从 FastAPI 生成 TypeScript 类型并接入 CI

接续 [04.4 草稿接口](steps/day-04.md)。目标是让后端字段变化能在提交时被发现。以保存草稿为例，前端可以直接引用后端的请求模型。

```ts
import type { components, paths } from '@agent-studio/sdk/openapi'

type SaveDraft = components['schemas']['AgentDraftSave']
type SaveResponse = paths['/api/agents/{agent_id}/draft']['put']['responses']
type SavedDraft = SaveResponse[200]['content']['application/json']
type Conflict = SaveResponse[409]['content']['application/json']
```

## 日常操作

1. 修改 FastAPI 路由、请求模型或响应声明。在仓库根目录运行 `pnpm api:generate`。
2. 检查 `git diff -- apps/api/openapi.json packages/sdk/src/openapi.d.ts`。两份文件由工具生成，随代码提交。首次生成时文件尚未跟踪，可以直接打开查看。
3. 运行 `pnpm api:check` 检查两份产物是否最新，再用 `pnpm typecheck` 找出需要修改的前端调用点。

| 阶段 | 实现 | 结果 |
| --- | --- | --- |
| 导出 | `pnpm api:export` 执行 [Python 脚本](../apps/api/scripts/export_openapi.py)，直接调用 app.openapi() | 生成稳定排序的 [openapi.json](../apps/api/openapi.json)，无需启动服务、连接数据库或调用模型 |
| 生成 | `pnpm api:types` 通过 openapi-typescript 读取 JSON | [openapi.d.ts](../packages/sdk/src/openapi.d.ts) 仅声明类型，packages/sdk 通过 exports 暴露入口 |
| 消费 | [Studio 调用点](../apps/studio/src/chat-stream.ts) 通过 workspace 依赖导入 paths 和 components | 发送前用 satisfies 检查请求体，复用 TokenUsage。SSE 事件的拆帧、解析与运行时校验仍由消费端处理 |

## CI 和实际验收

[GitHub Actions](../.github/workflows/ci.yml) 在 push 和 pull_request 时按锁文件安装依赖，依次运行 `pnpm api:check`、`pnpm test`、`pnpm build`。测试步骤提供离线占位配置，无需生产凭据。当前 CI 没有启动 PostgreSQL，不覆盖迁移或 SQL 一致性。

本地已验证冻结安装、契约检查、62 项后端测试、13 项前端测试和 Studio 构建。导出的 JSON 与运行中 API 的 /openapi.json 一致。提交 `d11dfa2` 的 [GitHub Actions verify](https://github.com/17302688352/agent-studio/actions/runs/51088428826) 全部通过。

**故障复盘** 在临时目录分别放入过期 JSON 和声明文件，两次检查均失败。再仅在内存中将请求字段 question 改成 prompt，Studio 的请求体触发 TS2353。前两次验证是否忘记生成，第三次验证生成后调用方能否继续编译。

**面试追问** 为什么生成了 TS 类型还会有 422？TS 的 number 可以表达 4097，服务端要求 max_tokens 是 1 到 4096 的整数。可选模型还取决于服务端当前配置。编译检查字段结构，Pydantic 和业务层在运行时验证取值，前端根据错误路径定位输入框。
