"""从已提交的配置创建短期管理连接，网络等待不占用数据库连接。"""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hashlib import sha256
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.config import MCPHTTPServer, RuntimeSettings
from agent_studio.mcp.adapter import MCPToolAdapter
from agent_studio.mcp.catalog import parse_mcp_tool
from agent_studio.mcp.client import MCPAuthorizationError, MCPClient, MCPClientUnavailableError, MCPError
from agent_studio.mcp.http_client import StreamableHTTPClient
from agent_studio.mcp.http_transport import resolve_endpoint
from agent_studio.mcp.protocol import PROTOCOL_VERSION
from agent_studio.mcp.schemas import (
    ConnectionCheck, Discovery, RefreshResult, ServerCreate, ServerDetail,
    ToolDefinition, ToolTrial, TrialResult,
)
from agent_studio.mcp.service import (
    ManagementError, compare_catalog, mark_failed, publish_catalog, read_server,
)
from agent_studio.runtime.harness import ExecutionLimits, RunBudget
from agent_studio.runtime.loop import execute_single_tool
from agent_studio.runtime.schemas import RunStep
from agent_studio.runtime.tool_middleware import build_tool_policy, build_trial_audit
from agent_studio.tools.calls import ToolCall
from agent_studio.tools.registry import ToolRegistry


# 凭据引用不能由浏览器任意配对到其他主机或路径。保存和连接时各检查一次。
def check_credential(data: ServerCreate, settings: RuntimeSettings) -> None:
    ref = data.credential_ref
    if ref and settings.mcp_credential_targets.get(ref) != data.target:
        raise ManagementError(403, "MCP_CREDENTIAL_DENIED", "该目标未获凭据使用许可")


async def validate_config(data: ServerCreate) -> None:
    if data.transport == "http":
        settings = RuntimeSettings()
        check_credential(data, settings)
        try:
            async with asyncio.timeout(5):
                await resolve_endpoint(data.target, settings.mcp_loopback_port)
        except (ValueError, OSError):
            raise ManagementError(422, "MCP_INVALID_TARGET", "目标地址不允许或无法解析") from None


# 摘要只比较工具语义和协议声明。JSON 对象属性顺序不影响版本。
def _definition(raw: dict[str, Any]) -> ToolDefinition:
    contract = {key: raw.get(key) for key in (
        "name", "description", "inputSchema", "outputSchema", "annotations", "execution",
    )}
    encoded = json.dumps(contract, ensure_ascii=False, sort_keys=True, allow_nan=False)
    if "\\u0000" in encoded:
        raise ValueError("Invalid MCP text")
    return ToolDefinition(
        name=raw["name"], description=raw.get("description", ""), input_schema=raw["inputSchema"],
        fingerprint=sha256(encoded.encode()).hexdigest(),
    )


# 管理连接用完即关闭，独立于 Agent 运行时的共享池，不影响在途调用。
@asynccontextmanager
async def open_catalog(snapshot: ServerDetail) -> AsyncIterator[
    tuple[list[ToolDefinition], dict[str, MCPToolAdapter], str]
]:
    settings = RuntimeSettings()
    check_credential(snapshot, settings)
    if snapshot.transport == "stdio":
        client = MCPClient()
    else:
        client = StreamableHTTPClient(
            MCPHTTPServer(url=snapshot.target, credential_ref=snapshot.credential_ref),
            loopback_port=settings.mcp_loopback_port,
        )
    try:
        try:
            async with asyncio.timeout(15):
                if isinstance(client, MCPClient):
                    await client.start()
                    await client.discover()
                    raw = await client.list_tools()
                else:
                    raw = await client.start()
            definitions = []
            adapters = {}
            for item in raw:
                tool = parse_mcp_tool(snapshot.id, item)
                if tool.remote_name in adapters:
                    raise ValueError("Duplicate tool")
                adapters[tool.remote_name] = MCPToolAdapter(
                    tool, client, trusted_dependency=snapshot.transport == "stdio",
                )
                definitions.append(_definition(item))
        except MCPAuthorizationError:
            raise ManagementError(502, "MCP_AUTH_FAILED", "对端拒绝连接，请检查凭据") from None
        except TimeoutError:
            raise ManagementError(504, "MCP_TIMEOUT", "发现工具超时") from None
        except (OSError, MCPClientUnavailableError):
            raise ManagementError(502, "MCP_UNAVAILABLE", "无法连接 MCP 服务") from None
        except (MCPError, ValueError, RecursionError):
            raise ManagementError(502, "MCP_INVALID_CATALOG", "协议、工具声明或参数定义无效") from None
        version = client.protocol_version if isinstance(client, StreamableHTTPClient) else PROTOCOL_VERSION
        yield sorted(definitions, key=lambda d: d.name), adapters, version
    finally:
        await client.close()


