"""图块与图框。"""

from pydantic import ConfigDict, Field, model_validator
from typing import Dict, List, Literal, Optional
from cad_mcp.service.registry import SemanticToolInput, ToolInput, _tool
from cad_mcp.service.runtime import _fail, _get_backend, _ok


# ================= 工具：图块与图框 =================

class MakeBlockInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., description="图块名（英文或拼音，如 PUMP1、TANK_A）", min_length=1, max_length=40)
    handles: List[str] = Field(..., description="要打包成块的图元句柄列表（从 cad_list_entities 获取）", min_length=1, max_length=10_000)
    base_x: float = Field(default=0, description="基点 X（图块的插入参考点，默认 0）")
    base_y: float = Field(default=0, description="基点 Y（图块的插入参考点，默认 0）")
    annotative: bool = Field(
        default=False,
        description="是否创建原生注释性块；仅 acad 模式支持，DXF 模式传 true 会拒绝且不写入",
    )


@_tool(
    name="cad_make_block",
    annotations={
        "title": "把图元打包成图块",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_make_block(params: MakeBlockInput) -> str:
    """把多个图元打包成一个图块（整体），之后可整体移动/旋转/复制。

    例如把泵 + 底座线打包成块 PUMP1，之后说"放 3 台泵"用 cad_insert_block 三次即可。

    Args:
        params (MakeBlockInput): 块名、句柄列表、基点、注释性开关。

    Returns:
        str: JSON。
    """
    try:
        result = _get_backend().make_block(
            params.name, params.handles, params.base_x, params.base_y,
            annotative=params.annotative)
        if isinstance(result, dict):
            return _ok({"ok": True, **result})
        return _ok({"ok": True, "message": result})
    except Exception as e:
        return _fail(e)


class BlockFieldBindingInput(ToolInput):
    attribute_tag: str = Field(min_length=1, max_length=255, description="块中真实存在的属性标签")
    source_type: Literal["object"] = Field(default="object", description="字段来源类别，按枚举选择对象属性、坐标或标高")
    source_handle: str = Field(min_length=1, max_length=40, description="关联来源实体的十进制句柄，须在当前图纸中存在")
    source_property: str = Field(min_length=1, max_length=80, description="来源对象的可关联属性名称，须能由 AutoCAD 字段读取")
    linear_scale_factor: float = Field(default=1.0, gt=0, le=1000000, description="字段显示值的长度换算因子；只改显示，不缩放几何")
    precision: int = Field(default=3, ge=0, le=8, description="显示小数位数，不代表工程计算精度")
    prefix: str = Field(default="", max_length=80, description="显示数值前的文字")
    suffix: str = Field(default="", max_length=80, description="显示数值后的文字")
    update_on_regen: bool = Field(default=True, description="是否要求字段在 AutoCAD REGEN 后更新，必须回读验证关联")


class InsertBlockInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., description="图块名（须先用 cad_make_block 创建）", min_length=1, max_length=40)
    x: float = Field(..., description="插入点 X（毫米）")
    y: float = Field(..., description="插入点 Y（毫米）")
    rotation: float = Field(default=0, description="旋转角（度），默认 0", ge=-360, le=360)
    scale: float = Field(default=1.0, description="缩放比例，默认 1", gt=0.01, le=1000)
    source_path: Optional[str] = Field(default=None, description="可选外部 DWG 块库完整绝对路径", max_length=2000)
    source_sha256: Optional[str] = Field(
        default=None, pattern=r"^[0-9a-fA-F]{64}$",
        description="使用 source_path 时必填；绑定已经检查过的块库 SHA-256")
    attributes: Dict[str, str] = Field(default_factory=dict, max_length=256, description="属性标签到值的映射")
    layer: Optional[str] = Field(default=None, description="块引用所在图层；留空使用当前层", max_length=255)
    x_scale: Optional[float] = Field(default=None, gt=0, le=1000, description="X 方向比例；null 时使用统一 scale")
    y_scale: Optional[float] = Field(default=None, gt=0, le=1000, description="Y 方向比例；null 时使用统一 scale")
    z_scale: Optional[float] = Field(default=None, gt=0, le=1000, description="Z 方向比例；null 时使用统一 scale")
    field_bindings: List[BlockFieldBindingInput] = Field(default_factory=list, max_length=256, description="块属性关联字段列表；字段关联仅 acad 支持，须核对来源句柄和属性")
    replace_existing: bool = Field(default=False, description="导入 source_path 时是否替换未被引用的同名定义")

    @model_validator(mode="after")
    def validate_external_source_evidence(self):
        if self.source_path and not self.source_sha256:
            raise ValueError("使用 source_path 导入块库时必须同时提供 source_sha256")
        if self.source_sha256 and not self.source_path:
            raise ValueError("提供 source_sha256 时必须同时提供 source_path")
        return self


@_tool(
    name="cad_insert_block",
    annotations={
        "title": "插入图块",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_insert_block(params: InsertBlockInput) -> str:
    """把已创建的图块插入到指定位置（可旋转/缩放）。重复调用可放置多个副本。

    Args:
        params (InsertBlockInput): 块名、插入点、旋转角、缩放。

    Returns:
        str: JSON，含块引用句柄。
    """
    try:
        r = _get_backend().insert_block(
            params.name, params.x, params.y, params.rotation, params.scale,
            source_path=params.source_path,
            source_sha256=params.source_sha256,
            attributes=params.attributes,
            layer=params.layer,
            x_scale=params.x_scale,
            y_scale=params.y_scale,
            z_scale=params.z_scale,
            field_bindings=[item.model_dump(mode="python") for item in params.field_bindings],
            replace_existing=params.replace_existing,
        )
        return _ok({"ok": True, **r})
    except Exception as e:
        return _fail(e)


class DrawTitleBlockInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    width: float = Field(default=420, description="图框宽度（毫米）。指定 size 时自动按标准幅面，无需填", gt=100, le=20000)
    height: float = Field(default=297, description="图框高度（毫米）。指定 size 时自动按标准幅面，无需填", gt=100, le=20000)
    size: Optional[Literal["A0", "A1", "A2", "A3", "A4"]] = Field(
        default=None,
        description="标准图纸幅面（横放），如 A3。指定后自动用该幅面尺寸（宽×高：A0 1189×841、A1 841×594、A2 594×420、A3 420×297、A4 297×210），不必再填 width/height")
    title: Optional[str] = Field(default="", description="图名", max_length=60)
    project: Optional[str] = Field(default="", description="工程名称", max_length=60)
    design: Optional[str] = Field(default="", description="设计人", max_length=20)
    check: Optional[str] = Field(default="", description="审核人", max_length=20)
    sheet_no: Optional[str] = Field(default="", description="图号", max_length=20)
    ratio: Optional[str] = Field(default="1:100", description="比例（如 1:50），填进标题栏比例栏", max_length=20)
    layer: Optional[str] = Field(default="TITLE", description="图框图层名，默认 TITLE")


@_tool(
    name="cad_draw_title_block",
    annotations={
        "title": "画工程图框+标题栏",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_draw_title_block(params: DrawTitleBlockInput) -> str:
    """画工程图框 + 标题栏：外框粗线、内框细线（左边 25mm 装订边），右下角标题栏填图名/工程/设计/审核/图号/比例。

    出图时先画好内容再调此工具加图框；画在图左下角 (0,0) 起。
    指定 size（A0-A4）用标准图纸幅面；ratio 填比例（如 1:50）。

    Args:
        params (DrawTitleBlockInput): 图框幅面（size 或 width/height）与标题栏字段。

    Returns:
        str: JSON。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().draw_title_block(
            params.width, params.height, params.title, params.project,
            params.design, params.check, params.sheet_no, params.ratio,
            params.size, params.layer)})
    except Exception as e:
        return _fail(e)
