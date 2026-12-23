# agent-studio 协作约定

## 接续学习

1. 先读 [进度](docs/progress.md)，按[实战计划](agent-studio-v1-plan.md)定位当前小步。D01.2 和 STEP 01.2 表示同一步。
2. 只在 agent-studio 内开发。agenthub、mini-hub 与 monorepo/engineering-lab 只读，参考设计和实测结果，独立实现。
3. 每步说明要解决的问题、实现原因和验收条件。遇到 Python 和后端概念时，用熟悉的 TypeScript、Node.js 或 NestJS 作对照，并指出差异。
4. 学习者优先手写后端和 Agent 核心逻辑。需要帮助时依次给提示、伪代码、最小修改建议。前端页面、接口调用与交互默认由助手实现，向学习者简述目录结构和数据流。视觉偏好为 iOS 和硅谷科技产品的极简风格，可参考 Mobbin 的优秀案例，重视文字层级、留白和交互反馈。
5. 验收后记录真实命令、结果与未验证项，等待学习者确认再进入下一步。仅约定变化时更新本文件。每个核心模块完成后记录设计取舍、故障案例和面试追问。
6. 每个 STEP 完成后，助手核对变更范围，给出对应的 Conventional Commit 中文提交文案，由学习者执行提交。Python 后端由学习者优先动手，助手逐步讲解、检查和协助排错。
7. 概念题直接纠正关键误区并继续当前任务，避免为每个概念另设实验。保留工程验收与核心机制的故障实验。
8. 默认讲清调用流程、关键输入输出和设计取舍，直接进入实战。除非学习者主动要求，不安排阅读 SDK 或框架源码。
9. 按 20 天交付 V1 的节奏推进。每步聚焦一个能实际使用或验证的能力，合并紧密相关的改动，避免反复细分和为低概率场景提前扩展。优先完成核心功能并理解原理。
10. 学习者重点手写数据模型和业务逻辑。已授权范围内的数据库终端操作、迁移核对、权限检查和多连接验收由助手执行，简要讲清原理、实际结果和清理情况。并发实验优先使用隔离库。

## 工程边界

- 独立应用放在 `apps/`，可复用能力放在 `packages/`。按需建目录。应用禁止互引源码。
- 内部包命名为 `@agent-studio/*`，内部依赖显式使用 `workspace:*`。跨包只通过 `exports`，公共逻辑与界面分离。
- 在仓库根目录使用 pnpm。用 `pnpm list -r --depth -1 --json` 核对项目范围。新增可运行任务时同步记录实际入口。
- Studio 用 `pnpm dev:studio` 启动。根目录运行 `pnpm typecheck` 和 `pnpm build` 检查工作区。只构建 Studio 时用 `pnpm --dir apps/studio run build`。
- Python 3.12 工程归属 `apps/api`，用 uv 独立管理。HTTP 类型以 OpenAPI 为准，流式事件另做契约验证。
- HTTP 契约变化后在根目录执行 `pnpm api:generate`，随接口提交 `apps/api/openapi.json` 和 `packages/sdk/src/openapi.d.ts`。用 `pnpm api:check` 只读校验。前端通过 `@agent-studio/sdk/openapi` 导入类型，详见 [04.5 契约与 CI](docs/openapi.md)。
- 根目录用 `pnpm dev:api` 启动后端，默认监听 127.0.0.1:8200。用 `pnpm test:api -q` 跑后端测试，`pnpm test:studio` 跑前端测试。`pnpm test` 依次执行两套测试。
- 自主实现 Agent 运行机制。RAG、Skill、MCP、Harness、Middleware、子 Agent、确定性业务执行、Agent 评测均为 P0。

## 验收与凭据

- 普通知识点优先用真实接口、浏览器和日志手动验收。沿用未受改动影响的验收结果，避免反复全量验收。记录时区分真实外部调用和本地故障注入。
- 保留已有 `*.test.mjs` 和 `test_*.py` 文件。暂停逐轮新增和执行自动化测试，模块结束时由助手集中评估和处理。安全、数据一致性、并发和资源释放等关键逻辑允许随改动做针对性验证。
- 密钥仅由服务端从本地环境或部署环境获取。示例只列变量名。前端、日志、配置快照、文档和提交中不得出现真实凭据。
