"""只向服务端配置的确切端点发 POST，按协商的 HTTP 协议接收 JSON 或请求级 SSE。"""

import asyncio
import json
import os
import re
import socket
from collections.abc import AsyncIterator
from ipaddress import ip_address
from typing import Any

import httpx2
from dotenv import dotenv_values

from agent_studio.config import API_DIR, MCPHTTPServer, RuntimeSettings
from agent_studio.mcp.client import (
    MCPAuthorizationError,
    MCPClientUnavailableError,
    MCPError,
    MCPOutcomeUnknownError,
    current_tool_rpc,
)
from agent_studio.mcp.protocol import PROTOCOL_VERSION, build_request

MAX_BYTES = 1024 * 1024
INITIALIZE_VERSION = "2025-11-25"


# 本地密钥文件不加载进进程环境。仅允许精确绑定的端点按引用取值。
def _credential(ref: str, url: str) -> str:
    target = RuntimeSettings().mcp_credential_targets.get(ref)
    if target is not None and target != url:
        raise MCPAuthorizationError("MCP credential target mismatch")
    key = f"MCP_BEARER_{ref}"
    token = os.environ.get(key)
    if token is None and target == url:
        token = dotenv_values(API_DIR / ".env.mcp", encoding="utf-8-sig", interpolate=False).get(key)
    if not token or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise MCPAuthorizationError("Missing or invalid MCP credential")
    return token


# 只解析一次并直接连接已检查的 IP，Host 和 TLS 证书校验仍使用原域名。
async def resolve_endpoint(url: str, loopback_port: int | None) -> tuple[httpx2.URL, str]:
    if loopback_port is not None and url == f"http://127.0.0.1:{loopback_port}/mcp":
        return httpx2.URL(url), "127.0.0.1"
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/[a-zA-Z0-9._~/-]*", url):
        raise ValueError("MCP requires a fixed HTTPS endpoint")
    try:
        target = httpx2.URL(url)
    except httpx2.InvalidURL:
        raise ValueError("Invalid MCP endpoint") from None
    if not target.host or target.port == 0 or (target.port or 443) > 65535 or ".." in url:
        raise ValueError("Invalid MCP endpoint")
    addresses = await asyncio.get_running_loop().getaddrinfo(
        target.host, target.port or 443, type=socket.SOCK_STREAM,
    )
    ips = [ip_address(item[4][0]) for item in addresses]
    if not ips or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in ips):
        raise ValueError("Non-public MCP destination")
    return target.copy_with(host=str(ips[0])), target.host


# 拒绝压缩并在读取过程中累计字节，分块传输、心跳和进度通知共用同一上限。
async def _bounded_body(response: httpx2.Response) -> AsyncIterator[bytes]:
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise ValueError("Unexpected MCP response encoding")
    size = 0
    async for chunk in response.aiter_raw():
        size += len(chunk)
        if size > MAX_BYTES:
            raise ValueError("MCP response too large")
        yield chunk


# SSE 中间通知不等于工具完成，必须等到同一个 ID 的最终响应。
async def _read_reply(response: httpx2.Response) -> Any:
    content_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type == "application/json":
        return json.loads(b"".join([chunk async for chunk in _bounded_body(response)]))
    if content_type != "text/event-stream":
        raise ValueError("Unsupported MCP content type")
    stream = httpx2.Response(
        200, headers={"content-type": content_type}, request=response.request,
        content=_bounded_body(response),
    )
    async for event in httpx2.EventSource(stream, max_event_size=MAX_BYTES):
        if not event.data:
            continue
        message = event.json()
        if (isinstance(message, dict) and message.get("jsonrpc") == "2.0"
                and "id" not in message and str(message.get("method", "")).startswith("notifications/")):
            continue
        return message
    raise ConnectionError("MCP stream ended before the result")


def _result(reply: Any, rpc_id: int) -> dict[str, Any]:
    if (not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0"
            or type(reply.get("id")) is not int or reply["id"] != rpc_id
            or ("result" in reply) == ("error" in reply)):
        raise ValueError("Invalid MCP response")
    error = reply.get("error")
    if isinstance(error, dict) and type(error.get("code")) is int:
        raise MCPError(error["code"], "MCP protocol request failed")
    if not isinstance(reply.get("result"), dict):
        raise ValueError("Invalid MCP result")
    return reply["result"]


