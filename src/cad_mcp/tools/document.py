"""图纸会话、预览与生命周期。"""

from mcp.types import CallToolResult
from pydantic import ConfigDict, Field, model_validator
from typing import Literal, Optional
from cad_mcp.core.runtime import UnsupportedModeError
from cad_mcp.drawing.preview import preview_result, validate_region
from cad_mcp.service.registry import ToolInput, _tool
from cad_mcp.service.runtime import (
    _backend_has_open_drawing,
    _backend_mode,
    _create_backend,
    _fail,
    _get_backend,
    _ok,
    _raw_backend,
    _settings,
)


# ================= 工具：局部图像预览 =================

class PreviewRegionInput(ToolInput):
    x_min: float = Field(ge=-1e12, le=1e12, description="WCS XY 左下角 X，图纸单位")
    y_min: float = Field(ge=-1e12, le=1e12, description="WCS XY 左下角 Y，图纸单位")
    x_max: float = Field(ge=-1e12, le=1e12, description="WCS XY 右上角 X，须大于 x_min")
    y_max: float = Field(ge=-1e12, le=1e12, description="WCS XY 右上角 Y，须大于 y_min")
    width: int = Field(default=1200, ge=64, le=2048, description="PNG 宽度，像素")
    height: int = Field(default=800, ge=64, le=2048, description="PNG 高度，像素")
    background: Literal["white", "black"] = Field(default="white", description="预览背景颜色；white 为白底，black 为黑底")
    include_image: bool = Field(default=True, description="默认同时返回图片和绝对路径；客户端不支持图片时可设 false 仅返回路径")

    @model_validator(mode="after")
    def check_region(self):
        validate_region(**self.model_dump(exclude={"include_image"}))
        return self


@_tool(name="cad_preview_region", structured_output=False,
          annotations={"title": "局部图像预览", "readOnlyHint": False,
                       "destructiveHint": False, "idempotentHint": False,
                       "openWorldHint": False})
def cad_preview_region(params: PreviewRegionInput) -> CallToolResult | str:
    """按矩形范围预览当前图纸的模型空间，先保存 PNG，再返回图片与绝对路径。

    两种模式均以 ezdxf 渲染 WCS XY 俯视图，包含未保存修改。acad 临时导出 DXF，
    不保存原图纸，不缩放视图或修改打印设置。字体、代理对象、外部参照可能与
    AutoCAD 原生显示不同，外部栅格图片仅占位。范围按图纸单位指定，保持比例留边。
    PNG 存放在日志目录同级 images/YYYY-MM-DD/，每次使用唯一文件名。
    默认返回标准 MCP ImageContent 供支持看图的 agent 直接查看，文字含 image_path；
    include_image=false 可用于客户端拒绝图片时仅取路径。图片文件不会自动删除。
    """
    try:
        metadata = _get_backend().preview_region(
            log_dir=_settings().log_dir,
            **params.model_dump(exclude={"include_image"}))
        return preview_result(metadata, include_image=params.include_image)
    except Exception as exc:
        return _fail(exc)


# ================= 工具：图纸管理 =================

class NewDrawingInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    filename: str = Field(
        ...,
        description="图纸文件名，如 '客厅.dwg'；不写扩展名时按当前模式自动补全",
        min_length=1,
        max_length=120,
    )
    template_path: Optional[str] = Field(
        default=None,
        description=(
            "acad 模式可选的 .dwt 完整绝对路径；留空自动读取 AutoCAD 快速新建(QNEW)"
            "配置的默认模板。dxf 模式不支持 DWT 模板"
        ),
        max_length=500,
    )


