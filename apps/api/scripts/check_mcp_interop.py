"""在独立进程中交叉验证两套 stdio 实现。手动运行会请求真实 npm。"""

import asyncio
import sys
from importlib.metadata import version
from uuid import UUID

from mcp import Client, StdioServerParameters
from mcp import MCPError as SDKError

from agent_studio.mcp.adapter import MCPToolAdapter
from agent_studio.mcp.catalog import build_mcp_catalog
from agent_studio.mcp.client import MCPClient
from agent_studio.mcp.protocol import PROTOCOL_VERSION
from agent_studio.tools.registry import ToolRegistry


class SDKPeerClient(MCPClient):
    # 只切换受信的本地入口，沿用正式客户端读写、匹配和回收逻辑。
    server_module = "scripts.mcp_sdk_server"


# 默认协商必须命中现代协议，不允许悄悄回落到旧版握手。
async def check_studio_server() -> str:
    params = StdioServerParameters(
        command=sys.executable, args=["-u", "-m", "agent_studio.mcp.server"],
    )
    async with Client(params, read_timeout_seconds=20) as client:
        assert client.protocol_version == PROTOCOL_VERSION
        assert client.server_capabilities.tools is not None
        listed = await client.list_tools()
        assert listed.cache_scope == "private" and listed.ttl_ms == 0
        tools = listed.tools
        assert {t.name for t in tools} == {"get_npm_latest", "get_github_release"}
        bad = await client.call_tool("get_npm_latest", {"package": "invalid"})
        assert bad.is_error
        try:
            await client.call_tool("missing", {})
        except SDKError as exc:
            assert exc.error.code == -32602
        else:
            raise AssertionError("自建 Server 未拒绝未知工具")

        result = await client.call_tool("get_npm_latest", {"package": "vue"})
        assert not result.is_error, "npm 查询失败"
        data = result.structured_content
        assert isinstance(data, dict) and data["package"] == "vue"
        assert data["source"] == "https://registry.npmjs.org/vue/latest"
        print("SDK Client -> Studio Server", client.protocol_version, len(tools), data["version"])
        return data["version"]


# 反方向使用 SDK 独立生成的工具名与 Schema，走平台实际的动态注册和执行路径。
async def check_sdk_server() -> str:
    client = SDKPeerClient()
    try:
        await client.start()
        discovered = await client.discover()
        assert discovered["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "sdk-dependencies"
        tools = await client.list_tools()
        sid = UUID("8e881a82-6daf-4dfb-93fa-9df4fbf42d06")
        name = "lookup_npm_version"
        catalog = build_mcp_catalog(sid, tools, frozenset({(sid, name)}))
        tool, = catalog.values()
        registry = ToolRegistry()
        adapter = MCPToolAdapter(tool, client)
        registry.register(adapter, origin=adapter.origin)

        bad = await registry.execute(tool.model_name, '{"package":"invalid"}')
        assert bad["error"]["code"] == "TOOL_INVALID_ARGUMENTS"
        # 另经协议直接发送，防止把本机的参数拒绝误判为 SDK 对端的错误响应。
        error = await client.call_tool(name, {"package": "invalid"})
        assert error["isError"] is True
        # SDK 2.4.1 将未知工具也作为执行错误返回，和自建服务的协议错误不同。
        missing = await client.call_tool("missing", {})
        assert missing["isError"] is True
        result = await registry.execute(tool.model_name, '{"package":"vue"}')
        assert result["ok"], "SDK Server 的 npm 查询失败"
        data = result["data"]
        assert data["package"] == "vue" and data["source"] == "https://registry.npmjs.org/vue/latest"
        print("Studio Client -> SDK Server", PROTOCOL_VERSION, len(tools), data["version"])
        return data["version"]
    finally:
        await client.close()


async def main() -> None:
    print("MCP Python SDK", version("mcp"))
    async with asyncio.timeout(75):
        first = await check_studio_server()
        second = await check_sdk_server()
    assert first == second, "两次查询的 npm latest 不一致，请核对上游发布时间"
    print("双向发现、动态 Schema、工具执行与错误分类通过")


if __name__ == "__main__":
    asyncio.run(main())
