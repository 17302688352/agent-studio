# D12 · RAG 语料与标注

[实战计划](../../agent-studio-v1-plan.md) · [进度](../progress.md) · [D11 MCP](day-11.md) · [D10 技能补项](day-10.md)

**12.1 已验收，待确认。** D11、10.6 及 Studio 交互精简已确认。今天用一个问题贯穿语料准备，项目从 Vite 6 升到 7，CI 上的 Node.js 18 还能不能用？预计 12.1 用 1.5～2 小时，12.2 用 3～4 小时，12.3 用 1.5～2 小时。

| 步骤 | 实际产物 | 验收 |
| --- | --- | --- |
| 12.1 收集语料 | 围绕依赖升级选取真实发布记录、迁移指南及技术文档，保存来源、标题、适用版本、采集时间、内容摘要值与原文定位 | 指定一个版本能回查来源，保留同一主题的相邻版本以检验误召回 |
| 12.2 标注问题 | 用真实升级问题标注预期结论、支持原文与证据不足时的处理。覆盖中文问英文材料、相近版本、冲突及无答案 | 标注锚定原文，切分策略变化后可重新映射，无答案样本不强配证据 |
| 12.3 固定对照数据 | 按问题分组隔离开发集与留出集，记录语料和标注版本。交给 D13 的清洗、切分和向量入库链路 | 验证来源、版本、原文范围及重复样本，留出集不参与调参。D14 和 D18 复用同一基线 |

在[进度](../progress.md)记录实际来源、样本量、缺口、可复现入口及后续验证项。保留真实来源因限流或缺失而无法确认的情况。

## 12.1 · 让每个结论能回到当时那份文档

这一步给升级助手备好能核对的资料。即使以后换了切分策略，也能知道当初依据哪一版、哪几行判断答案。

### 从现有 Agent 走到 RAG

用已经跑通过的 GitLab 分支简报回忆一下各部分的职责。

1. **配置时**，Studio 刷新 MCP 服务的工具目录，后端发现并记录工具定义。发布 `gitlab-branch-brief` 时，技能只声明它需要 `list_branches`，指令告诉模型怎样整理分支简报。发布技能不会去查分支。
2. **选择时**，新选或换版只要有唯一匹配的必需 MCP 工具，编辑器会顺带把它选上。同名多来源需要自己选。点击保存才会把技能版本 ID 和工具绑定写入 Agent 草稿。以后发布新版不会自动替换旧绑定。
3. **每个 Turn 开始时**，Runtime 根据会话修订号读取草稿快照，用仍然有效的绑定生成可用工具集合，再按版本、启用状态和必需工具筛技能。可选工具缺失不挡住技能。缺必需工具仍能存草稿，自动发现时看不到该技能，显式指定会报 `SKILL_UNAVAILABLE`。
4. **模型决策时**，指定或预加载的技能已经展开。其余技能只给目录，模型需要时用 `read_skill` 取指令、`read_skill_resource` 取该版本里的文件。技能不创建工具权限，也不会自动执行所有依赖。可用工具还可以被模型直接调用。
5. **真正查分支时**，Agent Loop 组装调用参数。工具经过 Middleware、预算和参数检查，MCP 客户端连接服务，核对目录定义与当前授权后发出 `tools/call`，用完释放连接。结果按 `tool_call_id` 回填，模型再决定继续查还是写简报。进度与回答作为事件保存，页面通过 SSE 展示。

换成依赖升级问题，Skill 规定先看运行环境再评风险，实时工具可以查当前版本。RAG 从指定范围的文档里找支持结论的原文。技能资源已知文件路径，检索要解决的是事先不知道证据在哪。12.1 只准备资料，还没有给 Agent 接入检索。

### 两条按不同频率执行的流程

- **资料变化时**，先固定来源与原文。D13 再清洗 Markdown、按标题和长度分段，给每段带上版本、章节、原文范围，生成 Embedding 并写入 pgvector，同时准备关键词检索。原文仍然保留，便于展示引用。这里的向量是为查找文本建立的索引，更新资料不需要重新训练模型。
- **用户提问时**，D14 再根据升级方向限定候选范围，用关键词查专有名词和版本号，用向量找不同措辞的近义内容，合并、排序并控制上下文长度。把少量原文及出处随问题发给模型，生成可回查的结论。缺证据就指出缺口。比较两个版本时分开取证，避免一侧的高分结果占满上下文。

### 真实原文

