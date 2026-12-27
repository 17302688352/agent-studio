import asyncio

from agent_studio.mcp.client import MCPClient


# 实际用 npm 的版本查询对应 GitHub 发布记录，任一步失败也关闭子进程。
async def main() -> int:
    client = MCPClient()
    try:
        await client.start()
        server = await client.discover()
        print("协议版本", server["supportedVersions"])
        print("工具清单", [tool["name"] for tool in await client.list_tools()])

        npm = await client.call_tool("get_npm_latest", {"package": "vue"})
        print("npm", npm["structuredContent"])
        if npm["isError"]:
            return 1

        release = await client.call_tool(
            "get_github_release",
            {"package": "vue", "version": npm["structuredContent"]["version"]},
        )
        print("GitHub", release["structuredContent"])
        return 1 if release["isError"] else 0
    finally:
        await client.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
