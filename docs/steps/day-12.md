# D12 · RAG 语料与标注

[实战计划](../../agent-studio-v1-plan.md) · [进度](../progress.md) · [D11 MCP](day-11.md) · [D10 技能补项](day-10.md)

**12.1、12.2 已确认，[12.3](#split) 已验收，待确认。** 今天用一个问题贯穿语料准备，项目从 Vite 6 升到 7，CI 上的 Node.js 18 还能不能用？预计 12.1 用 1.5～2 小时，12.2 用 3～4 小时，12.3 用 1.5～2 小时。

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

<a id="questions"></a>

## 12.2 · 怎样判断检索找齐了证据

[问题集](../../apps/api/corpora/vite-questions.yaml)按真实升级场景编写，无用户日志。覆盖 9 份英文原文，39 个中文问题和 1 个英文改写。40 题分 22 组，34 题有答案，其中 9 题需要多条结论，6 题证据不足。共 43 条结论，8 条有备选来源，51 处标注对应 47 个不同原文范围。

### 标注和执行顺序

1. 先从使用者的决定出发，写下问题。例如 CI 镜像能否沿用，或哪个配置可以保持升级前的行为。用 `id` 定位题目，`group` 把近义问法和同主题问题归在一起，供 12.3 隔离。
2. 对照 12.1 固定的文档回答问题。每条 `claims[].text` 是标准答案里要表达的事实，最终回答可以换说法。每条结论的 `any_of` 列出足够支持它的原文备选。缺少依据时写 `abstain` 说明缺口，不强行标一段相关文字。
3. [校验脚本](../../apps/api/scripts/vite_questions.py)先核对原文摘要、行数，再解析题目结构，检查 ID、答案和拒答互斥、文档存在、行号范围、非空文本及有答案题的文档版本集合。脚本不能代替人工判断原文是否支持结论，`show` 用于逐题复核。
4. 后续 D13 从原文生成片段时要保留文档 ID 与真实原文范围。删掉中间几行时保留分段映射，避免把删掉的行算成命中。重新切分只需要重做映射。
5. D14 评测时只把 `question` 交给系统。真实用户主动提供的筛选条件可以使用，标准答案、证据坐标、分组、`versions` 和拒答标签都留在评测侧。把答案文件也放进检索库会造成数据泄漏。
6. 按实际返回排名回放。每条结论只要有一个备选范围的非空原文行在前 K 条中被完整覆盖就得一分。同一文档拆开的行可以合并，不同文档的半段不能拼成同一处证据。重复命中同一结论只算一次。

### 复现与故障回放

已有 12.1 缓存后，从仓库根目录执行以下命令。

```powershell
uv run --directory apps/api --locked python -m scripts.vite_questions verify
uv run --directory apps/api --locked python -m scripts.vite_questions show node-upgrade
uv run --directory apps/api --locked python -m scripts.vite_questions show json-cutoff
uv run --directory apps/api --locked python -m scripts.vite_questions trace node-upgrade vite-5-release:71-73 vite-7-release:56-58 vite-7-migration:3-5 vite-6-release:79-81
uv run --directory apps/api --locked python -m scripts.vite_questions trace chunk-warning vite-7-build:281-284 vite-6-build:282-282 vite-7-build:286-286
```

`trace` 的参数顺序是人工指定的排名，使用真实原文，不调用搜索引擎。第一题要求对比两个大版本。

| 前 K 条 | 新增证据 | 已覆盖的结论 | 结论覆盖率 |
| --- | --- | --- | --- |
| 1 | Vite 5 公告 | 版本不对 | 0/2 |
| 2 | Vite 7 公告 | 7 的版本要求 | 1/2 |
| 3 | Vite 7 迁移指南 | 仍然只有 7 | 1/2 |
| 4 | Vite 6 公告 | 6 和 7 都找到了 | 2/2 |

第二题里仅有 Vite 7 的阈值数字还缺单位和比较口径，混入 Vite 6 同主题文字不能补齐，补上 Vite 7 原文第 286 行才算覆盖。另用内存回放全部 43 种备选组合，每种都验证完整范围和逐行拆开后覆盖全部结论。越界、纯空行、未知文档与给拒答题算召回都被拦截。未请求模型，未改动数据库。

### 后续如何比较两个检索方案

- **结论级 Recall@K**。每道有答案题计算已覆盖结论数除以应覆盖结论数，再对题目取平均。另报找齐全部结论的题目比例。这个口径按结论去重，与按文档数计算的召回率有区别。
- **MRR@K**。找到第一条能独立支持任一结论的结果，取排名倒数，前 K 条没有则记 0，再对有答案题平均。上例在 K=3 时单题 RR 为 1/2。多个碎片共同覆盖证据可提高结论覆盖率，单个碎片未必足以计入 RR。
- **回答和引用**。对照结论逐项判断答对、漏答或矛盾。引用支持率检查引用所在原文能否证明所附结论，同时记录有多少需要依据的结论实际给了引用。若引用为空，单列缺引用，避免虚高。
- **拒答**。无答案题单独统计合理拒答数除以无答案题数，同时记录有答案题误拒数。例如 `json-cutoff` 问精确字节数，[Vite 6 迁移说明](https://github.com/vitejs/vite/blob/814120f2ad387ca3d1e16c7dd403b04ca4b97f75/docs/guide/migration.md#L38)没给出数字。即使找到了资源内联阈值，也不能用它回答 JSON 问题。语料扩大时要复核原有拒答标签。
- **对照条件**。同一题集、文档快照、K、上下文预算、模型与提示词下，依次比较关键词、向量、混合、混合加重排。每次只换一项，记录分组表现、失败题 ID、延迟和 Token。无检索组只看回答效果与成本。12.3 冻结数据后仅用开发集调参。

**面试追问：第一条就找到了相关文档，为什么答案仍可能错？** 可能只找到了比较问题的一侧，也可能在组装上下文时删掉了有效证据，或模型误读了原文。逐层对照候选列表、最终送入模型的片段和回答，才能定位问题。当前问题集规模小，原文锚点也可能漏掉其他等价来源，异常低分要抽查原文后再归因。

<a id="split"></a>

## 12.3 · 固定开发集和留出集

用开发集反复试方案，留出集只检查定稿后的方案能否处理没用来调参的问题。即使不训练模型，读过失败题再改分块大小、K、Prompt 或拒答阈值，也是在利用这些题做优化。

### 已冻结的基线

[版本锁](../../apps/api/corpora/vite-dataset.lock.json)为 `vite-upgrade-v1-dc116f42fc370fc0`。原始标注和语料清单与 Git 提交 `0fb2346` 一致。[加载与校验](../../apps/api/scripts/vite_dataset.py)集中处理数据，[命令行](../../apps/api/scripts/vite_questions.py)负责展示与导出。

| 集合 | 问题组 | 总题数 | 有答案 | 无答案 | 多结论 | 跨版本对比 | 标注的非空原文行 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 开发集 | 16 | 30 | 26 | 4 | 7 | 2 | 49 |
| 留出集 | 6 | 10 | 8 | 2 | 2 | 1 | 12 |

小样本按主题整组人工分配，优先保证两边都有相邻版本、综合和拒答场景。比如两种语言问同一个 worker 插件迁移问题，必须同组。已用于调试的 Node.js、JSON 和构建告警例题留在开发侧。两个集合共享 9 份可检索文档，隔离的是用于选择方案的问题、标准答案和对应的标注行。多结论和跨版本是题目属性，不能把各列相加。

### 执行顺序

1. 读锁文件，用 SHA-256 比对清单与 YAML 原始字节。清单包含各文档的提交、路径及正文摘要。再用两个完整摘要和排序后的两组名单计算版本标识，调换分组也需要新版本。
2. 校验题目结构、唯一 ID、标准化问题文本、分组无遗漏且互斥。文本比较统一全半角、大小写、空白和句尾常见标点。语义改写仍需人工归组。按题目 ID 的摘要排序，让两边题序可复现，避免原始文件末尾集中出现无答案题。
3. 校验缓存原文的摘要和行数，逐个检查所有备选证据的位置与文档版本。如果同份文档的同一非空行被两侧标注引用，停止加载，复查相关分组。原文中存在未标注的相似内容仍有可能。
4. 日常命令只对开发集展示答案、回放或导出。导出每行只有 `question`。评测程序应在内部记录题目 ID，用 ID 关联并发返回的结果，不把 ID 或答案发给模型。每题独立会话，避免上一题答案进入下一题的历史。
5. D13 仅按语料清单导入原文，跳过标注、评测报告与导出的输入。D14 只用开发集比较方案。D18 先记录数据版本、索引、模型、Prompt、K、排序和拒答阈值，再用 `inputs --final <锁定版本>` 做最终评测。不要反复根据留出得分选择配置。

### 根目录验收

```powershell
uv run --directory apps/api --locked python -m scripts.vite_questions verify
uv run --directory apps/api --locked python -m scripts.vite_questions inputs
pnpm test:api -q tests/test_vite_dataset.py
```

实际核对两侧输入共 40 条、无交集、仅含问题字段，重复导出顺序一致。用留出 ID 调用 `show` 和 `trace`、用旧版本请求最终输入均退出 2 且无数据输出。用内存副本验证了原文变化、清单或标注变化、分组交换、漏组、重复分组、重复问题和备选证据部分重叠的拦截。4 项离线测试使用 Git 内的文件及局部故障样本，完整原文校验由本地 `verify` 完成。未调用模型，未测检索分数。

### 解释结果与更新基线

- **留出集是否保密？** 这是工作流程隔离。仓库仍有完整 YAML，编题时已看过题目，版本号用于防止意外选错数据。需要独立盲测时，由其他人另出新题，在独立评测环境保管答案。
- **留出分数下降怎么办？** 先保存本次报告。若根据失败题继续调参，将受影响的题组转作回归样本，并用新的未调参题组做下一轮独立验证。不要只删掉难题。变更语料、标注或分组时留存旧 Git 版本，重新审查无答案题，按 `DatasetLock.version_id()` 生成新版本并提交新锁。对比两个方案时使用同一基线重跑。
- **能否凭 10 题证明上线质量？** 这批题只适合早期回归检查。留出集只有 8 道有答案题和 2 道无答案题，拒答错 1 道就相差 50 个百分点。报告要列实际分子、分母和失败类型，后续补充独立真实问题。
