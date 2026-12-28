import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid5


@dataclass(frozen=True)
class MCPTool:
    server_id: UUID
    remote_name: str
    model_name: str
    description: str
    input_schema: dict[str, Any]


# 授权绑定服务 ID 和原始工具名，服务改名不影响已有授权。
type MCPToolKey = tuple[UUID, str]


# 用原名生成稳定标识，只清洗和截断可读部分，整体最多 64 个 ASCII 字符。
def build_model_tool_name(
    server_id: UUID,
    remote_name: str,
) -> str:
    identifier = uuid5(server_id, remote_name).hex
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", remote_name)
    name_budget = 64 - len("mcp_") - len("_") - len(identifier)
    return f"mcp_{safe_name[:name_budget]}_{identifier}"


# 保留完整的 Schema 副本，防止刷新发现结果时改动本轮的嵌套定义。
def parse_mcp_tool(
    server_id: UUID,
    raw_tool: dict[str, Any],
) -> MCPTool:
    remote_name = raw_tool.get("name")
    if not isinstance(remote_name, str) or not remote_name.strip():
        raise ValueError("MCP tool name must be a non-empty string")

    description = raw_tool.get("description", "")
    if not isinstance(description, str):
        raise ValueError("MCP tool description must be a string")

    input_schema = raw_tool.get("inputSchema")
    if not isinstance(input_schema, dict):
        raise ValueError("MCP tool inputSchema must be an object")

    return MCPTool(
        server_id=server_id,
        remote_name=remote_name,
        model_name=build_model_tool_name(server_id, remote_name),
        description=description,
        input_schema=deepcopy(input_schema),
    )


# 先检查服务端重复声明，再按授权筛选。以模型别名反查服务与原始工具名。
def build_mcp_catalog(
    server_id: UUID,
    raw_tools: list[dict[str, Any]],
    allowed_tools: frozenset[MCPToolKey],
) -> dict[str, MCPTool]:
    catalog: dict[str, MCPTool] = {}
    seen: set[MCPToolKey] = set()

    for raw_tool in raw_tools:
        tool = parse_mcp_tool(server_id, raw_tool)
        key = (server_id, tool.remote_name)
        if key in seen:
            raise ValueError(
                f"Duplicate MCP tool {tool.remote_name!r} on server {server_id}"
            )
        seen.add(key)

        if key not in allowed_tools:
            continue

        if tool.model_name in catalog:
            raise ValueError(f"Duplicate MCP model tool name {tool.model_name!r}")
        catalog[tool.model_name] = tool

    return catalog