# 先完整取回候选目录并释放连接，之后才允许进入数据库写事务。
async def _fetch(snapshot: ServerDetail) -> tuple[list[ToolDefinition], str]:
    async with open_catalog(snapshot) as (tools, _, version):
        return tools, version


# 探测和预览不写库。带回原 revision，避免把旧预览误认成已保存目录。
async def inspect_server(
    db: AsyncSession, sid: UUID, revision: int, *, preview: bool,
) -> ConnectionCheck:
    snapshot = await read_server(db, sid, revision)
    started = perf_counter()
    tools, version = await _fetch(snapshot)
    check = ConnectionCheck(
        revision=revision, protocol_version=version,
        duration_ms=round((perf_counter() - started) * 1000), tool_count=len(tools),
    )
    if preview:
        return Discovery(**check.model_dump(), tools=tools, diff=compare_catalog(snapshot.tools, tools))
    return check


# 读快照 → 无事务发现 → 带原修订号提交。失败保留上次成功的所有工具。
async def refresh(db: AsyncSession, sid: UUID, revision: int) -> RefreshResult:
    snapshot = await read_server(db, sid, revision)
    try:
        discovered, _ = await _fetch(snapshot)
    except ManagementError as exc:
        exc.problem.revision = await mark_failed(db, snapshot, exc.problem.code)
        raise
    return await publish_catalog(db, snapshot, discovered)


# 操作者显式确认一个定义版本，试调不写 Agent 授权，也不创建会话。
async def trial(db: AsyncSession, sid: UUID, data: ToolTrial) -> TrialResult:
    if not data.confirm:
        raise ManagementError(403, "MCP_CONFIRM_REQUIRED", "试调将真正执行工具，请先确认")
    snapshot = await read_server(db, sid, data.revision)
    known = next((t for t in snapshot.tools if t.name == data.tool_name), None)
    if snapshot.last_error or not known or known.definition_id != data.definition_id:
        raise ManagementError(409, "MCP_REVIEW_REQUIRED", "请刷新目录并确认工具版本")
    async with open_catalog(snapshot) as (tools, adapters, _):
        live = next((t for t in tools if t.name == data.tool_name), None)
        if not live or live.fingerprint != known.fingerprint:
            raise ManagementError(409, "MCP_REVIEW_REQUIRED", "远端工具已变化，请刷新并重新确认")
        # 发现期间管理员可能已停用或替换服务。再读一次，归还连接后才允许发送。
        await read_server(db, sid, data.revision)
        adapter = adapters[data.tool_name]
        registry = ToolRegistry()
        registry.register(adapter, origin=adapter.origin)
        request_id = uuid4()
        budget = RunBudget(
            ExecutionLimits(tool_timeout_seconds=15, tool_retries=0, tool_concurrency=1),
            started_at=asyncio.get_running_loop().time(),
        )
        steps: list[RunStep] = []

        async def record(step: RunStep) -> None:
            steps.append(step)

        result = await execute_single_tool(
            call=ToolCall(str(request_id), adapter.name, json.dumps(data.arguments, ensure_ascii=False)),
            iteration=0, index=0, registry=registry, budget=budget, on_step=record,
            tool_middlewares=(build_trial_audit(request_id), build_tool_policy(registry.names)),
        )
        if not result["ok"]:
            error = result["error"]
            code = error["code"]
            status = {"TOOL_INVALID_ARGUMENTS": 422, "TOOL_TIMEOUT": 504, "TOOL_FORBIDDEN": 403}
            failure = ManagementError(status.get(code, 502), code, error["message"])
            failure.problem.request_id = request_id
            raise failure
        step = steps[-1]
        return TrialResult(
            request_id=request_id, duration_ms=step.duration_ms, rpc_id=step.mcp_request_id,
            data=result["data"],
        )
