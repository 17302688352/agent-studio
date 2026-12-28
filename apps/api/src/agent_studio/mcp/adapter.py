import json
from collections.abc import Mapping
from copy import deepcopy
from typing import Any, Literal, Protocol

from jsonschema import Draft202012Validator
from jsonschema.exceptions import (
    SchemaError,
    ValidationError,
)
from referencing import Registry
from referencing.exceptions import Unresolvable

from agent_studio.mcp.catalog import MCPTool
from agent_studio.mcp.client import (
    MCPAuthorizationError, MCPClientUnavailableError, MCPError, MCPOutcomeUnknownError,
)
from agent_studio.tools.registry import MCPOrigin, ToolExecutionError


# 传输由连接持有者管理，适配器只需要调用工具。
class ToolCaller(Protocol):
    @property
    def transport(self) -> Literal["stdio", "http"]: ...

    async def call_tool(
        self, name: str, arguments: dict[str, Any],
    ) -> dict[str, Any]: ...


# 只识别自建服务的公开错误，第三方返回的错误文本和重试指示不直接透传。
_DEPENDENCY_ERRORS = {
    "TOOL_TIMEOUT": "工具请求超时",
    "TOOL_RATE_LIMITED": "外部接口查询额度已用尽，请稍后再试",
    "TOOL_DATA_NOT_FOUND": "未找到对应的数据或发布版本",
    "TOOL_TEMPORARY_FAILURE": "外部服务暂时不可用",
    "TOOL_UNAVAILABLE": "外部服务暂时不可用",
    "TOOL_UPSTREAM_ERROR": "外部服务请求失败",
    "TOOL_INVALID_RESPONSE": "外部数据与请求不匹配",
    "TOOL_INVALID_ARGUMENTS": "工具参数不符合要求",
}


class MCPToolAdapter:
    # 注册时检查方言和结构，空引用库禁止自动联网获取外部 Schema。
    def __init__(
        self,
        tool: MCPTool,
        client: ToolCaller,
        *,
        trusted_dependency: bool = False,
    ) -> None:
        self._tool = tool
        self._client = client
        self._trusted_dependency = trusted_dependency
        self._schema = deepcopy(tool.input_schema)

        label = f"MCP tool {tool.remote_name!r} on server {tool.server_id}"
        if self._schema.get("type") != "object":
            raise ValueError(f"{label}: inputSchema root type must be 'object'")

        dialect = Draft202012Validator.META_SCHEMA["$id"]
        if "$schema" in self._schema:
            declared_dialect = self._schema["$schema"]
            if declared_dialect not in (dialect, f"{dialect}#"):
                raise ValueError(f"{label}: unsupported inputSchema dialect {declared_dialect!r}")

        try:
            Draft202012Validator.check_schema(self._schema)
        except SchemaError as exc:
            raise ValueError(f"{label}: invalid inputSchema: {exc.message}") from exc

        self._validator = Draft202012Validator(self._schema, registry=Registry())

    @property
    def origin(self) -> MCPOrigin:
        return MCPOrigin(self._tool.server_id, self._tool.remote_name, self._client.transport)

    @property
    def name(self) -> str:
        return self._tool.model_name

    @property
    def description(self) -> str:
        return self._tool.description

    @property
    def read_only(self) -> bool:
        return False

    def input_schema(self) -> dict[str, Any]:
        return deepcopy(self._schema)

    # 模型参数必须先在本地通过校验，拒绝时不产生 RPC。
    def _validate_arguments(
        self,
        arguments: str,
    ) -> dict[str, Any]:
        # Python 默认接受 NaN 和 Infinity，协议传输只接受标准 JSON 数值。
        def reject_constant(_: str) -> None:
            raise ValueError("Non-finite JSON number")

        try:
            data = json.loads(arguments, parse_constant=reject_constant)
            if not isinstance(data, dict):
                raise ToolExecutionError(
                    "TOOL_INVALID_ARGUMENTS", "工具参数不符合要求"
                )
            self._validator.validate(data)
        except (ValueError, ValidationError) as exc:
            raise ToolExecutionError(
                "TOOL_INVALID_ARGUMENTS", "工具参数不符合要求"
            ) from exc
        except (Unresolvable, RecursionError) as exc:
            raise ToolExecutionError(
                "TOOL_INVALID_SCHEMA", "工具参数规范包含无法解析的引用"
            ) from exc

        return data

    # 发送原始工具名；协议、连接和工具失败分别转换，保留任务取消传播。
    async def invoke(
        self,
        arguments: str,
    ) -> Mapping[str, object]:
        args = self._validate_arguments(arguments)
        try:
            result = await self._client.call_tool(self._tool.remote_name, args)
        except MCPAuthorizationError as exc:
            raise ToolExecutionError("TOOL_AUTH_FAILED", "MCP 服务授权失败，请检查连接凭据") from exc
        except MCPOutcomeUnknownError as exc:
            raise ToolExecutionError("TOOL_OUTCOME_UNKNOWN", str(exc)) from exc
        except MCPError as exc:
            raise ToolExecutionError(
                "TOOL_PROTOCOL_ERROR", "工具协议请求失败"
            ) from exc
        except TimeoutError as exc:
            raise ToolExecutionError("TOOL_TIMEOUT", "工具请求超时") from exc
        except (OSError, MCPClientUnavailableError) as exc:
            raise ToolExecutionError(
                "TOOL_UNAVAILABLE", "工具服务暂时不可用"
            ) from exc
        except ValueError as exc:
            raise ToolExecutionError(
                "TOOL_INVALID_RESPONSE", "工具服务返回了无效响应"
            ) from exc

        return self._parse_result(result)

    # 优先保留结构化值；纯文本工具也能生成 Registry 约定的对象结果。
    def _parse_result(self, result: dict[str, Any]) -> Mapping[str, object]:
        invalid = ToolExecutionError("TOOL_INVALID_RESPONSE", "工具服务返回了无效响应")
        if not isinstance(result, dict) or result.get("resultType", "complete") != "complete":
            raise invalid
        is_error = result.get("isError", False)
        if not isinstance(is_error, bool):
            raise invalid

        data = result.get("structuredContent")
        if is_error:
            if self._trusted_dependency and isinstance(data, dict):
                error = data.get("error")
                code = error.get("code") if isinstance(error, dict) else None
                if isinstance(code, str) and code in _DEPENDENCY_ERRORS:
                    raise ToolExecutionError(code, _DEPENDENCY_ERRORS[code])
            raise ToolExecutionError("TOOL_EXECUTION_ERROR", "工具执行失败")

        if "structuredContent" in result:
            return data if isinstance(data, dict) else {"value": data}

        blocks = result.get("content")
        if not isinstance(blocks, list):
            raise invalid
        texts = [
            block["text"] for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
            and isinstance(block.get("text"), str) and block["text"].strip()
        ]
        if not texts:
            raise invalid
        return {"text": "\n".join(texts)}
