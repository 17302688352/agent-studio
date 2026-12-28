import asyncio
import json
import os
import sys
from contextlib import suppress
from contextvars import ContextVar
from typing import Any, Literal

from agent_studio.mcp.protocol import (
    PROTOCOL_VERSION,
    build_request,
    encode_message,
)


# 同一连接可以并发使用，只有发起调用的任务能看到自己发出的 RPC 序号。
current_tool_rpc: ContextVar[int | None] = ContextVar("current_tool_rpc", default=None)


class MCPError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


class MCPAuthorizationError(RuntimeError):
    """缺少服务端凭据或远端拒绝了当前身份。"""


class MCPOutcomeUnknownError(RuntimeError):
    """已发出调用，无法确认对端是否执行完成。"""


class MCPClientUnavailableError(RuntimeError):
    """进程未就绪或已关闭，不能继续发送请求。"""


class MCPClient:
    transport: Literal["stdio"] = "stdio"

    # 只允许服务端代码选择启动模块，远端工具参数不能指定命令。
    server_module = "agent_studio.mcp.server"

    def __init__(self) -> None:
        self._lifecycle_lock = asyncio.Lock()
        self._process: asyncio.subprocess.Process | None = None

        self._reader_task: asyncio.Task[None] | None = None
        self._close_task: asyncio.Task[None] | None = None

        self._pending: dict[
            int,
            asyncio.Future[dict[str, Any]],
        ] = {}

        self._next_id = 1
        self._closed = False

    @property
    def connected(self) -> bool:
        return not self._closed and self._process is not None and self._process.returncode is None

    # 创建进程期间也持有锁，防止重复启动或关闭时漏掉仍在创建的子进程。
    async def start(self) -> None:
        async with self._lifecycle_lock:
            if self._closed:
                raise RuntimeError("MCP client is closed")
            if self._process is not None:
                if self._process.returncode is not None:
                    raise ConnectionError("MCP server exited")
                return

            self._process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-u",
                "-m",
                self.server_module,
                # 内置工具只需系统环境，不向子进程传递模型、数据库或授权配置。
                env={
                    key: value for key, value in os.environ.items()
                    if not key.upper().startswith(("ARK_", "DB_", "POSTGRES_", "STUDIO_", "MCP_BEARER_"))
                },
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
            )
            self._reader_task = asyncio.create_task(
                self._read_loop(), name="mcp-stdout-reader"
            )

    # 先登记 Future 再写请求，超时或取消时只移除自己的等待项。
    async def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        if self._closed:
            raise MCPClientUnavailableError("MCP client is closed")

        process = self._process
        if process is None:
            raise MCPClientUnavailableError("MCP server process has not been started")
        if process.returncode is not None:
            raise MCPClientUnavailableError(
                f"MCP server process exited with code {process.returncode}"
            )
        if process.stdin is None or process.stdin.is_closing():
            raise MCPClientUnavailableError("MCP server stdin is not available")

        request_id = self._next_id
        self._next_id += 1

        loop = asyncio.get_running_loop()

        future = loop.create_future()

        self._pending[request_id] = future

        try:
            message = build_request(
                request_id,
                method,
                params,
            )

            async with asyncio.timeout(timeout):
                process.stdin.write(
                    encode_message(message)
                )

                if method == "tools/call":
                    current_tool_rpc.set(request_id)
                await process.stdin.drain()

                return await future
        finally:
            self._pending.pop(request_id, None)

    # 只有这个任务读取响应，按 ID 唤醒等待者，忽略超时和取消后的迟到响应。
    async def _read_loop(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return

        failure: Exception = ConnectionError("MCP Server disconnected")
        try:
            while True:
                line = await process.stdout.readline()
                if not line:
                    break

                response = json.loads(line.decode("utf-8"))
                if not isinstance(response, dict):
                    raise ValueError("MCP server response must be a JSON object")

                request_id = response.get("id")
                if type(request_id) is not int:
                    continue

                future = self._pending.get(request_id)
                if future is None or future.done():
                    continue

                has_result = "result" in response
                has_error = "error" in response
                if response.get("jsonrpc") != "2.0" or has_result == has_error:
                    raise ValueError("Invalid MCP JSON-RPC response")

                error = response.get("error")
                if has_error and (
                    not isinstance(error, dict)
                    or type(error.get("code")) is not int
                    or not isinstance(error.get("message"), str)
                ):
                    raise ValueError("Invalid MCP JSON-RPC error response")

                if has_result and not isinstance(response["result"], dict):
                    raise ValueError("Invalid MCP JSON-RPC result")

                self._pending.pop(request_id)
                if has_error:
                    future.set_exception(
                        MCPError(error["code"], error["message"])
                    )
                else:
                    future.set_result(response["result"])
        except Exception as exc:
            failure = exc
        finally:
            self._closed = True
            self._fail_pending(failure)

    # 连接失效时立即结束所有在途请求，避免它们各自等到超时。
    def _fail_pending(
        self,
        error: Exception,
    ) -> None:
        pending = tuple(self._pending.values())
        self._pending.clear()

        for future in pending:
            if not future.done():
                future.set_exception(error)

    # 多个调用方共享同一项回收任务，取消某个等待者不会中断清理。
    async def close(self) -> None:
        self._closed = True
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close_resources())
        await asyncio.shield(self._close_task)

    async def _close_resources(self) -> None:
        # close 已禁止新启动，等正在启动的进程完成登记后再接管资源。
        async with self._lifecycle_lock:
            process = self._process
            reader_task = self._reader_task
        stdout = process.stdout if process is not None else None

        async def drain_stdout() -> None:
            try:
                if reader_task is not None:
                    await asyncio.gather(reader_task, return_exceptions=True)
            finally:
                if stdout is not None:
                    with suppress(OSError):
                        while await stdout.read(65536):
                            pass

        async def wait_for_exit() -> None:
            if process is None:
                return
            if process.stdin is not None:
                process.stdin.close()
                with suppress(OSError):
                    await process.stdin.wait_closed()
            await process.wait()

        # 读任务提前结束时继续排空管道，防止子进程因输出缓冲区写满而无法退出。
        drain_task = asyncio.create_task(drain_stdout())
        try:
            try:
                await asyncio.wait_for(wait_for_exit(), timeout=3.0)
            except TimeoutError:
                if process is not None:
                    if process.returncode is None:
                        with suppress(ProcessLookupError):
                            process.kill()
                    await process.wait()
        finally:
            try:
                await drain_task
            finally:
                self._fail_pending(ConnectionError("MCP Server disconnected"))
                self._process = None
                self._reader_task = None

    # tools 允许是空对象，按类型判断能力，不能用布尔值判断。
    async def discover(self, *, timeout: float = 30.0) -> dict[str, Any]:
        result = await self.request("server/discover", timeout=timeout)
        versions = result.get("supportedVersions")
        capabilities = result.get("capabilities")
        if not isinstance(versions, list) or PROTOCOL_VERSION not in versions:
            raise ValueError("Incompatible MCP protocol version")
        if not isinstance(capabilities, dict) or not isinstance(
            capabilities.get("tools"), dict
        ):
            raise ValueError("MCP server does not advertise tools")
        return result

    async def list_tools(self, *, timeout: float = 30.0) -> list[dict[str, Any]]:
        result = await self.request("tools/list", timeout=timeout)
        tools = result.get("tools")
        if not isinstance(tools, list) or not all(isinstance(t, dict) for t in tools):
            raise ValueError("Invalid MCP tool list")
        return tools

    # 保留 isError 和结构化内容，让业务层区分执行失败与通信故障。
    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        if not name.strip():
            raise ValueError("Tool name must not be empty")
        return await self.request(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
            timeout=timeout,
        )
