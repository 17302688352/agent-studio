"""手动联调，需要公网 npm 和 Cloudflare Docs。仅在本进程生成临时令牌。"""

import asyncio
import json
import os
import secrets
import socket
from uuid import uuid4

import uvicorn

from agent_studio.config import MCPHTTPServer, RuntimeSettings
from agent_studio.mcp.runtime import MCPRuntime, resolve_tool_access
from agent_studio.runtime.harness import ExecutionLimits, RunBudget
from agent_studio.runtime.loop import execute_single_tool
from agent_studio.runtime.tool_middleware import build_tool_policy
from agent_studio.tools.calls import ToolCall
from scripts.mcp_sdk_server import create_http_app


# 三条路径走同一套授权、注册、执行预算和事件逻辑。
async def check_connections(port: int, secret: str) -> None:
    agent, sdk, public = uuid4(), uuid4(), uuid4()
    search = "search_cloudflare_documentation"
    lookup = "lookup_npm_version"
    settings = RuntimeSettings(
        _env_file=None, tool_agent_id=None, mcp_grants={agent: {"get_npm_latest"}},
        mcp_loopback_port=port,
        mcp_http_servers={
            sdk: MCPHTTPServer(
                url=f"http://127.0.0.1:{port}/mcp", credential_ref="LOCAL", grants={agent: {lookup}},
            ),
            public: MCPHTTPServer(
                url="https://docs.mcp.cloudflare.com/mcp", grants={agent: {search}},
            ),
        },
    )
    runtime = MCPRuntime()
    try:
        await runtime.start(settings)
        access = resolve_tool_access(agent, runtime, settings)
        assert not resolve_tool_access(uuid4(), runtime, settings).remote
        registry = access.registry()
        names = {t.origin.remote_name: t.name for t in access.remote.values()}
        assert set(names) == {"get_npm_latest", lookup, search}, "未发现预期工具"
        steps = []

        async def record(step):
            steps.append(step)

        async def call(name: str, **params):
            budget = RunBudget(
                ExecutionLimits(tool_timeout_seconds=30), started_at=asyncio.get_running_loop().time(),
            )
            result = await execute_single_tool(
                call=ToolCall(str(uuid4()), names[name], json.dumps(params)),
                iteration=1, index=0, registry=registry, budget=budget,
                on_step=record, tool_middlewares=(build_tool_policy(registry.names),),
            )
            step = steps[-1]
            assert step.mcp_transport == ("stdio" if name == "get_npm_latest" else "http")
            print(step.mcp_transport, name, step.state, step.mcp_request_id, step.duration_ms, step.error_code)
            return result

        local = await call("get_npm_latest", package="vue")
        remote = await call(lookup, package="vue")
        assert local["ok"] and remote["ok"]
        for key in ("package", "version", "source"):
            assert local["data"][key] == remote["data"][key]
        print("Vue", remote["data"]["version"])
        for name in ("get_npm_latest", lookup):
            bad = await call(name, package="invalid")
            assert bad["error"]["code"] == "TOOL_INVALID_ARGUMENTS"
            assert steps[-1].mcp_request_id is None

        os.environ["MCP_BEARER_LOCAL"] = secrets.token_urlsafe(32)
        rejected = await call(lookup, package="vue")
        assert rejected["error"]["code"] == "TOOL_AUTH_FAILED"
        os.environ["MCP_BEARER_LOCAL"] = secret
        restored = await call(lookup, package="vue")
        assert restored["ok"] and steps[-1].mcp_request_id == 7
        docs = await call(search, query="What is a Cloudflare Worker?")
        assert docs["ok"] and "developers.cloudflare.com" in str(docs["data"])
        assert secret not in str(steps)
        print("公网检索、授权隔离、认证失效与恢复通过")
    finally:
        await runtime.close()


# 用真实回环 TCP 端口启动 SDK，退出时等待 Uvicorn 和连接池一起释放。
async def main() -> None:
    secret = secrets.token_urlsafe(32)
    os.environ["MCP_BEARER_LOCAL"] = secret
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_http_app(), log_level="warning", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(90):
                while not server.started:
                    if task.done():
                        raise RuntimeError("SDK 对端启动失败")
                    await asyncio.sleep(0.02)
                await check_connections(sock.getsockname()[1], secret)
        finally:
            server.should_exit = True
            await task
            os.environ.pop("MCP_BEARER_LOCAL", None)


if __name__ == "__main__":
    asyncio.run(main())
