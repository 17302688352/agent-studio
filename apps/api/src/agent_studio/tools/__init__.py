from agent_studio.tools.dependencies import (
    GithubReleaseArgs,
    NpmLatestArgs,
    get_github_release,
    get_npm_latest,
)

from agent_studio.tools.registry import (
    ToolRegistry,
    ToolSpec,
)


# 每次组装一个独立的注册表，显式绑定工具名称、参数模型和处理函数。
def build_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()

    registry.register(
        ToolSpec(
            name="get_npm_latest",
            description=(
                "查询 Vue 或 Vite 在 npm 上的 latest 版本。"
                "当用户询问最新版本或准备分析依赖升级时使用。"
                "返回包名、版本号、数据来源和查询时间。"
            ),
            args_model=NpmLatestArgs,
            handler=get_npm_latest,
            read_only=True,
        )
    )

    registry.register(
        ToolSpec(
            name="get_github_release",
            description=(
                "查询 Vue 或 Vite 指定版本的 GitHub 发布记录。"
                "需要提供准确的版本号。若要查询最新版本，先调用 get_npm_latest。"
                "返回具体变更记录、发布时间和来源。"
            ),
            args_model=GithubReleaseArgs,
            handler=get_github_release,
            read_only=True,
        )
    )

    return registry
