"""CAD MCP 服务装配、会话状态和旧版导入兼容入口。"""

import sys
from typing import Any

from cad_mcp.config import load_settings
from cad_mcp.core.runtime import setup_logging
from cad_mcp.core.semantics import DIRECT_BACKEND
from cad_mcp.service import gateway, registry, runtime
from cad_mcp.service.registry import mcp
from cad_mcp.tools import blocks, document, drawing, dwt, editing, engineering, layout, styles


_backend_mode = runtime._detect_mode
_MODULES = (runtime, registry, gateway, document, drawing, styles, editing, blocks, engineering, layout, dwt)


# 保留 vars(server) 和原有导入路径，兼容模型审计与手工脚本。
for module in _MODULES:
    globals().update({name: item for name, item in vars(module).items()
                      if name.startswith("cad_") or name.endswith(("Input", "Params"))})


def __getattr__(name: str) -> Any:
    """兼容此前从 server 导入的工具、输入模型和辅助函数。"""
    if name == "AcadBackend":
        from cad_mcp.drawing.autocad import AcadBackend

        return AcadBackend
    for module in _MODULES:
        if name in vars(module):
            return vars(module)[name]
    raise AttributeError(name)


def _get_backend() -> Any:
    """事务中使用已加锁的原始对象，其余调用使用当前会话后端。"""
    return DIRECT_BACKEND.get() or _backend


if __name__ == "__main__":
    # 工具运行时统一从规范模块读取会话，避免直接运行模块时初始化两次。
    sys.modules["cad_mcp.server"] = sys.modules[__name__]

# Windows 控制台默认 GBK，强制 UTF-8 保证 stdio JSON-RPC 与中文不乱码
for stream in (sys.stdout, sys.stderr):
    try:
        if stream.encoding and stream.encoding.lower() not in ("utf-8", "utf8"):
            stream.reconfigure(encoding="utf-8")
    except (AttributeError, OSError, ValueError) as exc:
        print(f"保留原有控制台编码，无法切换为 UTF-8：{exc}", file=sys.stderr)

_SETTINGS = load_settings()
_LOGGER = setup_logging(log_dir=_SETTINGS.log_dir)
DRAWINGS_DIR = _SETTINGS.drawings_dir
_backend = runtime._create_backend(_SETTINGS.mode)
gateway._configure_tool_exposure()
_FULL_TOOL_REGISTRY = gateway._FULL_TOOL_REGISTRY


def main() -> None:
    """Run the CAD MCP server over stdio."""
    from cad_mcp.core.isolation import install_isolated_execution

    supervisor = install_isolated_execution(mcp, _FULL_TOOL_REGISTRY, mode=_SETTINGS.mode, semantic_policy=_SETTINGS.semantic_policy)
    try:
        mcp.run()
    finally:
        supervisor.close()


if __name__ == "__main__":
    main()
