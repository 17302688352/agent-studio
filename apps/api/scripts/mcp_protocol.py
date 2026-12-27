"""兼容旧探针的导入路径，协议实现统一由正式模块提供。"""

from agent_studio.mcp.protocol import PROTOCOL_VERSION, build_request, encode_message

__all__ = ["PROTOCOL_VERSION", "build_request", "encode_message"]
