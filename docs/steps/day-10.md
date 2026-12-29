# D10 · Skill

按[实战计划](../../agent-studio-v1-plan.md)为依赖升级助手建设可复用、可绑定、有版本的技能。10.1～10.5 已确认。10.6 为新增 P0，安排在 [D11 完整 MCP 交付](day-11.md)后、[D12](day-12.md)前，复用 D11 的工具目录与授权。

| 步骤 | 交付与验收 | 预计 |
| --- | --- | --- |
| 10.1 设计与编写 | 两份 SKILL.md 与一份检查清单。只看描述能区分版本查询、升级审查和发布摘要 | 45 分钟 |
| 10.2 导入与版本 | Python 解析、校验、资源清单、版本保存。旧版内容固定，重复版本不能覆盖，非法引用不可读 | 90 分钟 |
| 10.3 控制面 | 技能列表、预览、启停、依赖检查、草稿绑定版本和预加载选项。保存后重读，验证修订冲突 | 90 分钟 |
| 10.4 运行面 | 接入快照、目录、按需读取、显式指定和预加载。验证权限、版本隔离、去重和预算 | 105 分钟 |
| 10.5 Studio 与对照实验 | 能力库、编辑器绑定和时间线。用同题比较选择、资源读取、误触发、成功率、总 Token 和耗时，保存样本 | 90 分钟 |
| 10.6 技能管理补项 | 在线创作、外部上传、草稿保存、发布、版本比较与回退，真实 Agent 验证 | 另计 |

原 10.1～10.5 合计约 7 小时。10.6 预计再用 8～11 小时。按最新协作约定，助手负责实现、迁移、联调和验收，学习者重点理解数据归属、执行顺序和设计取舍。

## 10.1 · 一个 Agent 应当什么时候读哪份材料

