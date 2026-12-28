from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol
from uuid import UUID

import httpx2
from pydantic import BaseModel, ValidationError


# 只回填可公开的错误码和提示，避免把上游异常细节交给模型。
def tool_error(code: str, message: str) -> dict[str, object]:
    return {
        "ok": False,
        "error": {"code": code, "message": message},
    }


class ToolExecutionError(Exception):
    """可公开的业务拒绝，由注册表统一转换为失败结果。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# 本地工具和动态工具共用同一份描述与调用契约。
class RegisteredTool(Protocol):
    @property
    def name(self) -> str:
        ...

    @property
    def description(self) -> str:
        ...

    @property
    def read_only(self) -> bool:
        ...

    def input_schema(self) -> dict[str, Any]:
        ...

    async def invoke(
        self,
        arguments: str,
    ) -> Mapping[str, object]:
        ...


@dataclass(frozen=True)
class ToolSpec[TArgs: BaseModel]:
    name: str
    description: str
    args_model: type[TArgs]
    handler: Callable[
        [TArgs],
        Awaitable[Mapping[str, object]],
    ]
    # 只读属性由服务端声明，不交给模型填写。
    read_only: bool = False

    def input_schema(self) -> dict[str, Any]:
        return self.args_model.model_json_schema()

    # 本地工具沿用强类型参数，统一结果只在 Registry 外层包装一次。
    async def invoke(
        self,
        arguments: str,
    ) -> Mapping[str, object]:
        try:
            args = self.args_model.model_validate_json(arguments)
        except ValidationError as exc:
            raise ToolExecutionError(
                "TOOL_INVALID_ARGUMENTS", "工具参数不符合要求，请检查参数名称和格式"
            ) from exc

        return await self.handler(args)


@dataclass(frozen=True)
class MCPOrigin:
    server_id: UUID
    remote_name: str
    transport: Literal["stdio", "http"] = "stdio"
    server_name: str | None = None
    definition_id: UUID | None = None


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}
        self._origins: dict[str, MCPOrigin] = {}

    # 只依据本轮注册表解析来源，模型不能自行提供服务标识。
    def origin(self, name: str) -> MCPOrigin | None:
        return self._origins.get(name)

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self._tools)

    # 拒绝同名注册，防止后加入的工具覆盖已有处理函数。
    def register(
        self,
        tool: RegisteredTool,
        *,
        origin: MCPOrigin | None = None,
    ) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool {tool.name!r} is already registered")

        self._tools[tool.name] = tool
        if origin is not None:
            self._origins[tool.name] = origin

    # 只向模型公布当前注册表允许调用的工具。
    def definitions(self) -> list[dict[str, object]]:
        definitions: list[dict[str, object]] = []
        for tool in self._tools.values():
            definitions.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.input_schema(),
                    },
                }
            )
        return definitions

    # 收到完整参数后按名称分发，区分模型入参错误与工具执行错误。
    async def execute(
        self,
        name: str,
        arguments: str,
    ) -> dict[str, object]:
        tool = self._tools.get(name)
        if tool is None:
            return tool_error("TOOL_NOT_FOUND", "工具不存在或未开放")

        try:
            result = await tool.invoke(arguments)
        except ToolExecutionError as exc:
            return tool_error(exc.code, exc.message)
        except httpx2.TimeoutException:
            return tool_error("TOOL_TIMEOUT", "工具请求超时")
        except httpx2.HTTPStatusError as exc:
            # 只有上游明确报告额度耗尽时，才把 403 归为限流。
            if (
                exc.response.status_code == 403
                and exc.response.headers.get("x-ratelimit-remaining") == "0"
            ):
                return tool_error("TOOL_RATE_LIMITED", "外部接口查询额度已用尽，请稍后再试")
            if exc.response.status_code == 404:
                return tool_error("TOOL_DATA_NOT_FOUND", "未找到对应的数据或发布版本")
            if exc.response.status_code in (502, 503, 504):
                return tool_error(
                    "TOOL_TEMPORARY_FAILURE",
                    "外部服务暂时不可用",
                )
            return tool_error("TOOL_UPSTREAM_ERROR", "外部服务请求失败")
        except httpx2.RequestError:
            return tool_error("TOOL_UNAVAILABLE", "外部服务暂时不可用")
        except ValueError:
            return tool_error("TOOL_INVALID_RESPONSE", "外部数据与请求不匹配")

        return {
            "ok": True,
            "data": dict(result),
        }

    # 仅允许只读工具针对明确的临时故障自动重试。
    def can_retry(
        self,
        name: str,
        result: dict[str, object],
    ) -> bool:
        tool = self._tools.get(name)
        if tool is None or not tool.read_only or result.get("ok") is not False:
            return False

        error = result.get("error")
        return isinstance(error, dict) and error.get("code") in (
            "TOOL_TIMEOUT", "TOOL_TEMPORARY_FAILURE",
        )

    # 保留参数模型的完整 Schema，避免 MCP 客户端丢失 $ref 引用的枚举定义。
    def list_tools(self) -> dict[str, Any]:
        tools = []
        for tool in self._tools.values():
            tools.append(
                {
                    "name": tool.name,
                    "description": tool.description,
                    "inputSchema": tool.input_schema(),
                }
            )
        return {"tools": tools}
