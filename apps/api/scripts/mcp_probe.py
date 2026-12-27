import sys
from typing import Any

from scripts.mcp_protocol import (
    PROTOCOL_VERSION,
    encode_message,
)


# 每条请求独立声明版本和客户端能力，保留调用方传入的业务参数。
def build_request(
    request_id: int,
    method: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    metadata = {
        "io.modelcontextprotocol/protocolVersion": PROTOCOL_VERSION,
        "io.modelcontextprotocol/clientCapabilities": {},
        "io.modelcontextprotocol/clientInfo": {"name": "agent-studio", "version": "0.1.0"},
    }
    request_params = {**(params or {}), "_meta": metadata}
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": method,
        "params": request_params,
    }


def main() -> None:
    discover_request = build_request(
        1,
        "server/discover",
    )

    list_request = build_request(
        2,
        "tools/list",
    )

    call_request = build_request(
        3,
        "tools/call",
        {
            "name": "get_npm_latest",
            "arguments": {
                "package": "vue",
            },
        },
    )

    # 直接写字节，避免 Windows 文本流重新编码或转换换行符。
    for request in (discover_request, list_request, call_request):
        sys.stdout.buffer.write(encode_message(request))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
