"""工具发现、契约查询和网关转发。"""

import os
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult
from pydantic import Field, ValidationError
from typing import Any, Dict, Optional
from cad_mcp.service.registry import ToolInput, mcp
from cad_mcp.service.runtime import _fail, _ok


class GatewayListParams(ToolInput):
    query: Optional[str] = Field(
        default=None,
        max_length=128,
        description="Optional case-insensitive substring used to filter tool names and titles.",
    )


class GatewayDescribeParams(ToolInput):
    tool_name: str = Field(min_length=1, max_length=128, description="原始 CAD 工具的精确名称，不接受网关入口嵌套调用")


class GatewayCallParams(ToolInput):
    tool_name: str = Field(min_length=1, max_length=128, description="原始 CAD 工具的精确名称，不接受网关入口嵌套调用")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="原始工具的完整参数对象，通常为 {params:{...}}；以 describe 返回的 inputSchema 为准")


_TOOLSET_ENV = "CAD_MCP_TOOLSET"
_FULL_TOOL_REGISTRY: Dict[str, Any] = {}


def _tool_descriptor(tool) -> Dict[str, Any]:
    annotations = None
    if tool.annotations is not None:
        annotations = tool.annotations.model_dump(mode="json", exclude_none=True)
    return {
        "name": tool.name,
        "title": tool.title,
        "description": tool.description,
        "inputSchema": tool.parameters,
        "outputSchema": tool.output_schema,
        "annotations": annotations,
    }


async def _gateway_list(params: GatewayListParams) -> str:
    query = params.query.casefold() if params.query else None
    items = []
    for tool in _FULL_TOOL_REGISTRY.values():
        title = tool.title or ""
        if query and query not in tool.name.casefold() and query not in title.casefold():
            continue
        items.append(
            {
                "name": tool.name,
                "title": tool.title,
                "description": tool.description,
            }
        )
    return _ok({"ok": True, "count": len(items), "tools": items})


async def _gateway_describe(params: GatewayDescribeParams) -> str:
    tool = _FULL_TOOL_REGISTRY.get(params.tool_name)
    if tool is None:
        return _fail(ValueError(f"未知 CAD 工具: {params.tool_name}"))
    return _ok({"ok": True, "tool": _tool_descriptor(tool)})


async def _gateway_call(params: GatewayCallParams) -> CallToolResult | str:
    tool = _FULL_TOOL_REGISTRY.get(params.tool_name)
    if tool is None:
        return _fail(ValueError(f"未知 CAD 工具: {params.tool_name}"))
    try:
        result = await tool.run(params.arguments)
    except ToolError as exc:
        # FastMCP wraps validation failures; preserve their original type/fields.
        if isinstance(exc.__cause__, ValidationError):
            return _fail(exc.__cause__)
        return _fail(exc)
    except Exception as exc:
        return _fail(exc)
    if isinstance(result, (str, CallToolResult)):
        return result
    return _ok({"ok": True, "result": result})


def _configure_tool_exposure() -> None:
    """Keep the full tool surface by default; expose a compact gateway for WebCodex."""
    global _FULL_TOOL_REGISTRY

    _FULL_TOOL_REGISTRY = {
        tool.name: tool
        for tool in mcp._tool_manager.list_tools()
    }
    requested = os.environ.get(_TOOLSET_ENV, "").strip().casefold()
    if requested in {"", "all"}:
        return
    if requested != "webcodex":
        raise ValueError(
            f"{_TOOLSET_ENV}={requested!r} 无效；可选值: all, webcodex"
        )

    for name in sorted(_FULL_TOOL_REGISTRY):
        mcp._tool_manager.remove_tool(name)

    mcp.add_tool(
        _gateway_list,
        name="cad_gateway_list",
        title="列出 CAD 工具",
        description="列出原始 CAD 工具目录，可按名称或标题过滤；调用前用 cad_gateway_describe 查看必填项、可选项和限制。网关工具本身应直接调用，不通过 cad_gateway_call 调用。",
        structured_output=False,
    )
    mcp.add_tool(
        _gateway_describe,
        name="cad_gateway_describe",
        title="查看 CAD 工具 Schema",
        description="返回原始工具的完整 inputSchema：required 必填字段、default 默认值、类型、minimum/maximum 范围及未知字段限制。先查看规范，再按原结构调用。",
        structured_output=False,
    )
    mcp.add_tool(
        _gateway_call,
        name="cad_gateway_call",
        title="调用 CAD 工具",
        description='按名称调用原始 CAD 工具。先用 cad_gateway_describe 查参数规范；arguments 必须包含原工具的 params，例如 {"tool_name":"cad_health","arguments":{"params":{"reconnect":false}}}，不能把 reconnect 等参数直接放在 arguments 顶层。',
        structured_output=False,
    )
