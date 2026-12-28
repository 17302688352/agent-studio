import asyncio
import json
import sys
from typing import Any

from agent_studio.tools import build_tool_registry
from agent_studio.mcp.protocol import (
    PROTOCOL_VERSION,
    encode_message,
)


registry = build_tool_registry(
    frozenset({
        "get_npm_latest",
        "get_github_release",
    })
)

SERVER_INFO = {
    "name": "dependency-server",
    "version": "1.0.0",
}


# 原样回传请求 ID，让客户端能把响应交给对应的等待者。
def build_result(
    request_id: int | str,
    data: dict[str, Any],
) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {
            **data,
            "resultType": "complete",
            "_meta": {
                "io.modelcontextprotocol/serverInfo": SERVER_INFO,
            },
        },
    }


# 协议错误单独放在 error 中，无法识别请求 ID 时不猜测关联对象。
def build_error(
    request_id: int | str | None,
    code: int,
    message: str,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response: dict[str, Any] = {
        "jsonrpc": "2.0",
        "error": {
            "code": code,
            "message": message,
        },
    }
    if request_id is not None:
        response["id"] = request_id
    if data is not None:
        response["error"]["data"] = data
    return response


# 只公布当前服务实际实现的能力，具体工具由 tools/list 列举。
def discover_server() -> dict[str, Any]:
    return {
        "cacheScope": "private",
        "ttlMs": 0,
        "supportedVersions": [PROTOCOL_VERSION],
        "capabilities": {
            "tools": {},
        },
    }


# 将 MCP 对象参数适配到已有注册表，区分未知工具和已知工具的执行失败。
async def call_tool(
    request_id: int | str,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    arguments_json = json.dumps(
        arguments,
        ensure_ascii=False,
    )
    result = await registry.execute(
        name,
        arguments_json,
    )
    is_error = result.get("ok") is not True
    if is_error:
        error = result["error"]
        if isinstance(error, dict) and error.get("code") == "TOOL_NOT_FOUND":
            return build_error(request_id, -32602, "Unknown tool")
        structured_content = result
    else:
        data = result.get("data", {})
        structured_content = data if isinstance(data, dict) else {}

    payload = {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    structured_content,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            }
        ],
        "structuredContent": structured_content,
        "isError": is_error,
    }
    return build_result(request_id, payload)


# 通知没有请求 ID，不产生响应。每条请求独立校验版本与能力后再分发。
async def dispatch(
    request: dict[str, Any],
) -> dict[str, Any] | None:
    request_id = request.get("id")
    if "id" in request and type(request_id) not in (int, str):
        return build_error(
            None,
            -32600,
            "Invalid Request: id must be a string or integer",
        )

    if request.get("jsonrpc") != "2.0":
        return build_error(
            request_id,
            -32600,
            "Invalid Request: jsonrpc must be '2.0'",
        )

    method = request.get("method")
    if not isinstance(method, str):
        return build_error(
            request_id,
            -32600,
            "Invalid Request: method must be a string",
        )

    if request_id is None:
        return None

    params = request.get("params", {})
    if not isinstance(params, dict):
        return build_error(
            request_id,
            -32600,
            "Invalid Request: params must be an object",
        )

    metadata = params.get("_meta")
    if (
        not isinstance(metadata, dict)
        or not isinstance(metadata.get("io.modelcontextprotocol/protocolVersion"), str)
        or not isinstance(metadata.get("io.modelcontextprotocol/clientCapabilities"), dict)
    ):
        return build_error(
            request_id,
            -32602,
            "Invalid params: missing or invalid protocol metadata",
        )

    version = metadata["io.modelcontextprotocol/protocolVersion"]
    if version != PROTOCOL_VERSION:
        return build_error(
            request_id,
            -32022,
            "Unsupported protocol version",
            {
                "supported": [PROTOCOL_VERSION],
                "requested": version,
            },
        )

    match method:
        case "server/discover":
            return build_result(request_id, discover_server())
        case "tools/list":
            # 工具目录可能受身份和授权影响，显式声明私有且立即过期。
            return build_result(request_id, {
                **registry.list_tools(), "cacheScope": "private", "ttlMs": 0,
            })
        case "tools/call":
            name = params.get("name")
            arguments = params.get("arguments", {})
            if (
                not isinstance(name, str)
                or not name.strip()
                or not isinstance(arguments, dict)
            ):
                return build_error(
                    request_id,
                    -32602,
                    "Invalid params: tools/call requires a name and arguments object",
                )
            return await call_tool(request_id, name, arguments)
        case _:
            return build_error(
                request_id,
                -32601,
                "Method not found",
            )


# 串行读取一行、写回一条响应，及时刷新管道。客户端关闭 stdin 后退出。
async def main() -> None:
    while True:
        line = await asyncio.to_thread(
            sys.stdin.buffer.readline
        )

        if not line:
            break

        try:
            request = json.loads(line.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            response = build_error(
                None,
                -32700,
                "Parse error",
            )
        else:
            if not isinstance(request, dict):
                response = build_error(
                    None,
                    -32600,
                    "Invalid Request: request must be an object",
                )
            else:
                response = await dispatch(request)

        if response is None:
            continue

        sys.stdout.buffer.write(encode_message(response))
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    asyncio.run(main())
