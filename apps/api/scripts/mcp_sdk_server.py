"""独立 SDK 对端。只共享 npm 业务函数，协议、校验和 stdio 由 SDK 提供。"""

from mcp.server import MCPServer

from agent_studio.tools.dependencies import NpmLatestArgs, PackageName, get_npm_latest

server = MCPServer("sdk-dependencies", log_level="WARNING")


@server.tool()
async def lookup_npm_version(package: PackageName) -> dict[str, str]:
    """查询指定依赖的 npm latest 版本。"""
    return await get_npm_latest(NpmLatestArgs(package=package))


if __name__ == "__main__":
    server.run(transport="stdio")
