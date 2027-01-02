from uuid import UUID

from agent_studio.config import RuntimeSettings
from agent_studio.tools.dependencies import (
    GithubReleaseArgs,
    NpmLatestArgs,
    get_github_release,
    get_npm_latest,
)

from agent_studio.tools.registry import ToolRegistry, ToolSpec


# 依赖检查与执行共用同一份授权规则，技能声明不能给 Agent 增加权限。
def get_available_tools(
    agent_id: UUID, *, settings: RuntimeSettings | None = None,
) -> frozenset[str]:
    if settings is None:
        settings = RuntimeSettings()
    if settings.tool_agent_id != str(agent_id):
        return frozenset()
    return settings.allowed_tools


# 日志和调试事件只展示服务端已知的工具名，避免直接透出模型生成的字符串。
def public_tool_name(name: str) -> str:
    if name in ("get_npm_latest", "get_github_release", "read_skill", "read_skill_resource", "select_review_sources"):
        return name
    return "unknown"


# None 保留所有内置工具，空集合不注册任何工具。
def build_tool_registry(
    allowed_tools: frozenset[str] | None = None,
) -> ToolRegistry:
    registry = ToolRegistry()

    if allowed_tools is None or "get_npm_latest" in allowed_tools:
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

    if allowed_tools is None or "get_github_release" in allowed_tools:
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
