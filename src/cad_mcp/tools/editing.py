"""图元查询、编辑、阵列和检查。"""

from pydantic import ConfigDict, Field, model_validator
from typing import Any, Dict, List, Optional
from cad_mcp.core.geometry import validate_bulk_creation
from cad_mcp.core.semantics import semantic_read_backend, semantic_report
from cad_mcp.drawing.entity_properties import EntityPropertyPatch
from cad_mcp.drawing.native_inputs import ChamferRequest
from cad_mcp.service.registry import SemanticToolInput, ToolInput, _tool, mcp
from cad_mcp.service.runtime import _fail, _get_backend, _ok, _settings


# ================= 工具：查询 / 修改 =================

class GetGeometryExtentsInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)


@_tool(
    name="cad_get_geometry_extents",
    annotations={
        "title": "读取图形总范围",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_get_geometry_extents(params: GetGeometryExtentsInput) -> str:
    """读取完成后图形的总包围盒；只提供数据，不替 Agent 选择比例。"""
    try:
        return _ok({"ok": True, **_get_backend().get_geometry_extents()})
    except Exception as e:
        return _fail(e)


class EvaluateViewportFitInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    paper_width: float = Field(..., description="图纸总宽度（毫米）", gt=0, le=100000)
    paper_height: float = Field(..., description="图纸总高度（毫米）", gt=0, le=100000)
    margin_left: float = Field(default=0, description="左侧不可用宽度（毫米）", ge=0)
    margin_right: float = Field(default=0, description="右侧不可用宽度（毫米）", ge=0)
    margin_top: float = Field(default=0, description="上侧不可用高度（毫米）", ge=0)
    margin_bottom: float = Field(default=0, description="下侧不可用高度（毫米）", ge=0)
    scale_denominator: Optional[float] = Field(
        default=None, description="待校核的比例分母，如 200 表示 1:200；留空只返回最小所需分母", gt=0)
    model_mm_per_unit: float = Field(default=1.0, gt=0, le=1e9,
        description="一个模型坐标单位对应多少毫米，米制模型传1000")


@_tool(
    name="cad_evaluate_viewport_fit",
    annotations={
        "title": "校核图形能否放入图幅",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_evaluate_viewport_fit(params: EvaluateViewportFitInput) -> str:
    """按图形范围和可用图幅做确定性计算；不推荐、不选择标准比例。"""
    try:
        ext = _get_backend().get_geometry_extents()
        if ext.get("empty"):
            return _ok({"ok": True, "empty": True})
        usable_w = params.paper_width - params.margin_left - params.margin_right
        usable_h = params.paper_height - params.margin_top - params.margin_bottom
        if usable_w <= 0 or usable_h <= 0:
            raise ValueError("扣除边距后图幅可用宽度和高度必须大于 0")
        model_w = float(ext["width"])*params.model_mm_per_unit
        model_h = float(ext["height"])*params.model_mm_per_unit
        required = max(model_w / usable_w, model_h / usable_h)
        result: Dict[str, Any] = {
            "ok": True,
            "geometry": ext,
            "usable_paper": {"width": usable_w, "height": usable_h},
            "minimum_scale_denominator": required,
        }
        if params.scale_denominator is not None:
            drawn_w = model_w / params.scale_denominator
            drawn_h = model_h / params.scale_denominator
            result["evaluation"] = {
                "scale_denominator": params.scale_denominator,
                "fits": drawn_w <= usable_w and drawn_h <= usable_h,
                "paper_size_used": {"width": drawn_w, "height": drawn_h},
                "remaining": {"width": usable_w - drawn_w, "height": usable_h - drawn_h},
            }
        return _ok(result)
    except Exception as e:
        return _fail(e)


class QueryEntitiesInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    layer: Optional[str] = Field(default=None, description="图层过滤；留空不过滤", max_length=40)
    entity_type: Optional[str] = Field(default=None, description="实体类型过滤，如 LINE/CIRCLE/AcDbLine", max_length=40)
    offset: int = Field(default=0, description="从模型空间索引开始扫描", ge=0)
    limit: int = Field(default=50, description="可选，默认 50，范围 1–100；继续分页必须使用返回的 next_offset", ge=1, le=100)
    include_bounds: bool = Field(default=False, description="是否读取每个实体包围盒；会增加 COM 调用")


@_tool(
    name="cad_query_entities",
    annotations={
        "title": "分页查询结构化实体",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_query_entities(params: QueryEntitiesInput) -> str:
    """分页查询实体，返回 next_offset；避免一次列出整张大图。"""
    try:
        result = _get_backend().query_entities(
            params.layer, params.entity_type, params.offset,
            params.limit, params.include_bounds)
        return _ok({"ok": True, **result})
    except Exception as e:
        return _fail(e)


class RegenInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)


@_tool(
    name="cad_regen",
    annotations={
        "title": "重生成图形显示",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_regen(params: RegenInput) -> str:
    """显式重生成显示，通常在线型或样式设置后使用。"""
    try:
        return _ok({"ok": True, **_get_backend().regen()})
    except Exception as e:
        return _fail(e)


class HealthInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    reconnect: bool = Field(default=False, description="acad 模式下是否主动尝试建立/恢复连接")


@_tool(
    name="cad_health",
    annotations={
        "title": "检查 CAD 连接状态",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_health(params: HealthInput) -> str:
    """检查连接和空闲状态；reconnect=True 时允许恢复连接。"""
    try:
        status = _get_backend().health(params.reconnect)
        return _ok({
            "ok": True,
            "tool_count": len(mcp._tool_manager.list_tools()),
            "semantic_policy": _settings().semantic_policy,
            **status,
        })
    except Exception as e:
        return _fail(e)


class ListEntitiesInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    layer: Optional[str] = Field(default=None, description="仅列出该图层（留空列出全部）", max_length=40)
    offset: int = Field(default=0, ge=0, description="匹配结果起始位置")
    limit: int = Field(default=100, ge=1, le=500, description="单次最多返回数量")


@_tool(
    name="cad_list_entities",
    annotations={
        "title": "列出图纸图元",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_list_entities(params: ListEntitiesInput) -> str:
    """分页列出当前图纸图元，含句柄、类型、图层。句柄用于后续移动/删除。

    Args:
        params (ListEntitiesInput): 可选图层过滤。

    Returns:
        str: 每行一个图元。
    """
    try:
        return _get_backend().list_entities(params.layer, params.offset, params.limit)
    except Exception as e:
        return _fail(e)


class ExplodeInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handle: str = Field(..., description="要分解的复合图元句柄", min_length=1, max_length=40)


@_tool(
    name="cad_explode",
    annotations={
        "title": "分解复合图元",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_explode(params: ExplodeInput) -> str:
    """分解复合图元并删除源图元，返回所有新图元的类型和句柄。

    acad 模式优先调用图元的直接 COM Explode；由于 AutoCAD 的 MLINE 没有该 COM
    方法，MLINE 会受控发送一次 EXPLODE 命令，并等待、核验命令完成。
    """
    try:
        return _ok({"ok": True, **_get_backend().explode(params.handle)})
    except Exception as e:
        return _fail(e)


class JoinPolylineInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handles: List[str] = Field(
        ..., description="待合并的 LINE / ARC / LWPOLYLINE / 2D POLYLINE 句柄",
        min_length=1, max_length=100)
    close: bool = Field(default=False, description="是否要求首尾闭合；true 时会设置真正的 Closed 标志")
    tolerance: float = Field(
        default=1e-6, description="端点连接容差（毫米）；超过容差不强行连接", gt=0, le=100000)
    layer: Optional[str] = Field(
        default=None, description="结果图层；留空继承首个源图元图层")


@_tool(
    name="cad_join_polyline",
    annotations={
        "title": "合并为多段线",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_join_polyline(params: JoinPolylineInput) -> str:
    """按端点自动排序并合并为 LWPOLYLINE，成功后删除源图元。

    支持直线、圆弧、轻量/二维多段线；会保留 ARC 和多段线圆弧段的 bulge。
    遇到分叉、断点或无法唯一排序时明确失败，不猜测连接方式。
    """
    try:
        return _ok({"ok": True, **_get_backend().join_polyline(
            params.handles, params.close, params.tolerance, params.layer)})
    except Exception as e:
        return _fail(e)


class GetEntityPropertiesInput(ToolInput):
    handle: str = Field(..., pattern=r"^[0-9]{1,40}$", description="模型空间实体的十进制句柄")


@_tool(
    name="cad_get_entity_properties",
    annotations={"title": "读取已有实体属性", "readOnlyHint": True,
                 "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
)
def cad_get_entity_properties(params: GetEntityPropertiesInput) -> str:
    """按十进制句柄读取实体属性和 editable_properties 白名单；不修改图纸。"""
    try:
        with semantic_read_backend(_get_backend()) as backend:
            return _ok({"ok": True, **backend.get_entity_properties(params.handle),
                        "semantic": semantic_report(backend, params.handle)["entities"][0]})
    except Exception as e:
        return _fail(e)


class EditEntityPropertiesInput(GetEntityPropertiesInput):
    properties: EntityPropertyPatch = Field(..., description="仅包含要修改的属性，禁止 null 和未知字段")
    dry_run: bool = Field(default=True, strict=True, description="默认只预览；false 正式修改并回读，不自动保存")


@_tool(
    name="cad_edit_entity_properties",
    annotations={"title": "编辑已有实体属性", "readOnlyHint": False,
                 "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
)
def cad_edit_entity_properties(params: EditEntityPropertiesInput) -> str:
    """编辑模型空间实体。支持外观、文字、直线、圆，以及 ARC/LWPOLYLINE/INSERT/HATCH/ELLIPSE/POINT。

    新增几何属性仅用 XY，保留原标高和 Z 比例。块内容按 block_attributes 标签或
    block_texts 路径修改，固定文字克隆定义后仅重绑定选中实例，保留同名其他块。

    先以 dry_run=true 检查 changes，再用相同 properties 和 dry_run=false 应用。
    图层和线型必须已存在；拒绝锁定图层及不适用字段。失败回滚，不自动保存。
    """
    try:
        return _ok({"ok": True, **_get_backend().edit_entity_properties(
            params.handle, params.properties.model_dump(exclude_unset=True), dry_run=params.dry_run)})
    except Exception as e:
        return _fail(e)


class DeleteEntityInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handle: str = Field(..., description="要删除图元的句柄（从 cad_list_entities 获取）", min_length=1, max_length=40)


@_tool(
    name="cad_delete_entity",
    annotations={
        "title": "删除图元",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_delete_entity(params: DeleteEntityInput) -> str:
    """删除指定句柄的图元；属于破坏性写入，须先确认对象，不自动保存。

    Args:
        params (DeleteEntityInput): 图元句柄。

    Returns:
        str: JSON。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().delete_entity(params.handle)})
    except Exception as e:
        return _fail(e)


class MoveEntityInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handle: str = Field(..., description="要移动图元的句柄", min_length=1, max_length=40)
    dx: float = Field(..., description="X 方向位移（毫米），正右负左")
    dy: float = Field(..., description="Y 方向位移（毫米），正上负下")


@_tool(
    name="cad_move_entity",
    annotations={
        "title": "移动图元",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_move_entity(params: MoveEntityInput) -> str:
    """按句柄移动图元到新位置。

    Args:
        params (MoveEntityInput): 句柄与位移量。

    Returns:
        str: JSON。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().move_entity(params.handle, params.dx, params.dy)})
    except Exception as e:
        return _fail(e)


class CopyEntityInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handle: str = Field(..., description="要复制的图元句柄（从 cad_list_entities 获取）", min_length=1, max_length=40)
    dx: float = Field(..., description="副本 X 方向偏移（毫米），正右负左")
    dy: float = Field(..., description="副本 Y 方向偏移（毫米），正上负下")


@_tool(
    name="cad_copy_entity",
    annotations={
        "title": "复制图元",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_copy_entity(params: CopyEntityInput) -> str:
    """复制图元并偏移 (dx, dy)，原图元保留。返回新副本句柄（可用于继续移动/旋转等）。

    Args:
        params (CopyEntityInput): 句柄与副本偏移量。

    Returns:
        str: JSON，含新副本句柄。
    """
    try:
        r = _get_backend().copy_entity(params.handle, params.dx, params.dy)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class RotateEntityInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handle: str = Field(..., description="要旋转的图元句柄", min_length=1, max_length=40)
    base_x: float = Field(..., description="旋转基点 X（毫米）")
    base_y: float = Field(..., description="旋转基点 Y（毫米）")
    angle: float = Field(..., description="旋转角度（度，逆时针为正），如 90 顺时针用 -90", ge=-360, le=360)


@_tool(
    name="cad_rotate_entity",
    annotations={
        "title": "旋转图元",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_rotate_entity(params: RotateEntityInput) -> str:
    """按句柄旋转图元：绕基点 (base_x, base_y) 逆时针旋转 angle 度。

    常用于把设备、管道方向改到位（如水泵换个朝向）。

    Args:
        params (RotateEntityInput): 句柄、基点与角度。

    Returns:
        str: JSON。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().rotate_entity(
            params.handle, params.base_x, params.base_y, params.angle)})
    except Exception as e:
        return _fail(e)


class MirrorEntityInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handle: str = Field(..., description="要镜像的图元句柄", min_length=1, max_length=40)
    x1: float = Field(..., description="镜像线第一点 X")
    y1: float = Field(..., description="镜像线第一点 Y")
    x2: float = Field(..., description="镜像线第二点 X")
    y2: float = Field(..., description="镜像线第二点 Y")


@_tool(
    name="cad_mirror_entity",
    annotations={
        "title": "镜像图元",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_mirror_entity(params: MirrorEntityInput) -> str:
    """按句柄镜像图元：关于直线 (x1,y1)-(x2,y2) 对称翻转。

    常用于画对称构筑物（镜像后左右两边完全一致）。

    Args:
        params (MirrorEntityInput): 句柄与镜像线两点。

    Returns:
        str: JSON。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().mirror_entity(
            params.handle, params.x1, params.y1, params.x2, params.y2)})
    except Exception as e:
        return _fail(e)


# ================= 工具：批量布置、检查、出图 =================

class ArrayRectInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handles: List[str] = Field(..., description="要阵列的图元句柄列表；acad 模式对每个原件调用一次原生阵列", min_length=1, max_length=100)
    rows: int = Field(..., description="行数（Y 方向），至少 1", ge=1, le=200)
    cols: int = Field(..., description="列数（X 方向），至少 1", ge=1, le=200)
    row_spacing: float = Field(..., description="行间距（毫米），原件保留在第一行，副本向上逐行偏移", gt=0, le=100000)
    col_spacing: float = Field(..., description="列间距（毫米），原件保留在第一列，副本向右逐列偏移", gt=0, le=100000)

    @model_validator(mode="after")
    def validate_total_creation(self):
        if self.rows == 1 and self.cols == 1:
            raise ValueError("1 行 1 列没有阵列意义，请至少 2 行或 2 列")
        validate_bulk_creation(len(self.handles), self.rows * self.cols - 1, "矩形阵列")
        return self


@_tool(
    name="cad_array_rect",
    annotations={
        "title": "矩形阵列",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_array_rect(params: ArrayRectInput) -> str:
    """矩形阵列：把选中的图元按 rows 行 × cols 列等距复制，原件保留在左下角第一个位置。

    例如"在泵房布 2 排 3 列共 6 台泵"：先画好一台泵（或打包成块），再把它的句柄传进来，
    rows=2, cols=3, 填好行列间距即可。

    Args:
        params (ArrayRectInput): 句柄列表、行列数与间距。

    Returns:
        str: JSON，含新增副本数。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().array_rect(
            params.handles, params.rows, params.cols,
            params.row_spacing, params.col_spacing)})
    except Exception as e:
        return _fail(e)


class ArrayPolarInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handles: List[str] = Field(..., description="要阵列的图元句柄列表；acad 模式使用原生环形阵列", min_length=1, max_length=100)
    cx: float = Field(..., description="阵列圆心 X（毫米）")
    cy: float = Field(..., description="阵列圆心 Y（毫米）")
    count: int = Field(..., description="总数量（含原件），至少 2", ge=2, le=200)
    total_angle: float = Field(default=360, description="分布总角度（度）：360 整圈均布；部分角度如 90 则在该角内均布", gt=0, le=360)

    @model_validator(mode="after")
    def validate_total_creation(self):
        validate_bulk_creation(len(self.handles), self.count - 1, "环形阵列")
        return self


@_tool(
    name="cad_array_polar",
    annotations={
        "title": "环形阵列",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_array_polar(params: ArrayPolarInput) -> str:
    """环形阵列：把选中的图元绕圆心 (cx, cy) 均布复制，原件保留在第 0 个位置。

    例如"4 台泵绕池心均匀布置"：圆心填池心坐标，count=4，total_angle=360。

    Args:
        params (ArrayPolarInput): 句柄列表、圆心、数量与分布角度。

    Returns:
        str: JSON，含新增副本数。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().array_polar(
            params.handles, params.cx, params.cy, params.count, params.total_angle)})
    except Exception as e:
        return _fail(e)


class DrawCenterlineInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    x1: float = Field(..., description="构件包络矩形第一角点 X（毫米）")
    y1: float = Field(..., description="构件包络矩形第一角点 Y（毫米）")
    x2: float = Field(..., description="构件包络矩形第二角点 X（毫米）")
    y2: float = Field(..., description="构件包络矩形第二角点 Y（毫米）")
    layer: Optional[str] = Field(default="CENTER", description="中心线图层，默认 CENTER（自动设为红色点划线）")


@_tool(
    name="cad_draw_centerline",
    annotations={
        "title": "画对称中心线",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_centerline(params: DrawCenterlineInput) -> str:
    """给矩形范围画对称中心线：水平 + 垂直两条点划线（自动进 CENTER 图层、红色），两端各外伸 10%。

    给矩形（或圆的外接矩形）的两个对角点即可。画圆池、对称构筑物时用来标中心线。

    Args:
        params (DrawCenterlineInput): 包络矩形两角点。

    Returns:
        str: JSON，含两条线句柄。
    """
    try:
        r = _get_backend().draw_centerline(params.x1, params.y1, params.x2, params.y2, params.layer)
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class ChamferInput(SemanticToolInput, ChamferRequest):
    """Native CHAMFER request; nested models also forbid unknown fields."""


@_tool(
    name="cad_chamfer",
    annotations={"title": "CAD 原生倒角", "readOnlyHint": False,
                 "destructiveHint": True, "idempotentHint": False, "openWorldHint": False},
)
def cad_chamfer(params: ChamferInput) -> str:
    """AutoCAD 原生 CHAMFER：两侧距离或第一侧距离＋角度，可修剪/延伸或保留原线。

    targets 依次指定 pair（两条 LINE/RAY/XLINE，或同一二维多段线相邻直线段）和
    polyline（二维多段线全部可倒角顶点，跳过圆弧相邻顶点）。pair 的选择点使用
    WCS [x,y,z]，须在线上并位于要保留的一侧。distance 方式两侧均为零表示尖角。
    先用 dry_run=true 预览，再以 false 执行；批次失败整体撤销，成功后回读验证，
    不保存图纸。当前支持 WCS XY 平行平面，二维多段线法向为 +Z；最多 20 组。
    """
    try:
        return _ok({"ok": True, **_get_backend().chamfer(params.model_dump(exclude={"semantic"}))})
    except Exception as e:
        return _fail(e)


class OffsetInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handle: str = Field(..., description="要偏移的曲线句柄", min_length=1, max_length=40)
    distance: float = Field(
        ..., description="有符号偏移距离（毫米），不能为 0；闭合曲线正值向外、负值向内")


@_tool(
    name="cad_offset",
    annotations={
        "title": "曲线几何偏移",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_offset(params: OffsetInput) -> str:
    """对单个曲线做真正的几何 OFFSET，保留源图元并返回新图元句柄。

    acad 模式直接调用 AutoCAD 原生 Offset，支持 LINE、ARC、CIRCLE、ELLIPSE、
    POLYLINE、SPLINE、XLINE 等原生支持类型。dxf 模式支持常用直线、圆、圆弧和
    不含圆弧段的二维多段线；不支持的类型会明确报错。

    Args:
        params (OffsetInput): 曲线句柄和有符号偏移距离。

    Returns:
        str: JSON，含源图元信息及新图元句柄列表。
    """
    try:
        if abs(params.distance) <= 1e-12:
            raise ValueError("偏移距离不能为 0")
        return _ok({"ok": True, **_get_backend().offset(
            params.handle, params.distance)})
    except Exception as e:
        return _fail(e)


class CopyLinearInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    handles: List[str] = Field(..., description="要线性复制的图元句柄列表", min_length=1, max_length=100)
    dx: float = Field(..., description="每份副本的 X 位移（毫米），第 i 份偏移 dx*i")
    dy: float = Field(..., description="每份副本的 Y 位移（毫米），第 i 份偏移 dy*i")
    copies: int = Field(..., description="复制份数（不含原件）", ge=1, le=200)

    @model_validator(mode="after")
    def validate_total_creation(self):
        validate_bulk_creation(len(self.handles), self.copies, "线性复制")
        if self.dx == 0 and self.dy == 0:
            raise ValueError("位移 (dx, dy) 不能同时为 0")
        if self.dx != 0 and self.dy != 0 and len(self.handles) * self.copies > 200:
            raise ValueError("斜向复制最多允许 200 个副本操作；请先打包为图块或分次执行")
        return self


@_tool(
    name="cad_copy_linear",
    annotations={
        "title": "线性等距复制",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_copy_linear(params: CopyLinearInput) -> str:
    """按位移向量 (dx, dy) 等距复制多份；这是旧 cad_offset 的位移复制能力。"""
    try:
        if params.dx == 0 and params.dy == 0:
            raise ValueError("位移 (dx, dy) 不能同时为 0")
        if params.dx != 0 and params.dy != 0 and len(params.handles) * params.copies > 200:
            raise ValueError("斜向复制最多允许 200 个副本操作；请先打包为图块或分次执行")
        return _ok({"ok": True, "message": _get_backend().copy_linear(
            params.handles, params.dx, params.dy, params.copies)})
    except Exception as e:
        return _fail(e)


class CheckDrawingInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    tolerance: Optional[float] = Field(default=None, description="容差（毫米）：线端点距离小于此值判为断线/重合。留空自动按图纸范围算（对角线 0.1%）", gt=0, le=100000)


@_tool(
    name="cad_check_drawing",
    annotations={
        "title": "图面体检",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_check_drawing(params: CheckDrawingInput) -> str:
    """图面体检：扫描常见问题并列出清单。

    检查三项：①重叠图元（圆/线几乎完全重合）；②疑似断线（两条线的端点相距很近但没接上，
    常见于手工描图遗漏）；③空图层（定义了但没画东西的图层）。出图前跑一遍查漏。

    Args:
        params (CheckDrawingInput): 可选容差。

    Returns:
        str: 问题清单文本；无问题则显示通过。
    """
    try:
        return _get_backend().check_drawing(params.tolerance)
    except Exception as e:
        return _fail(e)
