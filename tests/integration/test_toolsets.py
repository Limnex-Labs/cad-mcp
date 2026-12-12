"""用真实 stdio 验证工具预设、工作进程和 CLI 覆盖关系。"""

import asyncio
import json
import os
from pathlib import Path
import sys

import ezdxf
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import pytest

from cad_mcp import cli
from cad_mcp.toolsets import PRESETS, select_tools


@pytest.mark.parametrize("preset,required", [
    ("basic", "cad_draw_line"),
    ("engineering", "cad_apply_environment_drawing"),
    ("layout", "cad_publish_layout_pdf"),
    ("review", "cad_check_drawing"),
])
def test_preset_stdio(tmp_path: Path, preset: str, required: str) -> None:
    source = tmp_path / "sample.dxf"
    ezdxf.new("R2010").saveas(source)
    before = source.read_bytes()
    env = dict(os.environ, CAD_MODE="dxf", CAD_DRAWINGS_DIR=str(tmp_path),
               CAD_LOG_DIR=str(tmp_path / "logs"), CAD_CONFIG_FILE=str(tmp_path / "absent.json"),
               CAD_SEMANTIC_POLICY="strict", CAD_MCP_TOOLSET=preset,
               PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
    args = ["-B", "-m", "cad_mcp"]
    if preset in {"review", "basic"}:
        env["CAD_MCP_TOOLSET"] = "webcodex"
        args.extend(["--toolset", preset])
    params = StdioServerParameters(command=sys.executable, args=args, env=env)

    async def verify() -> None:
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = {t.name: t for t in (await session.list_tools()).tools}
                assert tools.keys() == PRESETS[preset]
                assert required in tools and "cad_gateway_call" not in tools

                async def call(name: str, **kwargs: object) -> dict:
                    response = await session.call_tool(name, {"params": kwargs})
                    assert not response.isError
                    return json.loads(response.content[0].text)

                assert (await call("cad_health"))["tool_count"] == len(tools)
                assert (await call("cad_open_drawing", filename=source.name))["ok"]
                assert (await call("cad_query_entities"))["modelspace_count"] == 0
                status = await call("cad_health")
                assert status["tool_count"] == len(tools) and status["document_open"]
                if preset == "review":
                    exceptions = {"cad_health", "cad_open_drawing", "cad_switch_mode", "cad_activate_drawing"}
                    assert {n for n, t in tools.items() if not t.annotations.readOnlyHint} == exceptions
                    rejected = await session.call_tool("cad_save_drawing", {"params": {}})
                    assert rejected.isError
                else:
                    assert {"cad_register_semantic_object", "cad_save_drawing", "cad_preview_region"} <= tools.keys()
                    assert status["semantic_policy"] == "strict"

    asyncio.run(verify())
    assert source.read_bytes() == before


def test_invalid_toolsets_fail_closed() -> None:
    assert cli.main(["--toolset", "typo"]) == 2
    with pytest.raises(ValueError, match="缺少工具"):
        select_tools("review", {"cad_health"})
    with pytest.raises(ValueError, match="CAD_MCP_TOOLSET"):
        select_tools("typo", {})
