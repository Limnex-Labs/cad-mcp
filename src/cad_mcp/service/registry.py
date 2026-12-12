"""工具注册、输入基类和统一写入保护。"""

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional
from cad_mcp.core.semantics import SemanticBinding, protect_tool
from cad_mcp.core.write_safety import protect_writes
from cad_mcp.service.runtime import _get_backend, _settings


mcp = FastMCP("cad_mcp")


def _tool(*args, **kwargs):
    """Register the guarded implementation in both full and gateway toolsets."""
    def decorate(fn):
        guarded = protect_tool(
            fn, read_only=kwargs.get("annotations", {}).get("readOnlyHint") is True,
            settings=_settings, backend=_get_backend)
        if kwargs.get("annotations", {}).get("readOnlyHint") is not True:
            guarded = protect_writes(guarded, _get_backend)
        return mcp.tool(*args, **kwargs)(guarded)
    return decorate


class ToolInput(BaseModel):
    """所有 MCP 工具的严格输入基类。"""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )


class SemanticToolInput(ToolInput):
    semantic: Optional[SemanticBinding] = Field(
        default=None, description="严格模式必填：已登记对象的 project_id、object_id、role，可选 view_id；绘制与身份绑定同时完成")
