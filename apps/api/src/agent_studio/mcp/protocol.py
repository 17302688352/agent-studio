import json
from typing import Any


PROTOCOL_VERSION = "2026-07-28"


# 业务字符串中的换行由 JSON 转义，末尾的 LF 才是 stdio 消息边界。
def encode_message(
    message: dict[str, Any],
) -> bytes:
    payload = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
    return (payload + "\n").encode("utf-8")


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
