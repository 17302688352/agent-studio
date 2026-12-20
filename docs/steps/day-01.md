# 第一天 · 从仓库到第一个应用

## STEP 01.1 核对运行环境

在 agent-studio 根目录执行。用 `git status -sb` 确认分支和工作区，用 `git ls-remote origin refs/heads/master` 和 `git rev-parse HEAD` 对照远端与本地。验收时两者均为 `ce81a96` 开头的同一提交。

用 `node -v`、`pnpm -v`、`uv --version` 和 `uv python find 3.12` 检查工具链。用 `docker version` 同时检查客户端和引擎。环境结果见[进度](../progress.md)。

## STEP 01.2 pnpm 怎么识别工作区

**先预测，再执行。** 在 01.2 尚未创建应用时，下面两条命令会列出几个项目？在仓库根目录的 PowerShell 中分别运行。

```powershell
pnpm list -r --depth -1 --json
pnpm --filter '@agent-studio/studio' list --depth -1
```

第一条递归列出工作区项目，深度设为 -1 只看项目本身。第二条按包名查找 Studio。01.2 的结果分别是一个私有根项目和没有匹配项。到 01.3 再运行一次，比较输出。

### 三个文件如何配合

1. [package.json](../../package.json) 声明根项目名，`private` 防止意外发布根包，`packageManager` 记录本项目使用的 pnpm 版本。
2. [pnpm-workspace.yaml](../../pnpm-workspace.yaml) 声明要扫描的目录范围。`apps/*` 和 `packages/*` 只匹配各自的下一层。配置路径不会创建目录。未来只有 `pyproject.toml` 的 Python 工程由 uv 管理。
3. [pnpm-lock.yaml](../../pnpm-lock.yaml) 由 pnpm 生成。01.2 时 `importers` 下只有 `.`，代表根目录，空对象表示没有声明依赖。加入 Studio 后核对它是否出现独立记录。

### 亲手检验 Git 边界

```powershell
git check-ignore -v --no-index apps/api/.env.production apps/api/.env.example pnpm-lock.yaml
```

这条命令可以检查尚不存在的路径。输出中 `.env.*` 表示忽略，`!.env.example` 表示例外。锁文件没有匹配忽略规则，应当纳入版本管理。不要为这个实验写入任何真实密钥。

[.editorconfig](../../.editorconfig) 约定编辑器使用 UTF-8 和 LF，Python 缩进 4 个空格，其他文件默认 2 个。[.gitattributes](../../.gitattributes) 让 Git 在本机开启 `core.autocrlf` 时也按 LF 检出文本。用 `git check-attr text eol -- package.json` 核对。

### 复现实验

配置前，`pnpm list -r --depth -1 --json` 未列出项目。配置后，命令返回 `agent-studio`。执行 `pnpm -w exec node -p "process.cwd()"` 得到仓库根目录，pnpm 同时生成了首份锁文件。`pnpm install --frozen-lockfile --offline --ignore-scripts` 验证当前无依赖的根项目与锁文件一致。应用依赖的安装与构建在下一步单独验证。

## STEP 01.3 第一个 Vue 应用

### 从根命令追到应用

1. [根脚本](../../package.json)的 `dev:studio` 按包名选中 `@agent-studio/studio`。名称写错时，`--fail-if-no-match` 令命令失败，避免空跑。
2. [应用清单](../../apps/studio/package.json)声明自己的运行依赖 Vue 与 TDesign，以及 Vite、TypeScript 和 vue-tsc 等开发依赖。锁文件中 `importers` 多了 `apps/studio`，根目录仍为 `.: {}`。
3. [Vite 配置](../../apps/studio/vite.config.ts)固定开发地址为 `127.0.0.1:5176`。端口被占用时直接报错，避免自动换端口后误看其他项目。
4. [index.html](../../apps/studio/index.html) 加载 [main.ts](../../apps/studio/src/main.ts)，再由 Vue 挂载 [App.vue](../../apps/studio/src/App.vue)。页面只展示浏览器端的运行信息，未连接后端。

### 验收命令

以下命令均在仓库根目录执行。首次安装用 `pnpm install --frozen-lockfile`。本次已安装依赖后，用 `pnpm install --frozen-lockfile --offline` 复验成功。

| 命令 | 实测结果 |
| --- | --- |
| `pnpm list -r --depth -1 --json` | 列出根项目和 Studio |
| `pnpm dev:studio` | 开发页 5176 显示 development，按钮可展开和收起 |
| `pnpm typecheck` | vue-tsc 检查通过 |
| `pnpm build` | 根命令递归构建有 build 脚本的子项目 |
| `pnpm --dir apps/studio run build` | 指定应用目录独立执行类型检查和构建，输出到 apps/studio/dist |
| `pnpm --dir apps/studio run preview --host 127.0.0.1 --port 4176 --strictPort` | 读取已生成的 dist，浏览器显示 production 和 Vue 3.5.47 |

开发和预览命令会持续运行，已启动时直接访问即可。预览用于本机检查构建产物，正式部署后由 Nginx 提供静态文件。

### 两个实验

**实验一，观察源码与构建产物的区别。** 同时打开 [开发页](http://127.0.0.1:5176/) 与 [预览页](http://127.0.0.1:4176/)。只改 App.vue 中的“工作台前端已启动”，保存后观察两页。刷新预览页，再运行独立构建并刷新一次。对照 `import.meta.env.MODE` 和 `window.location.origin`，解释哪些信息由构建决定，哪些由打开页面的地址决定。结束时恢复文案，重新构建。

**实验二，验证项目边界。** 本次在 Studio 的 src 下临时引用了位于 apps 目录的外部 TypeScript 源文件。`pnpm typecheck` 报 TS6059，移除临时文件后通过。[tsconfig.json](../../apps/studio/tsconfig.json) 里的 `rootDir` 约束参与编译的源码范围。这个实验没有覆盖 CSS 跨目录引用、深层包导入或所有依赖方向，后续出现共享包时再补针对性检查。

### 面试追问

- 在一个仓库中，谁决定项目成员，谁管理依赖，谁负责执行任务？根脚本可以直接调用 uv，避免把 Python 的安装绑在前端的 preinstall 上。
- 为什么 Studio 的构建先运行 vue-tsc？Vite 负责转译和打包，类型检查单独负责发现脚本和 Vue 模板中的类型错误。把检查放在应用的构建入口，单独构建时也会执行。