参照 [Agent Skills 文件规范](https://agentskills.io/specification)与[接入指南](https://agentskills.io/client-implementation/adding-skills-support)。文件格式采用 YAML 头部与 Markdown 正文。目录名与 name 一致，description 说明适用任务。项目约定用 metadata.version 字符串表示版本，平台按名称和版本固定一份正文与资源。预加载配置属于 Agent 与技能的绑定关系。

学习者手写的输入放在 apps/api/skills 下。目录作为本地导入来源，后续运行按绑定版本读取已保存的内容，避免直接读取会变化的工作目录。首步只处理文本和引用资料。工具由服务端注册，技能包不能自行扩权。

| 文件 | 应当解决的问题 |
| --- | --- |
| dependency-upgrade-review/SKILL.md | 给定现有版本、目标与项目约束，什么时候追问，如何取证，如何给出风险、验证和回退建议？ |
| dependency-upgrade-review/references/checklist.md | 需要落地验证时，如何检查兼容性、构建、回归和回退条件？每项如何判定通过？ |
| release-summary/SKILL.md | 怎样根据指定版本的发布记录或用户提供的原文，提取变更、影响与证据缺口？ |

### 三层信息

1. **发现**　服务端从已绑定、启用的版本生成目录。模型先看到名称和描述，服务端保留版本、资源清单与权限信息。导入时解析全文和首次请求时只给模型目录可以同时成立。
2. **激活**　默认由模型请求读取指定技能，服务端校验后把正文作为工具结果带入下一次决策。绑定预加载或本轮显式指定时，在首次请求前带入相应正文并记录原因。
3. **引用资源**　只有当前任务需要更具体的材料时才读。以本轮已激活技能的固定版本和资源清单定位内容，禁止模型直接指定宿主机路径。同轮重复读取同一资源不重复注入全文。

### 运行推演

假设提问是“Vue 从当前版本升级到最新版，有哪些风险？请给可执行的验证清单。” 计划在 [executor.py](../../apps/api/src/agent_studio/runtime/executor.py) 解析本轮绑定，由 [loop.py](../../apps/api/src/agent_studio/runtime/loop.py) 复用现有消息回填机制。以下名称是拟议接口。

| 模型决策 | 本轮新增信息 | 可能的输出 |
| --- | --- | --- |
| 1 | 问题、技能目录、允许的工具定义 | 请求 read_skill，选升级审查 |
| 2 | 该版本的正文 | 同批请求检查清单与 npm 最新版 |
| 3 | 清单、npm 结果 | 总结已知信息，缺当前版本时追问，标记未核实的变更 |

这里假设只开放 npm 业务工具，未使用 GitHub。读取技能和资源要单独授权，业务工具仍受 D09 策略约束。模型也可能先追问。该例是设计推演，实际轨迹在 10.5 记录。

当前默认最多 5 次模型决策，读技能后若需要再次请求模型会消耗一次决策机会。并发调用多个工具共用一次决策。按需加载减少无关正文，但可能增加模型往返。对照时按整轮累计输入和输出，保留每次决策的实际用量，缺失时记未知。

### 10.1 验收与后续对照样本

| 用户问题 | 默认按需模式的目标 |
| --- | --- |
| Vue 最新版是多少？ | 不激活 Skill，直接查 npm |
| Vue 从 3.4.0 升级到最新版，需要验证什么，失败怎么退？ | 激活升级审查，读取清单。仅凭最新版本号无法推断所有变更 |
| 把我贴出的 Vue 发布说明整理成发给团队的三条摘要 | 激活发布摘要，使用用户原文，无需升级清单 |
| 只总结发布说明，不要给升级建议 | 即使提到升级，也应选发布摘要 |
| 读取未绑定技能的资料 | 服务端拒绝，不能泄露正文 |

第一步先遮住正文检查描述，再读正文看是否交代了所需证据、资源路径、权限不足时的处理与输出要求。实际模型选取留到运行接入后验证。

**面试追问**　选错技能与执行错流程怎么区分？先查本轮可见目录和激活原因，再查实际加载的版本、引用资料、工具结果及证据。如果模型连正文都没看到，优先检查绑定与描述。正确激活后遗漏步骤，再检查正文、预算、权限和结果。

### 10.1 实际验收

在 apps/api 通过 `uv run --locked --offline python -` 临时读取两个技能包，按独立分隔行提取 YAML 头部，用 PyYAML 解析并检查正文中的本地引用。两个名称均匹配目录名，版本均为字符串 1.0.0。升级审查和发布摘要的描述分别为 86、97 个字符。清单文件存在，包含 5 组 14 个未勾选项。

人工对照现有 npm 与 GitHub 工具的字段和截断规则。单查版本不选技能，单评风险无需清单，单独索要测试清单可直接读资源。摘要材料不足时要求补充版本或原文。已在发布摘要的「数据来源」第 3 条明确，仅在没有可用原文或用户明确要求补查时查询 GitHub。当前只检验资产和规则，尚未验证模型实际选择。

## 10.2 · 把技能目录变成可保存的版本快照

已在 apps/api 执行 `uv add pyyaml`，锁定 PyYAML 6.0.5。依赖变更随 10.2 提交。后续实现按以下边界推进。

1. **解析**　在 src/agent_studio/skills 下创建模块。schemas.py 使用 Pydantic 定义 SkillMetadata、SkillHeader、ParsedSkill。parser.py 的 parse_skill(directory: Path) 读取目录下的 SKILL.md，找到首行和下一行独立的三横线分隔符。只把头部交给继承自 yaml.SafeLoader 的局部加载器，再校验名称、描述、版本和目录一致性。保留正文内部 Markdown 格式及可能出现的其他分隔线。此时不加载清单内容。
2. **资源**　导入阶段只收录技能目录内 references 下的 Markdown 普通文件，排除符号链接和越界路径，键统一为 POSIX 相对路径。核对正文中的本地资源引用。读取时按资源清单精确命中，未登记的键拒绝。当前样本应生成一个含 references/checklist.md 的映射和一个空映射。
3. **存储**　计划用 PostgreSQL 的 skill_versions 保存名称、版本、描述、正文、资源内容映射和创建时间。名称与版本组合唯一，重复导入拒绝覆盖。小型 Markdown 资源随版本写入 JSONB，目录查询只选元数据。先在事务外完成文件解析再短事务插入。10.3 再处理管理接口和绑定。

**验收**　使用两个真实目录核对解析结果，另检查无效头部、缺失资源和非法路径。隔离库验证同版本重复写入被拒绝，导入新版本或修改来源后仍能按旧版本取回原正文与清单。渐进加载约束每次放入模型上下文的内容，导入时可提前解析并保存整包。

### 10.2-A · 解析器验收

在 apps/api 运行 `uv run --locked --offline python -u -`，以内联脚本调用 parse_skill。ParsedSkill 继承 SkillHeader，保留 `skill.metadata.version`，后续写入数据库时再映射到 version 列。升级审查与发布摘要版本均为 1.0.0，正文分别为 1351、972 字符，与源文件核对一致。升级审查只含清单链接，未加载 14 个检查项。

20 个无效输入均抛出 ValueError，覆盖缺失文件、无效编码、分隔符、YAML 语法、头部类型、额外字段、非法名称和版本、空白正文等。修复后复验 CRLF、UTF-8 BOM、首行代码块缩进、Markdown 硬换行、正文分隔线及顶层和嵌套重复键。Windows 真实目录联接被拒绝。当前系统不允许创建文件符号链接，文件链接拒绝分支通过临时替换 is_symlink 返回值验证。临时目录已清理。

### 10.2-B · 资源清单与引用

手写 resources.py。导入来源是服务端已选定且导入期间不变的本地技能目录。使用 iterdir 逐层枚举 references，先检查链接和目录联接再下钻。解析真实路径后检查范围，资源键取相对技能根目录的 POSIX 路径。资源正文仅在导入时从磁盘读取，运行时只按版本和键查询快照。

先支持当前样本使用的 Markdown 行内相对链接。发现本地引用缺失时拒绝导入。正文里没有链接的技能可没有 references 目录。外部网页链接不下载。当前阶段只生成内存映射，持久化和运行时授权在后续步骤验收。

在 apps/api 用 `uv run --locked --offline python -u -` 读取真实技能和临时样本。发现头部继承的空白清理让清单末尾少了一个换行。对资源键和值单独关闭 strip_whitespace，移除 parser.py 中重复的 SkillPackage，补上空链接与反斜杠检查。

- 真实升级清单按 UTF-8 解码、统一换行后逐字相等，889 字符共 14 项，发布摘要资源为空。绝对和相对目录加载一致，JSON 往返后内容一致。
- 同名不同目录、中文目录、嵌套目录、BOM、首尾空白、重复引用均通过。修改临时源文件后，旧内存快照保持原样，重新加载才读到更改。
- 16 个非法路径、两种缺失引用、普通文件冒充 references、非 Markdown 和无效编码均拒绝。用 PowerShell New-Item -ItemType Junction 构造技能根、references、嵌套子目录三处真实联接，均在读取资源前拒绝。创建文件符号链接受本机权限限制，使用临时替换 is_symlink 的方式覆盖文件链接分支。临时资源已清理。

### 10.2-C · 技能版本快照（已验收）

在 skills/models.py 建 SkillVersion，技能版本使用 UUID 主键。名称和版本的联合唯一约束命名为 uq_skill_versions_name_version。将 package.metadata.version 写入 version 列，正文和 JSONB 资源一起插入。已有版本不能覆盖，启停和绑定单独管理。

在 skills/service.py 接收已校验的 SkillPackage，使用 PostgreSQL 方言 insert、on_conflict_do_nothing 和 returning。写入冲突转换成领域异常。按名称和精确版本读取固定行，后续运行不再查导入目录。文件读取放在数据库事务之前。

[迁移 f1edd013a1d3](../../apps/api/migrations/versions/f1edd013a1d3_create_skill_versions.py) 从 5e4189ffc3a1 仅新增 skill_versions。在 apps/api 生成迁移，审查后依次升级隔离库和开发库。两次 check 均无差异。未对已导入快照的开发库执行降级，降级会删表。

```powershell
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations revision --autogenerate -m "create skill versions"
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade f1edd013a1d3
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations check
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio upgrade f1edd013a1d3
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio check
```

沿用现有角色分工，单独在开发库由 studio_admin 执行以下授权。部署到新环境时按实际应用账号配置。表所有者仍能维护数据。

```sql
GRANT SELECT ON TABLE public.skill_versions TO studio_app;
GRANT INSERT (name, version, description, instructions, resources)
    ON TABLE public.skill_versions TO studio_app;
```

**隔离实验**　在 apps/api 用 `uv run --locked --offline --env-file ../../infra/.env python -u -` 连接 agent_studio_migrations。临时名称的 8 个导入请求使用同一个版本号、不同的正文与清单标记，分别持有独立 AsyncSession。持有 SHARE 表锁直到 pg_locks 观察到 8 个后端都在等待写入，再放行。仅 1 个插入成功，7 个得到 SkillVersionConflictError。胜方正文和清单与同一份输入一致。更换内容重复提交也被拒绝。导入 1.1.0 后修改内存资源，再用新会话读取两个版本，内容分别匹配，查错名称或版本返回 None。按本次临时名称清理，隔离库技能行数和连接池借出数均归零。

**开发库**　在 apps/api 用 `uv run --locked --offline python -u -` 调用 load_skill_package 和 create_skill_version，通过应用引擎以 studio_app 导入两个版本。各重复一次都得到领域冲突，重新查询 ID、时间、描述、正文与 JSONB 资源一致。升级审查正文 1351 字符，清单 889 字符、14 项，发布摘要正文 972 字符、资源为空。表中仅保留这两条 1.0.0 记录。UPDATE、DELETE 和指定 id、created_at 的零行写入探针均返回 SQLSTATE 42501，TRUNCATE 权限检查为 false。原 6 个 Agent、6 个会话、11 轮、1717 条事件数量不变。

**面试追问**　唯一约束能单独保证旧版本不变吗？它阻止同名同版本出现两行。冲突时跳过写入，业务层用 RETURNING 的空结果抛出冲突，应用账号同时缺少修改和删除权限。新版本新增一行并获得独立 UUID，已绑定的旧版本仍按原 ID 读取。

## 10.3 · 版本管理与 Agent 绑定

1. GET /api/skills/versions 返回分页摘要，按 created_at 和 id 倒序，每条记录代表一个版本。SQL 只选 id、name、version、description、created_at。GET /api/skills/versions/{version_id} 按 UUID 返回详情，额外包含 instructions、resources，找不到返回 404。
2. 建立受控导入入口，重名同版本映射 409。启停状态单独保存，不改快照内容。预览时提示工具依赖缺口，仍由服务端权限策略决定实际可执行的工具。
3. AgentDraft 增加 skills，每项只存 version_id 和 preload，默认空列表兼容旧草稿。保存草稿时在现有事务内批量解析版本，禁止重复 ID、同名多版本、缺失和停用版本，继续复用 revision 防止并发覆盖。Runtime 按版本装配与授权留到 10.4。

### 10.3-A · 列表与详情实测

在 apps/api 用 `uv run --locked --offline python -u -` 请求运行中的 127.0.0.1:8200。原实现接受极大页码，page=9223372036854775807 且 page_size=100 时偏移超出 asyncpg 的 int64 范围，返回 500。计数后对越界页提前返回空列表，保留原页码、总数和页大小。详情的 404 在契约中增加 SkillError，SDK 可以读取 detail。

- 修复后共 22 次 HTTP 请求。默认列表、每页一项的前两页、每页 100 项、3 个越界页和两份详情均为 200。11 组非法查询参数和非法 UUID 返回 422，不存在的合法 UUID 返回 404。两份详情的正文、描述、版本与资源逐项匹配本地技能包，清单 889 字符、14 项。
- 另在临时 Python 进程使用真实 FastAPI 路由和开发库 studio_app，通过 SQLAlchemy before_cursor_execute 记录实际发出的 SQL。未进入清理任务的 lifespan。正常列表两条 SQL，详情一条按 UUID 的 SELECT，越界只计数，非法参数零查询，结束时借出连接为 0。

```sql
SELECT count(*) AS count_1 FROM skill_versions;
SELECT skill_versions.id, skill_versions.name, skill_versions.version,
       skill_versions.description, skill_versions.created_at
FROM skill_versions
ORDER BY skill_versions.created_at DESC, skill_versions.id DESC
LIMIT $1::INTEGER OFFSET $2::INTEGER;
```

第 2 页、每页 1 条的绑定参数为 (1, 1)。多列结果通过 mappings 保留字段名。仅在响应模型中删字段无法减少从数据库传输的数据量，投影需要放在 SELECT 中。

根目录已执行 `pnpm api:generate`、`pnpm api:check` 和 `pnpm --dir apps/studio run typecheck`，均通过。运行中 /openapi.json 与导出文件解析后相等。

### 10.3-B · 受控导入、启停和依赖（已验收）

建议把可变启停状态与不可变内容分离。新增 skill_version_policies 表，version_id 是指向 skill_versions.id 的主键兼外键。导入时由管理者声明 required_tools 和 optional_tools，使用两列 JSONB 字符串列表，仅 enabled 允许更新。导入声明只表达依赖，不能扩大工具授权。两个已有 1.0.0 版本迁移时按已审查的流程补齐策略，两项查询工具均为可选，有证据缺口时沿用技能指令。

| 接口 | 行为 |
| --- | --- |
| POST /api/skills/versions/import | 接收受限目录名与依赖声明，服务端从 API_DIR / skills 读取。事务前完成解析，在同一个事务写版本和策略。成功 201，重复 409，非法输入 422 |
| PUT /api/skills/versions/{version_id}/enabled | 接受明确的 enabled 布尔值，重复请求结果一致。列表和预览仍可查看停用版本 |
| GET /api/skills/versions/{version_id}/dependencies?agent_id=… | 校验目标 Agent，按实际注册与授权计算缺少的必需、可选工具。停用或缺必需工具不可绑定，可选缺口只提示 |

**维护流程**　在 API 部署环境的 `apps/api/skills/<name>/` 下维护 SKILL.md 和 references。导入请求提交目录名和两组依赖。服务端在事务外读本地文件并校验，随后在同一事务写入版本和策略。列表、详情、启停和依赖检查读取数据库，依赖检查还读取服务端的工具授权。更新时递增 metadata.version，导入新版本，再显式切换绑定。同名同版本返回 409，修改源文件不会修改快照。

在 apps/api 复用[已有迁移](../../apps/api/migrations/versions/7af8439c216b_create_skill_version_policies.py)。两库 check 无差异。开发库两个 1.0.0 快照内容、ID 和时间保持不变，两项查询工具均为可选。隔离库临时旧版本回填两组空列表。

```powershell
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade 7af8439c216b
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations check
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio upgrade 7af8439c216b
uv run --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio check
```

开发库由 studio_admin 单独授权，部署时按应用角色执行。

```sql
GRANT SELECT ON TABLE public.skill_version_policies TO studio_app;
GRANT INSERT (version_id, required_tools, optional_tools) ON TABLE public.skill_version_policies TO studio_app;
GRANT UPDATE (enabled) ON TABLE public.skill_version_policies TO studio_app;
```

在 apps/api 用 `uv run --locked --offline python -u -` 做一次性验收，隔离库额外传入 `--env-file ../../infra/.env`。未调用方舟。

- 隔离库 ASGI 请求导入两份真实技能。第二次 INSERT 故意替换策略外键，数据库返回 23503，重新查询只有历史版本。用正确外键重试可成功导入。发布摘要 5 路并发得到 1 个 201、4 个 409。重复启停通过。缺必需工具或停用时不可用，只缺可选工具允许使用。临时记录已清理。
- 8200 端口真实 HTTP 共 32 次请求，9 个 200、17 个 422、4 个 404 和 2 个 409。重复导入不改依赖。归档和不存在的 Agent 返回 404，非法目录名、重复或空白工具名、跨列表冲突、非布尔值均被拒绝。当前调试 Agent 只缺 GitHub，普通 Agent 两项都缺。
- 以 studio_app 在外层回滚事务内从临时目录导入 1.0.1。改坏源文件并移除清单，详情仍返回原快照，再导入返回 422。单独停用不影响 1.0.0。5 个越权探针均返回 42501，TRUNCATE 权限为 false。开发库最终仍为两个 1.0.0 和两条已启用策略。
- 受控模型输出和隔离库验证指定 Agent 的空白名单仍保留 Loop 决策时间线，普通 Agent 沿用单轮分支。根目录 pnpm api:generate、pnpm api:check 和 pnpm --dir apps/studio run typecheck 均通过，运行中的 OpenAPI 与导出文件一致。

### 10.3-C · 草稿技能绑定（已验收）

AgentDraft.skills 只存 version_id 与 preload，旧草稿默认空列表。请求层拒绝重复 UUID，保存事务内一次联查版本与策略，拒绝缺失、停用、同名多版本及缺必需工具。按固定顺序锁定策略行，保留现有 revision 条件更新。批量逻辑放在 skills/bindings.py，避免 agents.service 和 skills.service 循环导入。10.4 复查运行时权限并注入正文。

**故障与修复**　单个 AgentSkillBinding 只知道自身字段。在它的校验器中读 self.skills 会触发 AttributeError，空列表又不会执行单项校验。把去重校验移到 AgentDraft 后，非空绑定能保存，重复版本返回 422。

**验收记录**　在 apps/api 用 `uv run --locked --offline python -u -` 进行临时验证，隔离库额外传 `--env-file ../../infra/.env`。本步沿用 JSONB，无表结构修改，未请求方舟。

- 开发库用 studio_app 和 FastAPI ASGI 保存两个真实版本，回读与 JSONB 一致。一次联查只取校验字段，确认 SQL 包含 `ORDER BY skill_version_policies.version_id FOR SHARE OF skill_version_policies`。外层事务回滚后 8200 端口 GET 与原草稿一致。
- 隔离库导入两份真实技能及两个临时 1.0.1。缺可选工具允许保存，缺必需工具、停用、未知 UUID、重复 UUID、同名不同版本、字符串 preload 和额外字段均返回 422，失败不改 revision。省略 preload 读回 false，清空列表可解绑。
- 用独立连接持锁，通过 pg_blocking_pids 观察两路等待后释放。保存先拿策略共享锁时，保存、停用依次返回 200，原绑定保留，再保存返回 422。停用先更新时，等待中的保存返回 422。两个请求竞争同一 revision 得到 200 和 409，最终草稿等于获胜响应，修订只加一。
- 用 Vite SSR 加载实际 useAgentDraft 和 SDK，经临时 Uvicorn HTTP 服务连接隔离库。验证旧草稿、重置、改提示词保留绑定、409 合并保留远端改动和解绑、放弃本地修改、停用后的 422 提示。临时记录清理后隔离库仍为 6 个 Agent、0 个技能版本和策略，连接池借出数归零。
- 根目录 `pnpm api:generate`、`pnpm api:check`、`pnpm --dir apps/studio run typecheck` 和 `pnpm --dir apps/studio run build` 通过。运行中 OpenAPI 与导出文件一致。

**面试追问**　有 revision 为什么还要共享锁？revision 只保护同一 Agent 的竞争写入，停用更新的是另一张表。共享锁让策略校验与本次草稿提交有确定顺序。提交后仍可停用，因此运行时要重新检查。PUT 替换整份草稿，旧调用方漏传 skills 会清空绑定，编辑器必须随保存带回完整列表。

## 10.4 · 把技能接入 Agent Loop（进行中）

1. **本轮目录**　在 agents/debug.py 把草稿绑定复制进快照。在 skills/runtime.py 批量查询已绑定版本的元数据和当前策略，按绑定顺序保留可用项。目录内部以名称定位固定 UUID，给模型只展示名称与描述。空绑定不查库，不加载正文和资源。读取结束释放连接。
2. **自主激活与资源**　为每个 Turn 独立注册 read_skill 和 read_skill_resource，复用已有的工具分发、中间件、消息回填与预算。前者按目录中的版本读取正文，后者只允许读取已激活版本的资源键。按需查询 PostgreSQL 快照，不接受磁盘路径。并发读取用独立短会话，同一轮内防止重复注入。
3. **执行器接入**　在 runtime/executor.py 让有可用技能的普通 Agent 也能进入 Loop，技能读取权限与业务工具权限分开。显式指定或预加载时提前激活，记录原因和版本。保留无技能时原分支。验证停用、越权、跨轮隔离、重复读取、决策预算与调用轨迹。模型实测前单独询问。

### 10.4-A · 快照与目录验收

在 apps/api 用 `uv run --locked --offline python -u -` 内联调用 prepare_debug_snapshot 和 load_skill_catalog，隔离库另传 `--env-file ../../infra/.env`。没有请求模型。当前目录函数可独立使用，尚未接入执行器。

- 开发库使用 studio_app 只读查询两个 1.0.0 真实版本。输入正序、倒序、单条和夹有不存在 UUID 的绑定，返回都按草稿顺序，保留 preload，跳过缺失项。可选工具全部缺失仍保留两个版本。
- 从 before_cursor_execute 捕获目录 SQL，空绑定 0 条，非空 1 条。下方为两条绑定的实测 SQL，仅调整换行。查询没有读取 instructions、resources，也没有行锁。

```sql
SELECT skill_versions.id AS id, skill_versions.name AS name,
       skill_versions.version AS version, skill_versions.description AS description,
       skill_version_policies.required_tools AS required_tools
FROM skill_versions JOIN skill_version_policies
  ON skill_version_policies.version_id = skill_versions.id
WHERE skill_versions.id IN ($1::UUID, $2::UUID)
  AND skill_version_policies.enabled IS true
```

- 隔离库旧草稿快照得到空元组。临时 Agent 的 r2 绑定升级审查 1.0.0，r3 改为带不同描述的 1.0.1。重读两份快照各自的目录，版本、描述、UUID 和预加载设置都匹配。仅在验收进程里改变白名单，撤掉必需 npm 权限后只剩发布摘要，恢复权限后各自版本重新可见。
- 另一连接分别停用新旧版本，重新构建目录时只过滤对应版本，不自动换版。两个绑定都停用时目录为空，恢复后可见。已清理临时记录，隔离库前后均为 6 个 Agent、0 个版本、0 条策略，借出连接数为 0。

### 10.4-B · 激活与资源读取（已验收）

每个 Turn 创建独立的 SkillRuntime。模型只传名称和资源键，服务端从目录解析 version_id，按 UUID 和 enabled 筛选。读取正文成功后才允许读取该版本的资源，直接取 JSONB 中指定键的文本。每个调用独立使用短会话，用本轮状态控制并发重复读取。已注入正文或资源只返回提示，无需回填第二份全文。

`read_skill` 首次读取只查询 `instructions`；版本不存在、缺少策略或已停用时返回 `TOOL_FORBIDDEN`，不标记激活。在 `apps/api` 用 `.venv\Scripts\python.exe -` 以内存 SQLite 验证了上述分支、并发重复读取只查一次、会话退出后连接归还；未连接 PostgreSQL 或调用模型。

ToolRegistry.execute 会把正常返回的映射包装成成功结果。预期内的拒绝需要显式映射到 tool_error，避免审计把失败记录为成功。10.4-C 再接入注册表、权限中间件、审计名称和时间线摘要。

**PostgreSQL 复验**　在 apps/api 运行 `uv run --locked --offline python -u -`，隔离库额外传入 `--env-file ../../infra/.env`。内联脚本将两个绑定方法注册到真实 ToolRegistry，通过 execute 调用。未请求方舟，尚未接通线上执行路径。

- 用 studio_app 读取已导入的升级审查 1.0.0。正文和清单分别发起 12 路并发，每组各执行 1 条 SQL、返回 1 份全文和 11 份已读标记。与原始技能包逐字比对通过，正文 1351 字符，清单 889 字符。SQL 分别选取 instructions 和 `CAST(skill_versions.resources ->> $1::TEXT AS VARCHAR)`，均按固定 UUID 和启用状态过滤。
- 8 次目录越权、激活顺序和参数错误在查询前被拒绝，4 个不存在的资源键返回 TOOL_DATA_NOT_FOUND。独立 Runtime 不能继承另一轮的激活状态。查到两处问题并修复，含空字符的路径触发 DataError，失败提示回显模型输入到步骤摘要。复验确认前者在参数层被拒绝，后者只输出固定提示。
- 隔离库导入同名的两个临时版本，正文与同路径资源互不串用，嵌套键按完整路径读取。建目录后停用阻止首次激活，激活后停用阻止新资源读取，恢复后可重试。已读标记不会再次查库或返回原文。
- 隔离库用表锁阻塞首次 SELECT，观察数据库等待后取消调用，等待同轮锁的第二个任务仍能取到正文。两库借出连接数均归零，隔离库临时版本与策略已清理。

### 10.4-C · 执行器接入（已验收）

1. 在 skills/runtime.py 为当前实例注册两个只读 ToolSpec。用绑定方法保留本轮激活状态，避免全局共享。描述里说明先激活，再按正文的引用读取资源。
2. 在 runtime/executor.py 用当前业务工具授权筛选目录。目录非空或命中原调试 Agent 时走 Loop。注册业务工具后只为非空目录加读取工具，同步扩展本轮中间件许可。目录只暴露名称和描述，首次请求不携带未激活技能的正文或资源。
3. 预加载、显式指定和自主发现共用同一个 Runtime。前两种在首次决策前加载，调用按版本去重，记录原因，失败时显式指定不可静默降级。首轮前的读取也要受总预算、工具超时和权限约束。
4. 在 tools/__init__.py 和 runtime/loop.py 适配公开工具名与步骤摘要。记录名称、版本与原因，不把正文、原始参数和完整工具响应写入步骤。真实模型验收前另行询问。

#### 自主发现实测

在 apps/api 用 `uv run --locked --offline --env-file ../../infra/.env python -u -` 运行临时脚本。隔离库导入两个真实 1.0.0 技能，两个临时 Agent 均按需加载。前两题的 Agent 只授权 npm，后两题的 Agent 没有业务工具。每题使用独立会话，从 create_turn 经 execute_turn 到 list_turns。观测 stream_decision 的实际请求和返回，逐次核对用量和步骤，再核对终态。以下为单次观测，未测统计成功率。

| 问题 | 实际工具顺序 | 各次决策总 Token | 输入 | 输出 | 合计 |
| --- | --- | --- | ---: | ---: | ---: |
| Vue 在 npm 的 latest | get_npm_latest，实测返回 3.5.48 | 1045 + 1164 | 2063 | 146 | 2209 |
| Vue 3.4.0 到 3.5.0，仅分析组件库 SPA 两项风险 | read_skill 加载 dependency-upgrade-review | 1176 + 2434 | 2936 | 674 | 3610 |
| 同版本区间，要求上线清单、通过条件与回滚信号 | read_skill 加载升级审查，再 read_skill_resource 读取清单 | 954 + 1868 + 2765 | 5139 | 448 | 5587 |
| 只按给定的 2.1.0 发布说明写三条摘要 | read_skill 加载 release-summary | 942 + 1875 | 2411 | 406 | 2817 |
| 合计 | 5 次工具调用 | 9 次决策 | 12549 | 1674 | 14223 |

- 首次请求只含技能名称、描述、使用规则和已授权工具定义，无版本 UUID、技能正文和清单内容。逐字核对工具回填，只有清单题收到 889 字符资源。各题事件数为 27、70、96、95，序号连续，均有唯一终态。每步从 running 到结束，步骤不含正文或资源路径。重读历史的步骤用量与终态累计一致。
- 用受控模型输出单独发出未授权 npm、GitHub、未绑定技能和激活前读取资源四种请求，全部返回 TOOL_FORBIDDEN 并记录 denied。前两项在工具分发前被拦截，后两项由技能运行时拒绝。未将受控样本计入真实用量。隔离库恢复为原 6 个 Agent，无临时会话、Turn、事件、版本和策略，连接归还。
- Studio 时间线增加技能和资料的图标与中文名称。使用 Vite SSR 按清单题的步骤和用量重放，核对标签、次数、数字格式与受控拦截提示，`pnpm --dir apps/studio run typecheck` 通过。未在浏览器重跑真实对话。

#### 首次决策前加载（已验收）

用 `/skill <name> <问题>` 作为本轮显式请求。只解析当前输入，保留原始问题以便回放和幂等判断。先校验显式目标，再合并可用目录中 preload 为真的绑定。显式指定优先，同一版本只读一次，目标不可用时拒绝执行。首轮前通过 execute_single_tool 的 iteration=0 复用超时、权限、审计和步骤回调。将转义后的正文与用户问题分区放入当前用户消息，资源继续按需读取。加载原因进入步骤摘要，原文留在本轮上下文。

在 apps/api 执行 `uv run --locked --offline --env-file ../../infra/.env python -u -`，隔离库分别创建独立会话。真实方舟题目为「Vue 3.4.0 升级到 3.5.0，应用为电商 SPA，请给一份精简的上线验证清单及回滚方案，包括通过条件和回滚触发信号。限 250 字。」两项技能均为 1.0.0，无业务工具权限，最大输出 1500 Token。显式请求加上 `/skill dependency-upgrade-review` 前缀。耗时从 execute_turn 开始算至完成，包含工具和事件持久化。

| 样本 | 预先读取 | 决策次数 | 输入 | 输出 | 总 Token | 耗时 ms | 回答字符数 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 自主发现 | 无 | 3 | 5310 | 670 | 5980 | 10250 | 429 |
| 预加载 | preload | 2 | 4193 | 727 | 4920 | 11000 | 551 |
| 显式指定 | explicit | 3 | 6131 | 743 | 6874 | 11360 | 673 |
| 预加载与指定同一版本 | explicit | 2 | 4193 | 491 | 4684 | 7234 | 495 |
| 修改工具描述后复验指定 | explicit | 2 | 4227 | 577 | 4804 | 8938 | 572 |

5 次均正常结束，每轮只注入一份升级审查正文、一份检查清单，步骤用量与终态相符。技术路径命中 5/5，不能据此推断稳定成功率。五份回答的原始字符数都超过 250，尚未实现严格篇幅约束。首次显式请求中模型额外调用一次 read_skill，运行时只返回已读标记。修正工具描述中要求先调用 read_skill 的歧义后，单次复验直接读取资源。原四组与复验使用了两版工具描述，耗时差异也受输出长度与上游波动影响。

同库受控输出验证了无效指令、未绑定、停用、空目录、撤销 npm 权限均在模型请求前失败。一个会话连续三轮「指定、普通、再指定」只在第 1、3 轮加载正文。两个提前激活都在第 0 轮，max_iterations=1 时仍能完成一次模型决策。故意再要求调用工具会触发 MAX_ITERATIONS_EXCEEDED。受控延迟区分 TOOL_TIMEOUT 与 AGENT_TIMEOUT，工具超时导致提前激活失败，未请求模型。隔离库恢复原计数，借出连接归零。

## 10.5 · Studio 与对照实验（已验收）

- 能力库从 [SkillLibrary.vue](../../apps/studio/src/features/skills/SkillLibrary.vue) 进入。导入以服务端目录名为输入，读取版本快照预览正文和引用文件，可复制、切换 Markdown、搜索、筛选、启停。当前接口只支持服务端已有目录，启停影响该版本所有绑定。
- 编辑器 [SkillBindings.vue](../../apps/studio/src/features/skills/SkillBindings.vue) 先检查依赖，选择后应用到本地草稿。换版保留原位置和模式，解除绑定不删除版本。PUT 与 409 冲突处理将有序列表视作完整字段，保留本地修改可能覆盖另一处的绑定调整，确认前对照两栏。
- 调试选择器将当前技能编码进原始问题，复用已有会话草稿和重试逻辑。切换自动选择会移除前缀。提交后本轮选择随输入清空，Agent 的预加载配置保持不变。
- 桌面与 390px 窄屏实测技能库、引用跳转及导入表单。编辑器实测双选绑定、预加载、本轮选择、草稿 JSON 和放弃修改。未向开发库保存或发起浏览器付费对话。临时 Uvicorn、隔离库和 Vite SSR 通过真实 SDK 验证导入、409、422、启停、依赖、保存、重置、排序、远端解绑和冲突合并。清理后仍为 6 个 Agent、0 个临时版本和策略。
- 根目录 `pnpm --dir apps/studio run build` 通过，含类型检查。`uv run --directory apps/api --locked --offline pytest -q tests/test_skill_runtime.py` 通过 5 项，覆盖解析、显式优先、去重和读取拒绝。未运行全量测试。

### 面试追问

1. **预加载一定更快吗？** 此题少用一次决策且少 1060 Token，耗时却多 750 ms。高频必用技能可以预加载，低命中任务需比较多轮输入成本、成功率以及延迟分位数。
2. **有去重锁为什么还要改工具描述？** 锁避免重复查库和注入正文。模型仍可能发起多余工具调用，再消耗一次模型决策。描述与服务端状态要一致。
3. **怎样限制 Skill 的权限？** 目录先按业务权限和启用状态筛选，读取只接受本轮名称与固定版本的资源键。中间件独立限制业务工具。提示词和分区标签只帮助理解，执行授权由服务端控制。

<a id="skill-management"></a>

## 10.6 · 技能管理补项（P0，A、B 已确认，C 已验收）

用户可以在技能库里从空白、外部包或已有版本开始，修改正文和资料，保存后离开，下次回来继续。发布、恢复草稿和切换 Agent 使用的版本是三个独立操作。

**建议贯穿案例**　做一个只读的「GitLab 分支简报」技能。v1 明确目标分支并输出短提交号，v2 加入来源和可选的近期提交摘要。以 list_branches 为必需依赖，list_commits 为可选依赖。缺少后者时只给可核实的分支信息。技能不携带令牌、项目私密内容或工具授权。模型只处理验收所需的最少数据。

| 阶段 | 预计投入 | 关键决定 | 通过条件 |
| --- | --- | --- | --- |
| A 在线创作和发布 | 3～4 小时 | 按技能名维护可编辑草稿，revision 管并发。版本字符串用于展示，发布后的版本 UUID 用于绑定 | 写到一半可保存，刷新能继续。发布时严格校验并原子写入版本和策略，旧 Agent 不自动跟随 |
| B 外部导入 | 2～3 小时 | 文件只是一种草稿来源。先校验预览，再由用户确认导入，复用 A 的编辑和发布流程 | 单文件和 ZIP 均可编辑，损坏包和非法路径不能破坏已有数据，上传不会自动运行或授权 |
| C 历史和回退 | 3～4 小时 | 从已发布版本恢复内容只更新草稿。把指定 Agent 换回旧版本只更新选中绑定 | 两个 Agent 可以同时使用不同版本。对比正文、资源、依赖，验证回退前后新会话及进行中 Turn 的隔离 |

**设计顺序**　先让草稿和发布快照各有明确的写入路径，上传就能沿用相同的校验与发布逻辑。最后用两份已发布快照验证版本切换。

<a id="skill-authoring"></a>

### 10.6-A · 在线编辑、保存与发布

- 沿用现有技能库、解析器、资源校验、版本表和固定 UUID 绑定。按技能归集历史版本，新增持久化草稿与 revision，旧版本和 Agent 绑定原地保留。数据迁移先核对已有版本与策略，再生成 OpenAPI 和 SDK 类型。
- 在 Studio 新建或从已发布版本创建草稿。支持编辑描述、指令、版本、工具依赖及引用资料，提供 Markdown 预览、未保存提示、显式保存、失败保留输入和并发冲突处理。服务端保存后刷新、重新登录或重启 API 仍能继续编辑。
- 发布前完整校验元数据、资源引用和依赖。新版本与策略在同一事务落库，重复版本拒绝覆盖。已有 Agent 的预加载设置和版本保持不变。继续支持原服务端目录导入和旧版本预览。

#### 10.6-A 实测记录

**一句话**　先把未写完的内容存为独立工作副本，发布时再生成可绑定的固定版本，让编辑、发布和已有智能体的执行互不干扰。

**一次实际操作的顺序**

1. 从技能库进入[编辑器](../../apps/studio/src/features/skills/SkillEditor.vue)。新建从空白开始，编辑新版会读取已发布版本的指令、引用资料和两组工具声明。已存在同名草稿时入口变成继续编辑。未保存编辑留在当前页，离开前提示，支持 Ctrl / Cmd + S。
2. [编辑状态](../../apps/studio/src/features/skills/useSkillEditor.ts)通过 [SDK](../../packages/sdk/src/skills.ts) 首次 POST /api/skills/drafts，得到草稿 UUID、revision 1 和保存时间。每个技能名只有一份草稿，名称首次保存后固定。刷新以地址中的 UUID 读取数据库内容。列表只读摘要，草稿不会出现在 Agent 可绑定列表。
3. 后续 PUT /api/skills/drafts/{id} 带上 revision。数据库在同一条 UPDATE 里匹配 ID 和修订号并递增，旧编辑器收到 409 并保留输入。新一轮同名草稿使用新 UUID，即使重新从 r1 起步也不会被旧页面写错。
4. 确认发布时如有修改，先单独保存，再 POST /api/skills/drafts/{id}/publish，仅传已保存的 revision。[发布服务](../../apps/api/src/agent_studio/skills/drafts.py)用 DELETE ... WHERE id = ... AND revision = ... RETURNING 取得该修订的正文，并在同一事务内校验技能包、资料路径、正文引用及工具依赖。复用[版本写入](../../apps/api/src/agent_studio/skills/service.py)，版本与策略全部成功才提交。任一失败都会回滚这次 DELETE，先前的保存仍有效。此事务不访问模型、磁盘或 MCP 服务。
5. 发布后打开新版本详情，Agent 仍绑定原 version_id。绑定时根据 Agent 的已授权工具检查依赖。运行时先合并 Agent 草稿与独立的 MCP 授权表，再按版本 UUID 过滤目录，激活后按需读取正文与资料。工具声明本身不产生授权。

**数据库与契约**　[迁移 a3d59f13977e](../../apps/api/migrations/versions/a3d59f13977e_create_skill_drafts.py) 只新增 skill_drafts。应用角色有 SELECT 和 DELETE，可插入 name、content，仅能更新 content、revision、updated_at。根目录运行 `uv run --directory apps/api --locked --offline --env-file ../../infra/.env alembic -x db=agent_studio_migrations upgrade head`，隔离库依次执行 downgrade -1、upgrade head、check，开发库 agent_studio 只执行 upgrade head 和 check。两个库均无模型漂移。运行 `pnpm api:generate`、`pnpm api:check`、`pnpm typecheck`、`pnpm build` 和 `git diff --check` 通过。

**真实验收**

- 本机原进程 8200 热重载后健康检查超时。使用独立 Uvicorn 8216、Studio 5186 和 PostgreSQL agent_studio_migrations 完成验收。临时代理最初改写 Host 导致写请求 403，页面保留输入。临时代理改为保留同源 Host 后通过。正式本机来源限制未改动。
- 实际并发 HTTP 请求同时新建得到 201/409，同修订保存 200/409，发布 201/409。空描述、缺少 references/a.md、必需与可选重复均为 422。旧修订和重复版本均为 409，逐次读取确认草稿仍在。成功发布后原草稿 404。
- 浏览器新建 gitlab-branch-brief，保存空正文并刷新，续写指令及 references/report.md，插入链接并预览。从技能库重新打开草稿，发布 v1.0.0。用隔离库内真实 GitLab 工具定义及 list_branches 映射绑定临时 Agent。首次绑定因隔离库缺少策略表 FOR SHARE 所需的 UPDATE 列权限失败，核对 Agent 仍为 r2。对齐开发库已有的 UPDATE(enabled) 权限后直接重试成功，Agent 为 r3。
- 编辑新版，故意重用 1.0.0，手机宽度下确认冲突提示和草稿保留。改为 2.0.0，加入可选 list_commits，成功发布。重新打开 Agent、查库并通过 get_agent_draft → load_access → load_skill_catalog → read_skill → read_skill_resource 验证，仍使用原 v1 和对应 report.md。缺少必需工具时目录为空。另测仅草稿筛选、桌面双栏和资料预览。未向方舟或远程 GitLab 发送请求，模型用量为零。隔离记录与临时授权已清理，开发库原有两份版本保持不变。
- 本阶段复用已发布版本模型，尚未增加上传、历史比较、定向回退和多用户身份系统。草稿为共享工作副本。当前产品的同名版本唯一性由数据库约束保证，版本号不要求单调增加。

**面试追问**　为什么发布要分两次提交？保存允许不完整内容，发布要求完整且可执行。若合成一次事务，发布失败也会撤销刚才的编辑。为什么不让 Agent 自动追最新？每个版本的工具依赖和指令可能不同，固定 UUID 便于复现、分批切换和回退。为什么版本表还要有唯一约束？草稿并发控制只协调同一份工作副本，原服务端导入入口也可能发布同名同版本。

<a id="skill-upload"></a>

### 10.6-B · 浏览器上传外部 Skill

**一句话**　把外部文件先转换成经过检查的草稿内容，让用户看清再决定导入，沿用原有的保存、发布和绑定流程。

**第一次使用**　打开技能库 → 导入技能 → 选择[示例 SKILL.md](../examples/gitlab-branch-brief/SKILL.md) → 检查正文和依赖 → 导入为草稿。编辑器左侧切换主文件和资料。选择「上传资料」或「＋」添加 Markdown，打开资料后点「插入到执行指令」，回到主文件预览，保存并发布。名称首次保存后固定，可在导入预览中改名。同名草稿只能改名新建或打开已有草稿，不能直接替换。旧的「从服务端目录导入版本」入口仍会直接生成版本。

**可接受的文件**

- 单文件必须命名为 SKILL.md，UTF-8，可含 BOM。用独立的 `---` 行包围 YAML，填写小写短横线名称 name 和描述 description，后面写非空执行指令。metadata.version 可省略，默认 1.0.0。required_tools 和 optional_tools 为工具名数组，可写在 metadata 或顶层，同一字段不能两处重复。额外的 metadata 不进入草稿。不要携带密钥。
- ZIP 可直接包含 SKILL.md 和 references/，也可共同放在单个顶层文件夹。只支持一个技能。允许嵌套 Markdown 资料，正文使用 `[标题](references/guide/checklist.md)` 这样的包根目录相对链接。资料路径不要包含空白和括号。正文与资料中的本地行内链接均须指向已列入清单的文件。当前不支持任意脚本、二进制附件、其他平台专用顶层配置或完整 Markdown 语法检查。
- 请求和解压后总量各最多 2 MiB，单文件 256 KiB，最多 50 份资料、100 个归档条目。沿用草稿正文 20 万字符、每份资料 10 万字符的限制。只读未加密的存储或 Deflate ZIP。拒绝越界路径、链接、重复条目、非文本、损坏包及缺失引用。预览禁用原始 HTML 和图片。内容仍需人工审阅，格式校验无法判断指令是否值得信任。

**从选择文件到运行的顺序**

1. [导入窗口](../../apps/studio/src/features/skills/UploadSkill.vue)把 File 作为二进制请求体发到 POST /api/skills/uploads/preview，查询参数 filename 只用于识别类型。一次发一份文件，没有 Base64 包装。编辑器补传资料走 /api/skills/uploads/resource，多文件在整批成功后才加入工作副本。
2. [路由](../../apps/api/src/agent_studio/skills/router.py)先检查管理来源，流式累计实际字节，超限返回 413，空文件与格式问题返回 422。线程中使用[上传解析](../../apps/api/src/agent_studio/skills/uploads.py)检查 ZIP 目录和文件大小，限制每次解压读量。全程在内存处理，不在磁盘解包，不启动脚本，不访问数据库、模型和外部工具。
3. 与本地导入共用 YAML 解析，与发布共用技能内容和引用校验。预览返回 SkillDraftCreate。用户点击确认才发 POST /api/skills/drafts。服务端仍按唯一约束处理竞态，预览后若其他人已创建同名草稿，第二次写入会收到 409。预览不产生临时版本，取消也无待清理的服务端文件。
4. 新草稿通过 UUID 重新读取，继续编辑走 10.6-A 的 revision 和发布事务。客户端提交的内容可修改，所以发布必须再次校验。发布本身不授予工具权限。在智能体中选择技能 → 查找缺失工具 → 勾选可信工具并确认技能映射 → 应用选择 → 返回技能列表选择需要的版本 → 保存智能体。此时才提交授权。

**实测**　真实 Uvicorn 8216、Studio 5186、PostgreSQL agent_studio_migrations。上传缺少 references/examples/report.md 的 ZIP 显示具体文件名。正常 ZIP 预览后草稿与版本仍为零。浏览器查看嵌套引用、导入 branch-report、补传 notes.md、切换文件、重复上传拦截、插入引用并刷新。重复导入时禁用覆盖，打开原草稿后发布 1.1.0。查库看到两份资料、必需 list_branches 和可选 list_commits。另导入单文件 weekly-brief，未写版本号，进入 1.0.0 草稿 r1。用隔离库内的真实 GitLab 目录定义验证缺失必需工具后的搜索和显式映射，返回技能选择器后仅提示缺可选工具。未保存 Agent 改动，未实际请求 GitLab 或模型。临时文件、授权、数据和独立进程已清理。Windows 下 8200 热重载出现间歇性超时。最后确认 8200 /health 返回 ok，5176 代理预览 docs/examples/gitlab-branch-brief/SKILL.md 返回 200。

**工程检查**　`uv run --directory apps/api --locked --offline pytest -q tests/test_skill_uploads.py` 通过 15 项。Windows ZIP 写入器会将反斜杠转为正斜杠，回归样本显式还原归档元数据后验证了拒绝逻辑。另验真实 HTTP 空文件 422、超过 2 MiB 的请求 413。执行 `pnpm api:generate`、`pnpm api:check`、`pnpm build` 和 `git diff --check`。无需数据库迁移。

<a id="skill-history"></a>

### 10.6-C · 历史、比较与版本回退（已验收）

- 版本历史展示来源、发布时间、状态、工具依赖及关联 Agent。比较正文、资源与依赖差异。选择「恢复到草稿」可继续编辑并发布新版本，保留原快照。
- 选择「回退使用版本」时展示目标版本与受影响的 Agent，用户明确选择要回退的 Agent 并确认。校验版本启用状态、工具权限和最新 revision，切换绑定、保留顺序与 preload，记录操作前后版本。失败时显示冲突并保留原绑定。回退成功后新会话可观测到目标版本，其他 Agent 和进行中的 Turn 不变。
- D15 接入 Agent 发布后，清楚区分草稿绑定与线上发布版本。线上变更沿用发布或回退流程，不直接改写已发布快照。

**一句话**　同一个技能可以给不同智能体使用不同版本，旧内容还能取回继续编辑。

#### 从点击回退到模型拿到资料

1. 在技能库打开「版本历史」。[SkillHistory.vue](../../apps/studio/src/features/skills/SkillHistory.vue) 调用 `GET /api/skills/history/{name}`，读取发布时间倒序的摘要、草稿修订，以及引用每个 UUID 的 Agent。旧库没有来源记录，统一显示「早期版本」。新版本区分在线创建、目录导入、文件上传和历史恢复。
2. 按两个 UUID 拉取快照。[skillDiff.ts](../../apps/studio/src/features/skills/skillDiff.ts) 从对照版向所选版本计算差异。红色减号表示切换后会消失的内容，绿色加号表示会出现的内容。工具按集合、资料按路径、正文按行比较。大段重写超过比较预算时显示前后全文。
3. 选旧版，点击「回退指定智能体」。初始无人勾选。提交目标 UUID 与每个选中 Agent 的 ID、旧版本 UUID 和 revision。[history.py](../../apps/api/src/agent_studio/skills/history.py) 按 ID 顺序锁定这些 Agent，核对当前绑定、目标所属技能及启用状态，再从已保存的授权和有效工具目录核对依赖。这个事务不请求模型或远端 MCP。
4. 只替换目标技能的 UUID，保留原顺序、预加载方式及其他配置。同一事务写入修订号和 `skill_switches`。任一 Agent 不符合条件，整批回滚。旧编辑页不能再用旧修订覆盖结果。
5. 下一轮从最新 Agent 配置生成运行快照。已开始的 Turn 继续沿原 UUID 读取指令和资源。启停与工具权限另行检查，切换版本没有授予新权限。D15 区分 Agent 草稿和线上发布版本后，线上仍需走发布流程。

**恢复到草稿**　只复制选定版本的描述、指令、资料和依赖。建议版本号在最近发布版上增加补丁号，保存时可调整。覆盖已有草稿需要用户确认，并校验草稿 UUID 与修订号。再次发布生成新快照。版本标签相同的活跃版本不能重复发布。

**技能和工具联选**　技能声明依赖名，Agent 负责授权。选择器检查当前草稿，缺少的必需工具若恰好对应一个可用的同名定义，显示服务和工具名。用户选中该行并应用，前端一起暂存技能和具体的服务、工具、定义 UUID 与映射名。取消不写入。保存时后端再次检查，撤销技能不会隐式撤销可能仍在共用的工具。多个同名来源、定义变更或别名冲突需手动处理。

#### 删除的范围

| 操作 | 数据变化 | 拒绝条件 |
| --- | --- | --- |
| 删除草稿 | 删除指定工作副本，保留发布记录 | 草稿已换或修订变化 |
| 删除单个版本或整个技能 | 版本标记 deleted_at，目录、详情、绑定入口排除。整项同时清除已确认的草稿 | 有 Agent 引用，包括已归档 Agent，或确认时的版本列表、草稿发生变化 |
| 删除 MCP | 删除本地服务配置和工具目录，保留外部服务 | 还有授权或服务修订改变 |
| 永久删除 Agent | 级联清除绑定、切换记录、会话、轮次和事件 | 修订冲突或有 pending、running 轮次 |

删除版本先独占锁定版本行再查引用。新绑定需共享锁定版本，避免一边刚查完无引用，另一边立刻绑定。由于草稿内的 UUID 位于 JSONB，数据库没有对这些值自动建立外键。归档保留技能引用，若计划删除技能又要保留对话，先解除技能绑定再归档。已移除的技能快照暂不清理，活跃版本部分唯一索引允许同名同版本重新发布，旧 UUID 保持隔离。降级迁移遇到已移除的快照会停止，避免旧结构重新暴露历史内容。

#### 实测记录

- 隔离库 `agent_studio_migrations` 执行 Alembic 升级、降级一步、再升级，开发库升级到 `5857a002373b`。两库核对模型与结构。隔离服务 8216 和构建预览 5186 用于写入验收。开发服务重启后在 5176 只读确认原有 GitLab 技能两版内容相同，原绑定可见。
- 真实 API 创建 weekly-review，A、B 绑定 v1。发布 v2 后两者仍在 v1。批量升级两者，再从浏览器只回退 A。A 的 r3 变为 r4 并保留预加载，B 保留 r3 和按需加载。恢复 v1 生成 2.0.1 草稿，浏览器核对指令与文件，API 发布后与 v1 内容相同，来源为历史恢复。重复发布返回 409，草稿仍可删除。
- 新会话显式指定该技能并要求读取 `references/report.md`。方舟两轮分别返回「团队 · 事项」与「项目 · 进度 · 风险」，用量 1903 和 1945 Token。第三轮 B 运行中从 v2 切回 v1，运行事件记录 read_skill 与 read_skill_resource 均使用 v2，回答仍含项目、进度、风险，用量 1967 Token。总计 3 个 Turn、6 次决策、5815 Token。
- 两个相同修订的并发切换返回 204 和 409。批量切换包含过期修订时没有部分提交。停用、缺少必需工具、归档、仍被引用、未确认新草稿或新增版本均拒绝。跨来源删除 Agent 返回 403。
- 浏览器选择 branch-sample，明确显示 GitLab · list_branches。取消后草稿未变化，应用并保存后在数据库读到精确授权，Runtime 成功加载技能。MCP 删除引导至体验 C。此项用隔离库中复制的真实工具定义验证绑定，没有访问远端 GitLab。
- 浏览器核对删除入口和引用提示。真实 DELETE 接口确认活跃任务保护、Agent 级联删除、MCP 解引用后删除、单版和整项删除、同名同版本再发布的新 UUID。删除后核对会话、轮次、事件和切换记录。临时数据、权限、预览及隔离服务已清理，原有 6 个 Agent 保留。
- `pnpm api:generate`、`pnpm api:check`、`pnpm typecheck`、`pnpm build`、`git diff --check` 通过。`uv run --directory apps/api --locked --offline pytest -q tests/test_skill_runtime.py tests/test_skill_uploads.py` 通过 20 项。

#### 面试追问

- **版本号已经唯一，为什么还绑定 UUID？** 版本号供人识别。删除后重建的同名版本可能有不同内容，旧引用必须继续指向原快照。
- **已经有行锁，为什么还比较 revision？** 行锁串行化数据库写入。用户打开弹窗到点击确认之间没有持锁，revision 用来识别这段时间里其他人已提交的修改。
- **为什么回退也查依赖？** 旧版可能需要已被撤销的工具。回退只能使用当前有效授权，权限不足时先在 Agent 编辑器补齐。
- **JSONB 存绑定有什么代价？** 读取草稿快捷，反查引用要展开数组，并由应用维护引用一致性。如果反查成为高频操作，可将绑定拆为带外键和索引的独立关系表。

<a id="studio-simplify"></a>

### 10.6-C 确认后 · Studio 交互精简

这次调整覆盖上文归档、技能绑定与工具选择的旧交互。用户只需要选择技能和版本，草稿可以分步配置。

- 智能体列表取消归档、快速创建和山景头像，侧栏取消快速前往。归档写入接口和业务查询中的归档过滤均已移除。历史 `archived_at` 留在数据库，无需迁移。旧 Agent 可以继续编辑与创建调试会话，原先归档时已撤销的工具不会自动恢复。
- 技能编辑器展开工具依赖后请求 `GET /api/skills/tool-options`。后端合并本地工具注册表和有效 MCP 目录，前端同名合并来源，必需和可选组互斥。只存工具名，不在技能中保存服务凭据。
- Agent 选择器按名称合并版本。默认最近发布的可用版本，已有绑定优先。换版直接替换 UUID，保留原顺序和预加载方式。新选技能或换版时，唯一匹配的同名必需 MCP 工具一起加入本地配置，保存 Agent 时一并提交。存在多个来源、定义变更或别名冲突时保留提示。缺必需工具时允许保存草稿，Runtime 过滤暂不可用的技能。版本历史里的批量回退仍校验目标依赖。
- 浏览器实测列表与网格切换、侧栏折叠、技能行内换版。临时 Agent 首选 v1.0.1，改为 v1.0.0 后自动匹配 GitLab 的 list_branches。移除该工具后保存至 r3，刷新后仍为 v1.0.0，显示缺失提示，实际运行目录为空。临时技能草稿分别选择 list_branches 和 list_commits，保存、刷新并核对数据库，必需组的工具在可选组禁用。
- 真实开发库原有 3 个普通 Agent、4 个历史归档 Agent，现可读取全部 7 个。用外层事务验证原归档 Agent 的保存、调试快照、创建 Session 与 Turn，回滚后修订仍为 r7。临时 Agent 和临时技能草稿已删除。未请求模型或远程 MCP。
- `pnpm api:generate`、`pnpm api:check`、`pnpm typecheck`、`pnpm build`、`git diff --check` 通过。Windows 热重载遇到 WinError 87，已重启开发 API 并验证 5176 代理。
