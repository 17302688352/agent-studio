import json
from typing import Any


PROTOCOL_VERSION = "2026-07-28"


# 业务字符串中的换行由 JSON 转义，末尾的 LF 才是 stdio 消息边界。
def encode_message(
    message: dict[str, Any],
) -> bytes:
    payload = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
    return (payload + "\n").encode("utf-8")
