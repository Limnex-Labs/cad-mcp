"""基础图元、文字与标注。"""

from pydantic import ConfigDict, Field, model_validator
from typing import List, Literal, Optional, Tuple
from cad_mcp.core.geometry import (
    MAX_TABLE_COLUMNS,
    MAX_TABLE_ROWS,
    validate_diameter_dimension,
    validate_hatch_parameters,
    validate_table_data,
)
from cad_mcp.drawing.document import LAYER_DIM, LAYER_FILL, LAYER_TEXT, LAYER_WALL
from cad_mcp.drawing.hatch_regions import validate_handles
from cad_mcp.drawing.native_inputs import (
    FilletInput as NativeFilletInput,
    validate_request as validate_extend_request,
)
from cad_mcp.service.registry import SemanticToolInput, ToolInput, _tool
from cad_mcp.service.runtime import _backend_mode, _fail, _get_backend, _ok


class FilletInput(SemanticToolInput, NativeFilletInput):
    """Native request with server-owned semantic binding."""


# ================= 工具：绘图 =================

class DrawMLineInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    points: List[Tuple[float, float]] = Field(
        ..., description="MLINE 顶点列表 [[x1,y1],[x2,y2],...]；只绘制开放多线",
        min_length=2, max_length=500)
    style_name: Optional[str] = Field(
        default=None, description="已有多线样式名；留空继承当前 CMLSTYLE，不会自动创建样式")
    scale: Optional[float] = Field(
        default=None, description="多线比例；留空继承当前 CMLSCALE", gt=0)
    justification: Optional[Literal["top", "zero", "bottom"]] = Field(
        default=None, description="对正方式；留空继承当前 CMLJUST")
    layer: Optional[str] = Field(default=None, description="图层名；留空使用当前图层")


