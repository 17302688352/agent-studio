"""独立 SDK 对端。默认 stdio，指定 --http-port 后提供仅限回环地址的认证服务。"""

import argparse
import os
from secrets import compare_digest

import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from agent_studio.tools.dependencies import NpmLatestArgs, PackageName, get_npm_latest

server = MCPServer("sdk-dependencies", log_level="WARNING")


@server.tool()
async def lookup_npm_version(package: PackageName, ctx: Context) -> dict[str, str]:
    """查询指定依赖的 npm latest 版本。"""
    # 请求携带进度令牌时，SDK 先发进度通知，再在同一条 SSE 响应中返回结果。
    await ctx.report_progress(0, 1, "正在查询 npm")
    return await get_npm_latest(NpmLatestArgs(package=package))


# 认证在 SDK 路由前执行，不接收浏览器跨域请求，不把令牌写入启动参数。
def create_http_app() -> ASGIApp:
    secret = os.environ.get("MCP_BEARER_LOCAL")
    if not secret:
        raise RuntimeError("MCP_BEARER_LOCAL is required")
    app = server.streamable_http_app(stateless_http=True)

    async def authorized(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = Request(scope).headers
            if "origin" in headers:
                await Response(status_code=403)(scope, receive, send)
                return
            supplied = headers.get("authorization", "").encode()
            if not compare_digest(supplied, f"Bearer {secret}".encode()):
                await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(scope, receive, send)
                return
        await app(scope, receive, send)

    return authorized


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-port", type=int)
    args = parser.parse_args()
    if args.http_port is None:
        server.run(transport="stdio")
    else:
        uvicorn.run(create_http_app(), host="127.0.0.1", port=args.http_port, access_log=False)
