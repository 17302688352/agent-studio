# D05 · Studio 工作区

| 步骤 | 交付内容 |
| --- | --- |
| 05.1 | 工作区、Agent 列表和基本信息，已验收 |
| 05.2 | 双栏编辑器、模型选择、Prompt、生成参数、草稿保存与冲突处理 |
| 05.3 | 学习者手写草稿调试接口，校验修订号，在模型请求前结束数据库读取事务 |
| 05.4 | 接入真实 SSE 调试，展示修订号、模型、耗时与 Token |
| 05.5 | 全链路验收，保留首批问题、预期和实测表现 |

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
