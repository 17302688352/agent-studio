import sys

from agent_studio.mcp.protocol import (
    build_request,
    encode_message,
)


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
