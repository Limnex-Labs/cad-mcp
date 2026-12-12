"""在干净解释器中验证 DXF 服务不依赖 Windows 自动化组件。"""

import os
from pathlib import Path
import subprocess
import sys


def test_dxf_without_com(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    env = dict(os.environ, PYTHONPATH=str(root / "src"), CAD_MODE="dxf",
               CAD_CONFIG_FILE=str(tmp_path / "absent.json"), CAD_MCP_TOOLSET="all",
               CAD_LOG_DIR=str(tmp_path / "logs"), CAD_DRAWINGS_DIR=str(tmp_path),
               CAD_SEMANTIC_POLICY="strict")
    script = """
import sys
import json

class NoCom:
    def find_spec(self, fullname, path=None, target=None):
        # Windows 版 MCP 自身需要 win32api 管理子进程，与 CAD COM 无关。
        forbidden = {"pythoncom", "win32com", "win32event"}
        if sys.platform != "win32":
            forbidden.update({"win32api", "pywintypes", "win32job", "win32con"})
        if fullname.split(".")[0] in forbidden:
            raise ModuleNotFoundError(fullname)

sys.meta_path.insert(0, NoCom())
from cad_mcp import server
assert len(server._FULL_TOOL_REGISTRY) == 116
assert json.loads(server.cad_health(server.HealthInput()))["mode"] == "dxf"
cad = server._get_backend()
cad.new_drawing("portable.dxf")
cad.draw_line(0, 0, 10, 5)
cad.close_drawing(save=True)
cad.open_drawing("portable.dxf")
assert cad.query_entities()["modelspace_count"] == 1
cad.close_drawing()
assert "cad_mcp.drawing.autocad" not in sys.modules
assert "win32com" not in sys.modules and "pythoncom" not in sys.modules
result = json.loads(server.cad_switch_mode(server.SwitchModeInput(mode="acad")))
assert result["error_detail"]["code"] == "UNSUPPORTED_MODE", result
assert server._get_backend() is cad
"""
    subprocess.run([sys.executable, "-B", "-c", script], env=env, cwd=tmp_path,
                   check=True, timeout=40)