class HTTPTransport:
    def __init__(self, config: MCPHTTPServer, loopback_port: int | None):
        self.config = config
        self.loopback_port = loopback_port
        self.protocol_version = PROTOCOL_VERSION
        self._next_id = 1
        self._pool = httpx2.AsyncClient(
            trust_env=False, follow_redirects=False,
            timeout=httpx2.Timeout(30, connect=5, pool=5),
            limits=httpx2.Limits(max_connections=8, max_keepalive_connections=4),
        )

    async def connect(self) -> None:
        self._url, self._host = await resolve_endpoint(self.config.url, self.loopback_port)
        self.protocol_version = PROTOCOL_VERSION

    async def close(self) -> None:
        await self._pool.aclose()

    # 连通前拒绝缺失凭据。每个请求重新取值，禁止把用户请求头转发给工具。
    async def post(
        self, method: str, params: dict[str, Any], *, headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        token = None
        outgoing = {
            "Host": httpx2.URL(self.config.url).netloc.decode("ascii"),
            "Accept": "application/json, text/event-stream",
            "Accept-Encoding": "identity",
        }
        if self.config.credential_ref:
            token = _credential(self.config.credential_ref, self.config.url)
            outgoing["Authorization"] = f"Bearer {token}"

        rpc_id = self._next_id
        self._next_id += 1
        sent = False

        # 连接失败不算工具已执行。开始写请求体后失去响应，执行结果就有歧义。
        async def trace(event: str, info: dict[str, Any]) -> None:
            nonlocal sent
            if method == "tools/call" and event.endswith(".send_request_body.started"):
                sent = True
                current_tool_rpc.set(rpc_id)

        # initialize 在请求体中协商版本。完成握手后才带版本头，通知不带请求 ID。
        notification = method == "notifications/initialized"
        if method != "initialize":
            outgoing["MCP-Protocol-Version"] = self.protocol_version
        if self.protocol_version == PROTOCOL_VERSION:
            outgoing["Mcp-Method"] = method
            outgoing.update(headers or {})
            payload = build_request(rpc_id, method, params)
            if method == "tools/call":
                payload["params"]["_meta"]["progressToken"] = rpc_id
        else:
            payload = {"jsonrpc": "2.0", "method": method, "params": params}
            if not notification:
                payload["id"] = rpc_id
        request = self._pool.build_request(
            "POST", self._url, headers=outgoing, json=payload,
            extensions={"sni_hostname": self._host, "trace": trace},
        )
        request.headers.pop("cookie", None)
        try:
            response = await self._pool.send(request, stream=True)
            try:
                if response.status_code in (401, 403):
                    raise MCPAuthorizationError("MCP access denied")
                if response.is_redirect:
                    raise MCPClientUnavailableError("MCP redirects are disabled")
                if response.status_code >= 500:
                    raise ConnectionError("MCP upstream unavailable")
                if notification:
                    if response.status_code != 202:
                        raise ValueError("MCP notification not accepted")
                    return {}
                if method == "initialize" and "mcp-session-id" in response.headers:
                    raise MCPClientUnavailableError("Stateful MCP HTTP sessions are unsupported")
                reply = await _read_reply(response)
                if token and token in json.dumps(reply, ensure_ascii=False):
                    raise ValueError("MCP credential echoed by peer")
                result = _result(reply, rpc_id)
                if not response.is_success:
                    raise ValueError("Invalid MCP status")
                return result
            finally:
                await response.aclose()
        except (httpx2.HTTPError, OSError, ValueError, RecursionError) as exc:
            if sent:
                detail = "请求超时" if isinstance(exc, httpx2.TimeoutException) else "未收到有效响应"
                raise MCPOutcomeUnknownError(f"MCP {detail}，执行结果未知，请先核实对端状态") from None
            if isinstance(exc, httpx2.TimeoutException):
                raise TimeoutError from None
            raise MCPClientUnavailableError("MCP request failed") from None