@_tool(
    name="cad_draw_mline",
    annotations={
        "title": "绘制多线 MLINE",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_mline(params: DrawMLineInput) -> str:
    """绘制原生开放 MLINE，可指定已有样式、比例和对正方式。

    该工具只提供多线能力，不推断墙体厚度，也不负责闭合。需要水密闭合轮廓时，
    应使用 LINE/ARC/多段线组成边界，再调用 cad_join_polyline(close=true) 与 cad_offset。

    Args:
        params (DrawMLineInput): 顶点列表及可选多线属性。

    Returns:
        str: JSON，含 MLINE 句柄和实际样式、比例、对正方式。
    """
    try:
        r = _get_backend().draw_mline(
            params.points, params.style_name, params.scale,
            params.justification, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class TrimInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    subject_handle: str = Field(
        ...,
        description="被修剪图元的句柄（LINE 或 LWPOLYLINE），先用 cad_list_entities 获取",
        min_length=1,
    )
    cutting_handles: List[str] = Field(
        ...,
        description="剪切边界图元的句柄列表（LINE 或 LWPOLYLINE），与图元交叉处将被作为剪断点",
        min_length=1,
        max_length=100,
    )
    pick_x: float = Field(..., description="保留侧参考点 X（毫米）：在要保留的一侧任选一点")
    pick_y: float = Field(..., description="保留侧参考点 Y（毫米）：在要保留的一侧任选一点")


@_tool(
    name="cad_trim",
    annotations={
        "title": "修剪图元",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_trim(params: TrimInput) -> str:
    """修剪图元（TRIM）：在离拾取点最近的切割交点处，把被修剪图元截断，保留拾取点一侧。

    被修剪图元与切割边界均支持 LINE / LWPOLYLINE。先 cad_list_entities 拿句柄再调用。
    例：把一条超出边界的管线，在边界线处截短并保留池内部分。

    Args:
        params (TrimInput): 被修剪句柄、切割边界句柄列表、保留侧拾取点。

    Returns:
        str: JSON，含修剪后的图元类型、句柄、剪断点坐标。
    """
    try:
        r = _get_backend().trim(params.subject_handle, params.cutting_handles,
                                params.pick_x, params.pick_y)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


@_tool(
    name="cad_fillet",
    annotations={
        "title": "原生圆角",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_fillet(params: FilletInput) -> str:
    """在当前 AutoCAD 模型空间执行原生 FILLET，默认只预检。

    pair 使用两个十进制句柄和对应的 WCS 三维拾取位置，支持直线、圆弧、圆和
    轻量多段线；同一多段线可拾取不同线段。polyline 对整条轻量多段线圆角。
    radius=0 用于直线/多段线尖角。trim 控制修剪，dry_run=false 才执行。
    预览不预测几何结果；正式执行回读实际变化及半径，不自动保存。
    """
    try:
        backend = _get_backend()
        if _backend_mode(backend) != "acad":
            raise ValueError("请先切换到 acad 模式并打开目标图纸")
        return _ok({"ok": True, **backend.fillet(**params.model_dump(exclude={"semantic"}))})
    except Exception as e:
        return _fail(e)


class ExtendInput(ToolInput):
    subject_handle: str = Field(..., description="目标实体的十进制句柄：LINE、ARC 或开放 LWPOLYLINE", min_length=1, max_length=40)
    boundary_handles: List[str] = Field(..., description="延伸边界的十进制句柄：LINE、ARC、CIRCLE 或 LWPOLYLINE", min_length=1, max_length=100)
    endpoint: Literal["start", "end"] = Field(..., description="延伸起点 start 或终点 end")
    extend_edges: bool = Field(default=False, strict=True, description="是否允许延伸到边界的假想延长线")
    dry_run: bool = Field(default=True, strict=True, description="默认仅预检，不执行原生命令，也不预测交点")

    @model_validator(mode="after")
    def valid_selection(self):
        self.subject_handle, self.boundary_handles = validate_extend_request(
            self.subject_handle, self.boundary_handles, self.endpoint, self.extend_edges, self.dry_run)
        return self


@_tool(
    name="cad_extend",
    annotations={
        "title": "原生延伸图元",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_extend(params: ExtendInput) -> str:
    """调用 AutoCAD 原生 EXTEND，将指定一端延伸至指定边界。

    目标与边界须在模型空间同一 XY 平面；不投影。先查询十进制句柄，
    指定 endpoint=start/end。dry_run 默认只预检，不保证存在交点。
    正式执行后回读几何、核对边界和另一端；失败时报告撤销状态，不自动保存。
    """
    try:
        backend = _get_backend()
        operation = getattr(backend, "extend_entity", None)
        if operation is None:
            raise NotImplementedError("当前后端没有原生命令接口")
        return _ok({"ok": True, **operation(
            params.subject_handle, params.boundary_handles, params.endpoint,
            extend_edges=params.extend_edges, dry_run=params.dry_run)})
    except Exception as e:
        return _fail(e)


class DrawRectangleInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    x1: float = Field(..., description="第一个对角点 X（毫米）")
    y1: float = Field(..., description="第一个对角点 Y（毫米）")
    x2: float = Field(..., description="第二个对角点 X（毫米）")
    y2: float = Field(..., description="第二个对角点 Y（毫米）")
    layer: Optional[str] = Field(default=LAYER_WALL, description="图层名，默认 WALL")


@_tool(
    name="cad_draw_rectangle",
    annotations={
        "title": "画矩形",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_rectangle(params: DrawRectangleInput) -> str:
    """画矩形（两个对角点），可用于房间、家具等轮廓。

    Args:
        params (DrawRectangleInput): 两个对角点坐标与图层。

    Returns:
        str: JSON，含图元句柄。
    """
    try:
        r = _get_backend().draw_rectangle(params.x1, params.y1, params.x2, params.y2, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawCircleInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    cx: float = Field(..., description="圆心 X（毫米）")
    cy: float = Field(..., description="圆心 Y（毫米）")
    radius: float = Field(..., description="半径（毫米）", gt=0, le=10000)
    layer: Optional[str] = Field(default=LAYER_WALL, description="图层名，默认 WALL")


@_tool(
    name="cad_draw_circle",
    annotations={
        "title": "画圆",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_circle(params: DrawCircleInput) -> str:
    """画圆（圆心 + 半径），可用于柱、圆桌等。

    Args:
        params (DrawCircleInput): 圆心坐标与半径。

    Returns:
        str: JSON，含图元句柄。
    """
    try:
        r = _get_backend().draw_circle(params.cx, params.cy, params.radius, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawLineInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    x1: float = Field(..., description="直线起点 X（毫米）")
    y1: float = Field(..., description="直线起点 Y（毫米）")
    x2: float = Field(..., description="直线终点 X（毫米）")
    y2: float = Field(..., description="直线终点 Y（毫米）")
    layer: Optional[str] = Field(default=None, description="图层名，留空用当前活动图层")


@_tool(
    name="cad_draw_line",
    annotations={
        "title": "画直线",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_line(params: DrawLineInput) -> str:
    """画一条直线（两点）。用于斜壁、水面线、辅助线等任意线段，比画墙更灵活。

    Args:
        params (DrawLineInput): 起终点坐标与图层。

    Returns:
        str: JSON，含图元句柄。
    """
    try:
        r = _get_backend().draw_line(params.x1, params.y1, params.x2, params.y2, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawArcInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    cx: float = Field(..., description="圆心 X（毫米）")
    cy: float = Field(..., description="圆心 Y（毫米）")
    radius: float = Field(..., description="半径（毫米）", gt=0, le=10000)
    start_angle: float = Field(..., description="起始角（度，X 正轴起逆时针）", ge=-360, le=360)
    end_angle: float = Field(..., description="终止角（度）", ge=-360, le=360)
    layer: Optional[str] = Field(default=None, description="图层名，留空用当前活动图层")


@_tool(
    name="cad_draw_arc",
    annotations={
        "title": "画圆弧",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_arc(params: DrawArcInput) -> str:
    """画一段圆弧（圆心 + 半径 + 起止角，角度单位为度）。

    Args:
        params (DrawArcInput): 圆心、半径、起止角。

    Returns:
        str: JSON，含图元句柄。
    """
    try:
        r = _get_backend().draw_arc(params.cx, params.cy, params.radius,
                                    params.start_angle, params.end_angle, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawPolylineInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    points: List[Tuple[float, float]] = Field(
        ...,
        description="多段线顶点列表，如 [[0,0],[1000,0],[1000,1000]]，至少 2 个点",
        min_length=2,
        max_length=10_000,
    )
    close: bool = Field(default=False, description="是否闭合（首尾相连），默认否")
    layer: Optional[str] = Field(default=None, description="图层名，留空用当前活动图层")


@_tool(
    name="cad_draw_polyline",
    annotations={
        "title": "画多段线",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_polyline(params: DrawPolylineInput) -> str:
    """画多段线：依次连接多个顶点，可选闭合。用于斜壁轮廓、不规则边界等。

    Args:
        params (DrawPolylineInput): 顶点列表、是否闭合、图层。

    Returns:
        str: JSON，含图元句柄。
    """
    try:
        pts = [tuple(p) for p in params.points]
        r = _get_backend().draw_polyline(pts, params.close, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawHatchInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    boundary_handle: Optional[str] = Field(
        default=None,
        description="单个已有闭合边界的十进制句柄；与 boundary_handles 二选一，不接受顶点列表",
        min_length=1,
        max_length=40,
        pattern=r"^[0-9]+$",
    )
    boundary_handles: Optional[List[str]] = Field(
        default=None, min_length=1, max_length=64,
        description="组合区域的已有图元句柄，支持二维直线、圆弧、圆和含圆弧多段线；与 boundary_handle 二选一",
    )
    seed_point: Optional[Tuple[float, float]] = Field(
        default=None, description="组合模式必填的 WCS XY 区域内定位点（毫米）；只选择封闭区域，不作为边界顶点",
    )
    pattern: str = Field(default="ANSI31", description="预定义填充图案名，如 ANSI31、ANSI32、AR-CONC；SOLID 为实心", min_length=1, max_length=255)
    scale: float = Field(default=1.0, description="图案比例，越小越密；SOLID 必须为 1", gt=0, le=1000)
    angle: float = Field(default=0.0, description="图案旋转角度（度）；SOLID 必须为 0", ge=-360, le=360)
    layer: str = Field(default=LAYER_FILL, description="填充图层，默认 FILL", min_length=1, max_length=255)
    associative: bool = Field(default=False, description="是否关联已有边界；边界始终保留")
    dry_run: bool = Field(default=True, description="默认 true 只预览；确认范围和图案后使用 false 实际写入")

    @model_validator(mode="after")
    def validate_pattern_parameters(self) -> "DrawHatchInput":
        self.pattern, self.scale, self.angle = validate_hatch_parameters(self.pattern, self.scale, self.angle)
        if (self.boundary_handle is None) == (self.boundary_handles is None):
            raise ValueError("boundary_handle 与 boundary_handles 必须且只能提供一个")
        if self.boundary_handles is not None:
            validate_handles(self.boundary_handles, self.seed_point, self.associative)
        elif self.seed_point is not None:
            raise ValueError("seed_point 仅用于 boundary_handles 组合边界模式")
        return self


@_tool(
    name="cad_draw_hatch",
    annotations={
        "title": "按已有闭合边界创建图案填充",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_hatch(params: DrawHatchInput) -> str:
    """按已有图元构成的闭合区域创建原生 HATCH，设置图案、比例和角度。

    boundary_handle 接受单个闭合图元；boundary_handles + seed_point 选择
    多条直线、圆弧、圆及二维多段线共同围成的区域，独立内圈自动留空。
    组合模式保留真实圆弧，不补断口，拒绝自交、重叠、悬挂和不共面的边界。
    组合模式当前要求 associative=false，所有用户图元保留，辅助边界自动清理。
    首先 dry_run=true 预览实际边界、面积和内孔，再改 false 创建并回读验证。
    AutoCAD 预览无法确认图案在本机是否可用，此项在正式创建时验证。
    """
    try:
        r = _get_backend().draw_hatch(
            boundary_handle=params.boundary_handle,
            boundary_handles=params.boundary_handles,
            seed_point=params.seed_point,
            pattern=params.pattern,
            scale=params.scale,
            angle=params.angle,
            layer=params.layer,
            associative=params.associative,
            dry_run=params.dry_run,
        )
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class FillClosedBoundarySolidInput(SemanticToolInput):
    boundary_handle: Optional[str] = Field(
        description="已有闭合边界句柄；与 points 必须且只能提供一个",
        min_length=1,
        max_length=40,
    )
    points: Optional[List[Tuple[float, float]]] = Field(
        description="显式闭合多边形顶点；与 boundary_handle 必须且只能提供一个",
        min_length=3,
        max_length=1_000,
    )
    layer: str = Field(min_length=1, max_length=255, description="目标图层名称；允许 null 时沿用当前图层或工具规定的默认图层")
    associative: bool = Field(description="是否关联边界，必须显式指定")
    keep_boundary: bool = Field(description="是否保留边界，必须显式指定")
    dry_run: bool = Field(description="必须先用 true 预览；false 才实际写入")

    @model_validator(mode="after")
    def validate_boundary_source(self) -> "FillClosedBoundarySolidInput":
        if (self.boundary_handle is None) == (self.points is None):
            raise ValueError("boundary_handle 与 points 必须且只能提供一个")
        if self.boundary_handle is not None and not self.keep_boundary:
            raise ValueError("使用已有边界时必须 keep_boundary=true，工具不会删除用户边界")
        if self.associative and not self.keep_boundary:
            raise ValueError("关联填充必须 keep_boundary=true")
        return self


@_tool(
    name="cad_fill_closed_boundary_solid",
    annotations={
        "title": "封闭边界实心填充并回读验证",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_fill_closed_boundary_solid(params: FillClosedBoundarySolidInput) -> str:
    """创建 SOLID HATCH，并回读图案、边界、关联性、面积和包围盒。"""
    try:
        return _ok({"ok": True, **_get_backend().fill_closed_boundary_solid(
            boundary_handle=params.boundary_handle,
            points=params.points,
            layer=params.layer,
            associative=params.associative,
            keep_boundary=params.keep_boundary,
            dry_run=params.dry_run,
        )})
    except Exception as e:
        return _fail(e)


class DrawTextInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(..., description="文字内容（如房间名）", min_length=1, max_length=200)
    x: float = Field(..., description="文字插入点 X（毫米）")
    y: float = Field(..., description="文字插入点 Y（毫米）")
    height: Optional[float] = Field(default=None, description="字高（毫米）；留空继承当前文字样式/当前文字高度，不按图形范围自动计算", gt=0, le=1000000)
    rotation: float = Field(default=0, description="文字旋转角（度），默认 0", ge=-360, le=360)
    layer: Optional[str] = Field(default=LAYER_TEXT, description="图层名，默认 TEXT")


@_tool(
    name="cad_draw_text",
    annotations={
        "title": "写文字标注",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_text(params: DrawTextInput) -> str:
    """在图纸上写文字（房间名、说明等）。

    Args:
        params (DrawTextInput): 文字内容、插入点、字高。

    Returns:
        str: JSON，含图元句柄。
    """
    try:
        r = _get_backend().draw_text(params.text, params.x, params.y, params.height,
                                     params.rotation, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawDimensionInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    p1x: float = Field(..., description="被标注第一点 X")
    p1y: float = Field(..., description="被标注第一点 Y")
    p2x: float = Field(..., description="被标注第二点 X")
    p2y: float = Field(..., description="被标注第二点 Y")
    offset: float = Field(default=500, description="标注线离被标注点的距离（毫米），默认 500", gt=0, le=100000)
    direction: Literal["horizontal", "vertical", "aligned"] = Field(
        default="horizontal", description="标注方向：'horizontal' 水平（标注线在下方）；'vertical' 垂直（标注线在右侧）；'aligned' 对齐（标注线平行于两点连线，测量直线距离）")
    layer: Optional[str] = Field(default=LAYER_DIM, description="图层名，默认 DIM")


@_tool(
    name="cad_draw_dimension",
    annotations={
        "title": "尺寸标注",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_dimension(params: DrawDimensionInput) -> str:
    """兼容性尺寸标注：由 offset 推算尺寸线位置，旧流程可继续使用。
    direction='horizontal' 测水平距离（标注线在下方 offset）；'vertical' 测垂直距离（标注线在右侧 offset）。

    Args:
        params (DrawDimensionInput): 被标注两点、标注线偏移、方向、图层。

    Returns:
        str: JSON，含标注值。
    """
    try:
        r = _get_backend().draw_dimension(params.p1x, params.p1y, params.p2x, params.p2y,
                                          params.offset, params.direction, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawDimensionAtInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    p1x: float = Field(..., description="被标注第一点 X")
    p1y: float = Field(..., description="被标注第一点 Y")
    p2x: float = Field(..., description="被标注第二点 X")
    p2y: float = Field(..., description="被标注第二点 Y")
    line_x: float = Field(..., description="尺寸线通过点 X；由 Agent 按工程规范明确给出")
    line_y: float = Field(..., description="尺寸线通过点 Y；由 Agent 按工程规范明确给出")
    direction: Literal["horizontal", "vertical", "aligned"] = Field(
        default="horizontal", description="尺寸方向；工具不会自行改变方向")
    layer: Optional[str] = Field(default=LAYER_DIM, description="图层名，默认 DIM")


@_tool(
    name="cad_draw_dimension_at",
    annotations={
        "title": "按指定位置画尺寸",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_dimension_at(params: DrawDimensionAtInput) -> str:
    """按调用方明确给出的尺寸线位置绘制尺寸，MCP 不参与位置与方向决策。"""
    try:
        r = _get_backend().draw_dimension_at(
            params.p1x, params.p1y, params.p2x, params.p2y,
            params.line_x, params.line_y, params.direction, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawAngularDimensionInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    vertex_x: float = Field(..., description="角顶点 X（两条线交点）")
    vertex_y: float = Field(..., description="角顶点 Y（两条线交点）")
    p1x: float = Field(..., description="第一条线上一点 X（非顶点）")
    p1y: float = Field(..., description="第一条线上一点 Y（非顶点）")
    p2x: float = Field(..., description="第二条线上一点 X（非顶点）")
    p2y: float = Field(..., description="第二条线上一点 Y（非顶点）")
    loc_x: float = Field(..., description="标注文字/弧位置 X（大致放在夹角内）")
    loc_y: float = Field(..., description="标注文字/弧位置 Y（大致放在夹角内）")
    layer: Optional[str] = Field(default=LAYER_DIM, description="图层名，默认 DIM")


@_tool(
    name="cad_draw_angular_dimension",
    annotations={
        "title": "角度标注",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_angular_dimension(params: DrawAngularDimensionInput) -> str:
    """画角度标注：测量两条线（角顶点 vertex 分别到 p1、p2）的夹角。用于斜线、管道拐角等。

    Args:
        params (DrawAngularDimensionInput): 角顶点、两线上各一点、标注位置。

    Returns:
        str: JSON，含标注句柄。
    """
    try:
        r = _get_backend().draw_angular_dimension(
            params.vertex_x, params.vertex_y, params.p1x, params.p1y,
            params.p2x, params.p2y, params.loc_x, params.loc_y, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawRadiusDimensionInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    cx: float = Field(..., description="圆心 X")
    cy: float = Field(..., description="圆心 Y")
    edge_x: float = Field(..., description="圆上一点 X（标注引线方向）")
    edge_y: float = Field(..., description="圆上一点 Y（标注引线方向）")
    layer: Optional[str] = Field(default=LAYER_DIM, description="图层名，默认 DIM")


@_tool(
    name="cad_draw_radius_dimension",
    annotations={
        "title": "半径标注",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_radius_dimension(params: DrawRadiusDimensionInput) -> str:
    """画半径标注：测量圆心到圆上一点的距离（如圆形水池、弯管），自动标注 R 值。

    Args:
        params (DrawRadiusDimensionInput): 圆心与圆上一点。

    Returns:
        str: JSON，含标注句柄与半径值。
    """
    try:
        r = _get_backend().draw_radius_dimension(
            params.cx, params.cy, params.edge_x, params.edge_y, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawDiameterDimensionInput(SemanticToolInput):
    cx: float = Field(..., description="圆心 X")
    cy: float = Field(..., description="圆心 Y")
    edge_x: float = Field(..., description="圆上一点 X，确定直径标注方向")
    edge_y: float = Field(..., description="圆上一点 Y，确定直径标注方向")
    layer: str = Field(default=LAYER_DIM, description="图层名，默认 DIM", min_length=1)
    text_x: Optional[float] = Field(default=None, description="可选文字位置 X，须与 text_y 同时提供")
    text_y: Optional[float] = Field(default=None, description="可选文字位置 Y，须与 text_x 同时提供")

    @model_validator(mode="after")
    def validate_geometry(self):
        validate_diameter_dimension(
            self.cx, self.cy, self.edge_x, self.edge_y, self.text_x, self.text_y)
        return self


@_tool(
    name="cad_draw_diameter_dimension",
    annotations={
        "title": "圆形直径标注",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_diameter_dimension(params: DrawDiameterDimensionInput) -> str:
    """创建原生圆形直径尺寸，自动显示直径符号并继承当前标注样式。

    使用圆心和圆上一点确定几何直径，可同时给出 text_x/text_y 指定文字位置。
    支持 DXF 和 AutoCAD；返回的 diameter 为模型几何值，显示单位由标注样式控制。
    本工具按坐标创建标注，不与已有圆实体建立自动更新关联。
    """
    try:
        r = _get_backend().draw_diameter_dimension(
            params.cx, params.cy, params.edge_x, params.edge_y, params.layer,
            text_x=params.text_x, text_y=params.text_y)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawTableInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    origin_x: float = Field(..., description="表格左上角 X（毫米）")
    origin_y: float = Field(..., description="表格左上角 Y（毫米），表格向上排列")
    col_widths: List[float] = Field(..., description="各列宽度（毫米），如 [30, 120, 80, 60, 40]，列数 = 元素个数", min_length=1, max_length=MAX_TABLE_COLUMNS)
    row_height: float = Field(..., description="行高（毫米），表头与数据行同高", gt=5, le=500)
    headers: List[str] = Field(..., description="表头（列标题），数量须与 col_widths 一致", min_length=1, max_length=MAX_TABLE_COLUMNS)
    rows: List[List[str]] = Field(..., description="数据行：每行是一个字符串数组，每行元素数量须与 col_widths 一致。如设备材料表 [['1','离心泵','IS100-65','2台','']]", min_length=1, max_length=MAX_TABLE_ROWS)
    title: Optional[str] = Field(default="", description="表题（画在表格上方居中），如 '设备材料表'", max_length=60)
    layer: Optional[str] = Field(default="TABLE", description="图层名，默认 TABLE")

    @model_validator(mode="after")
    def validate_shape_and_content(self):
        validate_table_data(self.col_widths, self.headers, self.rows)
        return self


@_tool(
    name="cad_draw_table",
    annotations={
        "title": "画表格",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_table(params: DrawTableInput) -> str:
    """画通用表格：表头 + 数据行，文字自动居中、自动适配列宽。可画设备材料表、管道表、图例表等。

    例：画设备材料表 → headers=['序号','名称','规格','数量','备注'], rows=[['1','离心泵','IS100-65','2','']]。

    Args:
        params (DrawTableInput): 表格位置、列宽、行高、表头与数据行。

    Returns:
        str: JSON，含表格尺寸。
    """
    try:
        rows = [list(r) for r in params.rows]
        r = _get_backend().draw_table(
            params.origin_x, params.origin_y, list(params.col_widths),
            params.row_height, list(params.headers), rows,
            params.title, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)
