# agent-studio 协作约定

## 接续学习

1. 先读 [进度](docs/progress.md)，按[实战计划](agent-studio-v1-plan.md)定位当前小步。D01.2 和 STEP 01.2 表示同一步。
2. 只在 agent-studio 内开发。agenthub、mini-hub 与 monorepo/engineering-lab 只读，参考设计和实测结果，独立实现。
3. 每步说明要解决的问题、实现原因和验收条件。遇到 Python 和后端概念时，用熟悉的 TypeScript、Node.js 或 NestJS 作对照，并指出差异。
4. 学习者先写核心逻辑。需要帮助时依次给提示、伪代码、最小修改建议。助手负责实现和运行自动化测试，简述覆盖范围与故障发现，学习者优先动手实现业务逻辑。助手可以协助工程样板和文档。
5. 验收后记录真实命令、结果与未验证项，等待学习者确认再进入下一步。仅约定变化时更新本文件。每个核心模块完成后记录设计取舍、故障案例和面试追问。
6. 每个 STEP 完成后，助手核对变更范围，给出对应的 Conventional Commit 中文提交文案，由学习者执行提交。Python 后端由学习者优先动手，助手逐步讲解、检查和协助排错。
7. 概念题直接纠正关键误区并继续当前任务，避免为每个概念另设实验。保留工程验收与核心机制的故障实验。

## 工程边界

- 独立应用放在 `apps/`，可复用能力放在 `packages/`。按需建目录。应用禁止互引源码。
- 内部包命名为 `@agent-studio/*`，内部依赖显式使用 `workspace:*`。跨包只通过 `exports`，公共逻辑与界面分离。
- 在仓库根目录使用 pnpm。用 `pnpm list -r --depth -1 --json` 核对项目范围。新增可运行任务时同步记录实际入口。
- Studio 用 `pnpm dev:studio` 启动。根目录运行 `pnpm typecheck` 和 `pnpm build` 检查工作区。只构建 Studio 时用 `pnpm --dir apps/studio run build`。
- Python 3.12 工程归属 `apps/api`，用 uv 独立管理。HTTP 类型以 OpenAPI 为准，流式事件另做契约验证。
- 根目录用 `pnpm dev:api` 启动后端，默认监听 127.0.0.1:8200。用 `pnpm test:api -q` 跑后端测试。`pnpm test` 为统一测试入口，当前仅包含 API。
- 自主实现 Agent 运行机制。RAG、Skill、MCP、Harness、Middleware、子 Agent、确定性业务执行、Agent 评测均为 P0。

## 验收与凭据

- 根据变更范围检查项目发现、类型、测试和构建。模型、数据库、外部接口以实际调用为验收依据。故障注入可用于异常测试，记录时区分两者。
- 密钥仅由服务端从本地环境或部署环境获取。示例只列变量名。前端、日志、配置快照、文档和提交中不得出现真实凭据。
