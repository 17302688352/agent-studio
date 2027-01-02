# Code Review 参考语料

在 Studio 的「知识库」中按名称进入，先用检索调试查看命中原文。三个库独立发布。D14.1 在开发环境通过 Studio 绑定给「代码审查助手」，导入脚本本身不授予权限。Vite 的清单、评测题、数据集锁和索引均独立，运行以下命令不会扫描 Vite 目录。

| 清单 | 知识库 | 初次选材 | 检索试例 |
| --- | --- | --- | --- |
| [frontend](frontend.json) | 前端工程规范 | Vue 3 中文指南 16 篇、eslint-plugin-vue 14 条、typescript-eslint 15 条 | Vue watch 重新触发时，怎样清理过期请求？ |
| [backend](backend.json) | Python 异步与后端工程规范 | Python 3.12 文档 6 篇、FastAPI 中文文档 14 篇、SQLAlchemy 2.0 文档 5 篇 | 多个 asyncio 任务能否共享一个 AsyncSession？ |
| [google](google.json) | Google Code Review 指南 | 概览、审查者指南、提交者指南共 12 篇 | 如何把大变更拆成多个可以独立审查的小变更？ |

前端与后端库按文件类型和实际依赖版本选择。Google 指南适合判断审查范围、变更拆分和反馈方式。给出审查结论时先定位变更代码，再核对项目已启用的规则、框架版本和检索到的适用条件。规则文档本身不能证明项目启用了某条规则。

## 获取和复现

从仓库根目录运行。首次同步需要访问 raw.githubusercontent.com。只下载固定提交上的清单文件，不执行上游示例。可在每条命令末尾加 `--book frontend`、`--book backend` 或 `--book google`。

```powershell
uv run --directory apps/api --locked python -m scripts.review_corpus sync
uv run --directory apps/api --locked python -m scripts.review_corpus verify
uv run --directory apps/api --locked python -m scripts.review_import
```

- `sync` 按 SHA-256 和行数校验原始字节，重新获取损坏或缺失的文件，生成整理稿。下载目录为 `apps/api/.data/rag/review/raw/<来源>/<提交>/`，可读稿在同级 `markdown/<清单名>/`。两者均由 Git 忽略。
- `verify` 离线校验原始文档、引用示例和许可文件，并在内存中重新整理。清单的 `snapshot_at` 表示仓库提交时间，未当作单个文件的最后修改时间。上游版本固定为清单中的完整 Git 提交，Studio 的来源版本使用其前 12 位。
- `review_import` 需要已迁移的本机 PostgreSQL 和后端方舟配置。先验证清单，再复用 D13 的 KnowledgeIngestor，按标题切分，上限 1100 字符、重叠 0，为保留规则和示例选择了比 Vite 更大的窗口。每库独立提交，首次构建会消耗 Embedding 配额。同名且相同内容跳过，遇到与清单不一致的已有文档停止。脚本只用于初始化与复现，后续编辑请用 Studio。

## 原文与引用

Studio 展示整理稿行号。原始链接固定到该次提交。Vue 文本站点脚本、样式和导航已过滤，未收集图片。ESLint 文档去掉站点组件和关联链接尾部，保留规则及正反例。TypeScript ESLint 将 MDX 标签转换为可读的示例标记。Python 和 SQLAlchemy 仅转换所选 RST 文档的标题、引用及常用指令，未生成 Sphinx 自动 API 页。Google 指南保留英文原文，去除部分标题锚点。

FastAPI 将 77 个外部 Python 示例按文档指令展开，按 ln 截取行范围，hl 仅表示高亮。其余文档按原行位置整理。FastAPI 整理稿第 N 行的上游文件与原行号记录在相邻 `.lines.json` 的第 N 项（数组下标 N−1）。引用示例时按这份映射打开对应提交的 Python 文件，避免把整理稿行号直接附到上游 Markdown 地址。

## 首次验收记录

三库首次构建均为 r1。通过 Studio 的 `GET /api/knowledge-bases/{id}/documents/{document_id}` 逐篇核对内容、标题路径和切片原文区间，再从 PostgreSQL 核对实际向量维数。原始文件与许可共 167 份校验通过，展开的 1889 行 FastAPI 示例均可回查。重新执行导入命令时三个库均跳过，Vite 依赖升级仍为 r1、9 篇、242 片。

| 清单 | 文档 | 片段 | 实际向量请求 | 入库 Token | 维度 |
| --- | ---: | ---: | ---: | ---: | ---: |
| frontend | 45 | 408 | 405 | 90,615 | 1024 |
| backend | 25 | 569 | 569 | 120,229 | 1024 |
| google | 12 | 101 | 101 | 17,474 | 1024 |

使用 `POST /api/knowledge-bases/{id}/search` 各做 1 次关键词和 2 次向量查询。3 个关键词分别为 `vue/no-mutating-props`、`asyncio.CancelledError`、`How to write code review comments`。向量查询覆盖 Vue 侦听器清理、浮动 Promise、异步会话并发、yield 清理、变更拆分和审查意见。8 次预期文档排第一，审查反馈问题的审查者指南排第二。查询另用 302 Token。这是独立的连通性抽查，不计入 Vite 评测。

## 署名与许可

各来源按独立许可保存，完整许可原文随 `sync` 下载并校验，在各自快照目录下的 `LICENSE`。分发整理稿时请一并保留相应署名、许可和上述整理说明。

| 来源与作者 | 许可 |
| --- | --- |
| [Vue.js 中文文档](https://github.com/vuejs-translations/docs-zh-cn)，Evan You、Vue 文档及翻译贡献者 | [CC BY 4.0，文本](https://github.com/vuejs-translations/docs-zh-cn/blob/main/LICENSE) |
| [eslint-plugin-vue](https://github.com/vuejs/eslint-plugin-vue)，Toru Nagashima 与贡献者 | [MIT](https://github.com/vuejs/eslint-plugin-vue/blob/master/LICENSE) |
| [typescript-eslint](https://github.com/typescript-eslint/typescript-eslint)，typescript-eslint 与贡献者 | [MIT](https://github.com/typescript-eslint/typescript-eslint/blob/main/LICENSE) |
| [Python 3.12](https://github.com/python/cpython/tree/3.12/Doc)，Python Software Foundation 与贡献者 | [PSF 及文档许可说明](https://docs.python.org/3.12/license.html) |
| [FastAPI](https://github.com/fastapi/fastapi)，Sebastián Ramírez 与贡献者 | [MIT](https://github.com/fastapi/fastapi/blob/master/LICENSE) |
| [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy/tree/rel_2_0)，SQLAlchemy 作者及贡献者 | [MIT](https://github.com/sqlalchemy/sqlalchemy/blob/rel_2_0/LICENSE) |
| [Google Engineering Practices](https://github.com/google/eng-practices/tree/master/review)，Google 与贡献者 | [CC BY 3.0](https://github.com/google/eng-practices/blob/master/LICENSE) |
