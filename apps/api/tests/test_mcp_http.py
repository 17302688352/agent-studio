"""只使用回环 TCP 的故障验收，不依赖外网、数据库和模型。"""

import asyncio
import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from agent_studio.chat import ToolCallsReady
from agent_studio.config import MCPHTTPServer
from agent_studio.mcp.adapter import MCPToolAdapter
from agent_studio.mcp.catalog import parse_mcp_tool
from agent_studio.mcp.client import (
    MCPAuthorizationError, MCPClientUnavailableError, MCPError, MCPOutcomeUnknownError,
)
from agent_studio.mcp.dynamic import BoundTool
from agent_studio.mcp.http_client import StreamableHTTPClient
from agent_studio.mcp.http_transport import resolve_endpoint
from agent_studio.mcp.operations import _definition
from agent_studio.mcp.protocol import PROTOCOL_VERSION
from agent_studio.mcp.schemas import ServerRead, ToolRead
from agent_studio.runtime.harness import ExecutionLimits, RunBudget
from agent_studio.runtime.loop import append_tool_results
from agent_studio.tools.calls import ToolCall
from agent_studio.tools.registry import ToolExecutionError, ToolRegistry

pytestmark = pytest.mark.anyio


@pytest.fixture
async def peer():
    calls = []
    mode = {"value": "ok"}
    disconnected = asyncio.Event()
    started = asyncio.Event()

    # 收到完整请求体后才计数或断开，模拟远端可能已经提交操作的时刻。
    async def serve(reader, writer):
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            size = int(headers.lower().split(b"content-length: ")[1].split(b"\r\n")[0])
            msg = json.loads(await reader.readexactly(size))
            calls.append(msg["method"])
            if mode["value"] in ("initialize", "denied"):
                if msg["method"] == "server/discover":
                    code = -32601 if mode["value"] == "initialize" else -32602
                    body = json.dumps({"jsonrpc": "2.0", "error": {"code": code, "message": "error"},
                                       "id": msg["id"]}).encode()
                    writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Type: application/json\r\nConnection: close\r\n"
                                 + f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
                    await writer.drain()
                    return
                assert b"mcp-method:" not in headers.lower() and "_meta" not in msg["params"]
                if msg["method"] == "initialize":
                    assert b"mcp-protocol-version:" not in headers.lower()
                    assert msg["params"]["protocolVersion"] == "2025-11-25"
                else:
                    assert b"mcp-protocol-version: 2025-11-25" in headers.lower()
                if msg["method"] == "notifications/initialized":
                    assert "id" not in msg
                    writer.write(b"HTTP/1.1 202 Accepted\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    await writer.drain()
                    return
            if msg["method"] == "server/discover":
                data = {"supportedVersions": [PROTOCOL_VERSION], "capabilities": {"tools": {}}}
            elif msg["method"] == "initialize":
                data = {"protocolVersion": "2025-11-25", "capabilities": {"tools": {}}}
            elif msg["method"] == "tools/list":
                name = "changed" if mode["value"] == "changed" else "submit"
                data = {"tools": [{"name": name, "inputSchema": {"type": "object"}}]}
            else:
                started.set()
                match mode["value"]:
                    case "disconnect":
                        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                                     b"Content-Length: 500\r\n\r\n: waiting\n\n")
                        await writer.drain()
                        return
                    case "timeout":
                        await reader.read()
                        disconnected.set()
                        return
                    case "redirect":
                        writer.write(b"HTTP/1.1 307 Temporary Redirect\r\nLocation: /other\r\n"
                                     b"Content-Length: 0\r\n\r\n")
                        await writer.drain()
                        return
                    case "oversize":
                        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                                     b"Content-Length: 1048577\r\n\r\n" + b" " * 1048577)
                        await writer.drain()
                        return
                data = {"structuredContent": {"accepted": True}}
            body = json.dumps({"jsonrpc": "2.0", "result": data, "id": msg["id"]}).encode()
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n"
                         + f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async with await asyncio.start_server(serve, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        config = MCPHTTPServer(url=f"http://127.0.0.1:{port}/mcp")
        client = StreamableHTTPClient(config, loopback_port=port)
        try:
            yield client, mode, calls, started, disconnected
        finally:
            await client.close()


async def test_initialize_only_after_method_not_found(peer):
    client, mode, calls, *_ = peer
    mode["value"] = "denied"
    with pytest.raises(MCPError) as error:
        await client.start()
    assert error.value.code == -32602 and calls == ["server/discover"]
    mode["value"] = "initialize"
    result = await client.call_tool("submit")
    assert result["structuredContent"]["accepted"] and client.protocol_version == "2025-11-25"
    assert calls[1:] == ["server/discover", "initialize", "notifications/initialized", "tools/list", "tools/call"]


@pytest.mark.parametrize(("fault", "expected"), [
    ("revoked", "TOOL_FORBIDDEN"),
    ("revoked_during_discovery", "TOOL_FORBIDDEN"),
    ("schema_changed", "MCP_REVIEW_REQUIRED"),
    ("authorized", None),
])
async def test_bound_tool_checks_access_before_rpc(peer, monkeypatch, fault, expected):
    """只替代授权查询结果。用回环服务收到的请求区分握手、发现和真正执行。"""
    client, mode, calls, *_ = peer
    mode["value"] = "initialize"
    monkeypatch.setenv("STUDIO_MCP_LOOPBACK_PORT", str(client._transport.loopback_port))
    server = ServerRead(
        id=uuid4(), name="Example", transport="http", target=client._transport.config.url,
        revision=2, created_at=datetime.now(UTC), discovered_at=datetime.now(UTC), last_error=None,
    )
    schema = {"type": "object"}
    if fault == "schema_changed":
        schema["required"] = ["project"]
    saved = _definition({"name": "submit", "inputSchema": schema})
    tool = ToolRead(**saved.model_dump(), definition_id=uuid4())
    agent_id = uuid4()
    factory = MagicMock()

    # 第二次查库时，远端已收到 tools/list，但还不应收到 tools/call。
    async def lookup(_query):
        if fault == "revoked" or (fault == "revoked_during_discovery" and "tools/list" in calls):
            return None
        return agent_id

    factory.return_value.__aenter__.return_value.scalar = AsyncMock(side_effect=lookup)
    bound = BoundTool(agent_id, factory, server, tool, None)
    if expected:
        with pytest.raises(ToolExecutionError) as error:
            await bound.invoke("{}")
        assert error.value.code == expected
    else:
        assert await bound.invoke("{}") == {"accepted": True}
    discovery = ["server/discover", "initialize", "notifications/initialized", "tools/list"]
    if fault == "revoked":
        assert not calls
    else:
        assert calls == discovery + ([] if expected else ["tools/call"])


async def test_file_credential_requires_exact_target(peer, monkeypatch, tmp_path):
    client, _, calls, *_ = peer
    target = client._transport.config.url
    monkeypatch.setattr("agent_studio.mcp.http_transport.API_DIR", tmp_path)
    monkeypatch.delenv("MCP_BEARER_EXAMPLE", raising=False)
    monkeypatch.setenv("STUDIO_MCP_CREDENTIAL_TARGETS", json.dumps({"EXAMPLE": target + "/other"}))
    (tmp_path / ".env.mcp").write_text("MCP_BEARER_EXAMPLE=example-key\n", encoding="utf-8-sig")
    client._transport.config = MCPHTTPServer(url=target, credential_ref="EXAMPLE")
    with pytest.raises(MCPAuthorizationError):
        await client.start()
    assert not calls
    monkeypatch.setenv("STUDIO_MCP_CREDENTIAL_TARGETS", json.dumps({"EXAMPLE": target}))
    await client.start()
    assert calls == ["server/discover", "tools/list"]


@pytest.mark.parametrize("fault", ["disconnect", "timeout"])
async def test_uncertain_call_stops_turn_and_next_calls_rediscover_once(peer, fault):
    client, mode, calls, _, disconnected = peer
    raw, = await client.start()
    tool = MCPToolAdapter(parse_mcp_tool(uuid4(), raw), client)
    registry = ToolRegistry()
    registry.register(tool, origin=tool.origin)
    budget = RunBudget(
        ExecutionLimits(tool_timeout_seconds=0.4, tool_retries=3, tool_concurrency=1),
        started_at=asyncio.get_running_loop().time(),
    )
    mode["value"] = fault
    with pytest.raises(ToolExecutionError) as failed:
        await append_tool_results(
            [], decision=ToolCallsReady(model="offline", calls=[ToolCall("call", tool.name, "{}")]),
            registry=registry, budget=budget,
        )
    assert failed.value.code == "TOOL_OUTCOME_UNKNOWN"
    assert not client.connected and not budget.tool_slots.locked()
    if fault == "timeout":
        await asyncio.wait_for(disconnected.wait(), 2)
    assert calls == ["server/discover", "tools/list", "tools/call"]
    mode["value"] = "ok"
    responses = await asyncio.gather(client.call_tool("submit"), client.call_tool("submit"))
    assert all(r["structuredContent"]["accepted"] for r in responses)
    assert calls[3:] == ["server/discover", "tools/list", "tools/call", "tools/call"]
    await client.close()
    with pytest.raises(MCPClientUnavailableError):
        await client.call_tool("submit")


async def test_cancel_closes_stream_and_rejects_changed_catalog(peer):
    client, mode, calls, started, disconnected = peer
    await client.start()
    mode["value"] = "timeout"
    task = asyncio.create_task(client.call_tool("submit"))
    await asyncio.wait_for(started.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.wait_for(disconnected.wait(), 2)
    mode["value"] = "changed"
    with pytest.raises(MCPClientUnavailableError):
        await client.call_tool("submit")
    assert calls[-2:] == ["server/discover", "tools/list"]
    assert calls.count("tools/call") == 1


async def test_response_limits_and_no_redirect(peer):
    client, mode, calls, *_ = peer
    await client.start()
    mode["value"] = "redirect"
    with pytest.raises(MCPClientUnavailableError):
        await client.call_tool("submit")
    assert len(calls) == 3
    mode["value"] = "oversize"
    with pytest.raises(MCPOutcomeUnknownError):
        await client.call_tool("submit")


async def test_reject_untrusted_target_or_missing_credential(peer, monkeypatch):
    client, _, calls, *_ = peer
    for target in ("http://127.0.0.1:8000/mcp", "https://127.0.0.1/mcp",
                   "https://169.254.169.254/mcp", "https://user:pass@host/mcp",
                   "https://example.com/mcp?token=bad"):
        with pytest.raises(ValueError):
            await resolve_endpoint(target, None)
    monkeypatch.delenv("MCP_BEARER_TEST", raising=False)
    transport = client._transport
    config = transport.config.model_copy(update={"credential_ref": "TEST"})
    denied = StreamableHTTPClient(config, loopback_port=transport.loopback_port)
    try:
        with pytest.raises(MCPAuthorizationError):
            await denied.start()
        assert not calls
    finally:
        await denied.close()