@_tool(
    name="cad_new_drawing",
    annotations={
        "title": "新建图纸",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_new_drawing(params: NewDrawingInput) -> str:
    """新建图纸；acad 模式默认继承 AutoCAD 快速新建(QNEW)模板。

    输出格式由当前模式决定（用 cad_switch_mode 切换）：
      - dxf 模式：生成空白 .dxf 文件，不支持 .dwt 模板
      - acad 模式：template_path 显式指定时优先；留空读取 CAD 的 QNEW 默认模板

    Args:
        params (NewDrawingInput): filename 为图纸文件名；template_path 为可选 DWT 路径。

    Returns:
        str: JSON，含 path 及模式信息。DXF 首次新建会立即保存空白文件；
        acad 只创建未保存文档，path 为预定保存位置，须显式保存才落盘。
    """
    try:
        result = _get_backend().new_drawing(params.filename, params.template_path)
        if isinstance(result, dict):
            return _ok({"ok": True, **result})
        return _ok({"ok": True, "message": result})
    except Exception as e:
        return _fail(e)


class OpenDrawingInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    filename: str = Field(
        ...,
        description="现有图纸的文件名，或本机盘符绝对路径；DXF 模式仅接受 .dxf，acad 模式接受 .dwg/.dxf",
        min_length=1,
        max_length=4096,
    )


@_tool(
    name="cad_open_drawing",
    annotations={
        "title": "打开图纸",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_open_drawing(params: OpenDrawingInput) -> str:
    """按文件名或本机盘符绝对路径打开已有图纸，以便继续修改。

    Args:
        params (OpenDrawingInput): 包含 filename —— 文件名或现有图纸的本机绝对路径。

    Returns:
        str: JSON，含图元数量。
    """
    try:
        backend = _get_backend()
        message = backend.open_drawing(params.filename)
        return _ok({"ok": True, "message": message,
                    "drawing_id": getattr(_raw_backend(backend), "drawing_id", None)})
    except Exception as e:
        return _fail(e)


class SaveDrawingInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    pass


@_tool(
    name="cad_save_drawing",
    annotations={
        "title": "保存图纸",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_save_drawing(params: SaveDrawingInput) -> str:
    """保存当前图纸到磁盘。

    Args:
        params (SaveDrawingInput): 无参数。

    Returns:
        str: JSON，含保存路径。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().save()})
    except Exception as e:
        return _fail(e)


class GetDrawingInfoInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    pass


@_tool(
    name="cad_get_drawing_info",
    annotations={
        "title": "查看图纸信息",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_get_drawing_info(params: GetDrawingInfoInput) -> str:
    """查看当前图纸的信息：文件名、单位、图层列表、各类型图元数量。绘图前先调用以了解当前状态。

    Args:
        params (GetDrawingInfoInput): 无参数。

    Returns:
        str: 纯文本信息。
    """
    try:
        return _get_backend().get_info()
    except Exception as e:
        return _fail(e)


# ================= 工具：模式切换 =================

class SwitchModeInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    mode: Literal["dxf", "acad"] = Field(
        ...,
        description="目标模式：'dxf'=文件模式（无需 CAD，生成 .dxf 文件）；'acad'=直接操控本地 AutoCAD（生成原生 .dwg）",
    )


@_tool(
    name="cad_switch_mode",
    annotations={
        "title": "切换绘图模式",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_switch_mode(params: SwitchModeInput) -> str:
    """切换绘图模式：acad（默认，直接操控本地 AutoCAD 画原生 .dwg）或 dxf（生成 .dxf 文件，无需 CAD）。

    用户要求"直接在 CAD 里画"或"生成 DWG"时切到 acad 模式；要求快速出图纸文件时用 dxf 模式。
    切换后需重新 cad_new_drawing 或 cad_open_drawing 打开目标图纸。

    Args:
        params (SwitchModeInput): mode —— 'dxf' 或 'acad'。

    Returns:
        str: JSON，含当前模式。
    """
    from cad_mcp import server

    try:
        old = server._backend
        current_mode = _backend_mode(old)
        if current_mode == params.mode:
            return _ok({"ok": True, "mode": params.mode,
                        "message": f"当前已经是 {params.mode} 模式"})
        if _backend_has_open_drawing(old):
            raise RuntimeError(
                "当前仍有打开的图纸，禁止直接切换模式。请先调用 "
                "cad_close_drawing，并明确选择 save=true 保存或 save=false 放弃修改")
        # 切模式前释放旧 acad 后端占用的 AutoCAD 独占锁，避免残留
        if hasattr(old, "_release_autocad_lock"):
            try:
                old._release_autocad_lock()
            except Exception:
                pass
        server._backend = _create_backend(params.mode)
        return _ok({"ok": True, "mode": params.mode,
                    "message": "已切换到 acad 模式：接下来会直接操控本地 AutoCAD 画图，可生成原生 DWG" if params.mode == "acad"
                    else "已切换到 dxf 模式：生成 .dxf 文件，无需 AutoCAD"})
    except Exception as e:
        return _fail(e)


# ================= 工具：生命周期 =================

class ListDrawingsInput(ToolInput):
    pass


class ActivateDrawingInput(ToolInput):
    drawing_id: str = Field(min_length=1, max_length=120, description="cad_list_drawings 返回的 DXF 图纸 ID")


@_tool(name="cad_list_drawings", annotations={"title": "列出 DXF 会话图纸", "readOnlyHint": True,
       "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
def cad_list_drawings(params: ListDrawingsInput) -> str:
    """列出 DXF 内存会话，包括未保存内容的图纸 ID；不会保存图纸。"""
    try:
        backend = _get_backend()
        if _backend_mode(backend) != "dxf":
            raise UnsupportedModeError("会话图纸列表当前仅支持 DXF 模式")
        return _ok({"ok": True, "drawings": backend.list_drawings()})
    except Exception as exc:
        return _fail(exc)


@_tool(name="cad_activate_drawing", annotations={"title": "切换 DXF 会话图纸", "readOnlyHint": False,
       "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
def cad_activate_drawing(params: ActivateDrawingInput) -> str:
    """按图纸 ID 切换；每张图纸独立保留未保存内容及活动样式。后续工具操作该图纸。"""
    try:
        backend = _get_backend()
        if _backend_mode(backend) != "dxf":
            raise UnsupportedModeError("图纸 ID 切换当前仅支持 DXF 模式")
        return _ok({"ok": True, **backend.activate_drawing(params.drawing_id)})
    except Exception as exc:
        return _fail(exc)

class CloseDrawingInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    save: bool = Field(default=False, description="是否保存后关闭，默认 False（不保存直接关）")


@_tool(
    name="cad_close_drawing",
    annotations={
        "title": "关闭当前图纸",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_close_drawing(params: CloseDrawingInput) -> str:
    """关闭当前图纸；dxf 模式也会显式保存或放弃内存中的未保存修改。

    Args:
        params (CloseDrawingInput): save —— True 保存后关闭，False 不保存。

    Returns:
        str: JSON。
    """
    try:
        backend = _get_backend()
        if hasattr(backend, "close_drawing"):
            return _ok({"ok": True, "message": backend.close_drawing(params.save)})
        raise RuntimeError("当前后端不支持安全关闭图纸")
    except Exception as e:
        return _fail(e)


class QuitInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    pass


@_tool(
    name="cad_quit",
    annotations={
        "title": "退出 AutoCAD",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_quit(params: QuitInput) -> str:
    """退出 AutoCAD（acad 模式），释放进程与文件锁，避免锁住 DWG 打不开。dxf 模式无进程，无需退出。

    Args:
        params (QuitInput): 无参数。

    Returns:
        str: JSON。
    """
    try:
        backend = _get_backend()
        if hasattr(backend, "quit"):
            return _ok({"ok": True, "message": backend.quit()})
        return _ok({"ok": True, "message": "dxf 模式无需退出 AutoCAD（文件模式，无进程占用）"})
    except Exception as e:
        return _fail(e)