| 目标版本 | 发布公告 | 迁移指南 | 构建配置 |
| --- | --- | --- | --- |
| 5.0.0 | [110 行](https://github.com/vitejs/vite/blob/b85f32275b443bf6b647572a9209f1e078b5b4dd/docs/blog/announcing-vite5.md) | [从 v4 迁移](https://github.com/vitejs/vite/blob/0c3125833033fec4356ab4e90e806e02e8644c40/docs/guide/migration.md) | [Build Options](https://github.com/vitejs/vite/blob/0c3125833033fec4356ab4e90e806e02e8644c40/docs/config/build-options.md) |
| 6.0.0 | [115 行](https://github.com/vitejs/vite/blob/b85f32275b443bf6b647572a9209f1e078b5b4dd/docs/blog/announcing-vite6.md) | [从 v5 迁移](https://github.com/vitejs/vite/blob/814120f2ad387ca3d1e16c7dd403b04ca4b97f75/docs/guide/migration.md) | [Build Options](https://github.com/vitejs/vite/blob/814120f2ad387ca3d1e16c7dd403b04ca4b97f75/docs/config/build-options.md) |
| 7.0.0 | [95 行](https://github.com/vitejs/vite/blob/b85f32275b443bf6b647572a9209f1e078b5b4dd/docs/blog/announcing-vite7.md) | [从 v6 迁移](https://github.com/vitejs/vite/blob/b85f32275b443bf6b647572a9209f1e078b5b4dd/docs/guide/migration.md) | [Build Options](https://github.com/vitejs/vite/blob/b85f32275b443bf6b647572a9209f1e078b5b4dd/docs/config/build-options.md) |

[清单](../../apps/api/corpora/vite-upgrade.json)像前端的 lockfile，固定了资料来源和内容。仓库为 `vitejs/vite`。[采集脚本](../../apps/api/scripts/vite_corpus.py)按清单复现这个小样本，新增来源需要显式更新清单。

- `id` 供标注引用，`kind`、`title` 描述资料，`version` 指目标版本。例如标题 Migration from v6 讲的是从 6 升到 7，目标是 7.0.0。
- `snapshot + path` 确定一个文件。迁移和配置取对应发布标签指向的提交。V5、V6 自身标签下的公告路径返回 404，三篇公告统一取 v7.0.0 快照，可能含后续编辑。它们不能证明各自首发当天页面的逐字内容。
- `last_change` 和 `updated_at` 来自该快照下对应路径的最后一次提交，`fetched_at` 是建立清单时的 UTC 采集时间。三者都不能替代目标版本。
- `sha256` 对原始字节计算，校验后再解码并核对 `line_count`。行号从 1 开始，两端都包含。以后即使同一段话从第 4 块变到第 7 块，也能用同一份原文和行号重新对应。

### 在仓库根目录复现

```powershell
uv run --directory apps/api --locked python -m scripts.vite_corpus sync
uv run --directory apps/api --locked python -m scripts.vite_corpus verify
uv run --directory apps/api --locked python -m scripts.vite_corpus show --version 6.0.0 --kind release --lines 79:81
uv run --directory apps/api --locked python -m scripts.vite_corpus show --version 7.0.0 --kind migration --lines 3:5
```

首次 `sync` 需要能访问 GitHub 原文。下载后先校验再落到 `apps/api/.data/rag/raw/<sha256>.md`，Git 只跟踪清单和脚本。已有本地依赖与缓存时，`verify` 和 `show` 可离线使用，后者给出固定链接与带行号的原文。

实测下载并核对 9 份原文，共 1,623 行，9 个不同摘要。重复同步没有改写文件。用内存副本多加一个空格能检测差异，行号 0 和超过末行被拒绝。查询清单外的 `--version 6.9.9` 退出码为 2，不自动改查其他版本。没有调用方舟、写数据库或修改线上运行链路。

### 设计取舍和面试追问

**搜到相同标题，为什么还会答错？** 本批有 5 处完全一致的 Node.js Support 二级标题。[Vite 6 公告第 79～81 行](https://github.com/vitejs/vite/blob/b85f32275b443bf6b647572a9209f1e078b5b4dd/docs/blog/announcing-vite6.md#L79-L81)说明当时支持 Node.js 18，[Vite 7 迁移指南第 3～5 行](https://github.com/vitejs/vite/blob/b85f32275b443bf6b647572a9209f1e078b5b4dd/docs/guide/migration.md#L3-L5)说明升级后不再支持。相似度衡量内容是否相关，适用性还取决于目标版本。仅凭 Vite 6 的原文不能判断升级后的 CI。

**为什么先标注再切分？** 如果用当前块编号当标准答案，一调整块大小，答案就对不上了。下一步 12.2 用问题、预期结论和原文范围建立对照。后续才能分辨是没找到证据，还是找到了却没答对。今天的行号回查只验证可追溯性，检索效果待 D14、D18 验证。
