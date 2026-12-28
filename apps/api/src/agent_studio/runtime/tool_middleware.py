import asyncio
import json
import logging
from time import perf_counter
from uuid import UUID

from agent_studio.mcp.client import current_tool_rpc
from agent_studio.runtime.middleware import (
    Next,
    ToolContext,
    ToolMiddleware,
    ToolResult,
)
from agent_studio.tools import public_tool_name
from agent_studio.tools.registry import tool_error

logger = logging.getLogger("uvicorn.error.agent_studio.audit")


# 使用服务端工具白名单，在实际分发前检查调用权限。
def build_tool_policy(
    allowed_tools: frozenset[str],
) -> ToolMiddleware:

    # 即使模型主动请求未公布的工具，也要在申请许可和分发前拒绝。
    async def policy(
        context: ToolContext,
        next_call: Next[ToolResult],
    ) -> ToolResult:

        if context.tool_name not in allowed_tools:
            return tool_error(
                "TOOL_FORBIDDEN",
                "当前智能体无权使用该工具",
            )

        return await next_call()

    return policy


# 每次逻辑工具调用只记录一次审计结果。
def build_tool_audit(
    *,
    agent_id: UUID,
    turn_id: UUID,
) -> ToolMiddleware:
    return _audit({"event": "tool.finished", "agent_id": str(agent_id), "turn_id": str(turn_id)})


# 管理员试调独立关联 request_id，不伪造 Agent 或 Turn 记录。
def build_trial_audit(request_id: UUID) -> ToolMiddleware:
    return _audit({"event": "mcp.trial.finished", "request_id": str(request_id)})


def _audit(scope: dict[str, str]) -> ToolMiddleware:

    # 闭包只共享本轮标识，计时和结果保留在每次调用的局部作用域。
    async def audit(
        context: ToolContext,
        next_call: Next[ToolResult],
    ) -> ToolResult:

        started = perf_counter()
        outcome = "exception"

        try:
            result = await next_call()
            if result.get("ok") is True:
                outcome = "success"
            else:
                error = result.get("error")
                code = error.get("code") if isinstance(error, dict) else None
                outcome = "denied" if code == "TOOL_FORBIDDEN" else "error"

            return result

        except asyncio.CancelledError:
            outcome = "cancelled"
            raise

        finally:
            duration_ms = round((perf_counter() - started) * 1000)
            # 按白名单构造日志，省略调用 ID、原始参数、返回值及异常文本。
            record = {
                **scope,
                "tool": public_tool_name(context.tool_name),
                "iteration": context.iteration,
                "outcome": outcome,
                "duration_ms": duration_ms,
            }
            if context.origin is not None:
                record.update(
                    tool=context.origin.remote_name,
                    mcp_server_id=str(context.origin.server_id),
                    mcp_definition_id=str(context.origin.definition_id) if context.origin.definition_id else None,
                    mcp_transport=context.origin.transport,
                    mcp_request_id=current_tool_rpc.get(),
                )
                if context.iteration > 0:
                    record["model_call_ref"] = context.call_ref
            logger.info("%s", json.dumps(record, ensure_ascii=False))

    return audit
