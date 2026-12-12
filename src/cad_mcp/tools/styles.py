"""图层、标注与文字样式。"""

from pydantic import ConfigDict, Field
from typing import Literal, Optional
from cad_mcp.service.registry import ToolInput, _tool
from cad_mcp.service.runtime import _fail, _get_backend, _ok


# ================= 工具：图层 =================

class CreateLayerInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., description="图层名（建议大写英文，如 WATER）", min_length=1, max_length=40)
    color: int = Field(default=7, description="AutoCAD 索引色 1-255，默认 7（白/黑）", ge=1, le=255)
    linetype: str = Field(default="CONTINUOUS",
                          description="线型：CONTINUOUS 实线 / DASHED 虚线 / HIDDEN 隐藏线 / CENTER 点划线 / DOT 点线 / PHANTOM",
                          max_length=40)
    lineweight: int = Field(default=25, description="线宽（1/100mm）：25=0.25mm 细线，50=0.5mm 粗线", ge=0, le=211)
    plot: bool = Field(default=True, description="是否参与出图")
    description: str = Field(default="", description="图层说明", max_length=1024)
    locked: Optional[bool] = Field(default=None, description="是否锁定；留空保持后端默认")
    transparency: Optional[int] = Field(default=None, description="图层透明度百分比 0-90", ge=0, le=90)


@_tool(
    name="cad_create_layer",
    annotations={
        "title": "创建图层",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_create_layer(params: CreateLayerInput) -> str:
    """创建图层（可指定颜色、线型、线宽）；图层已存在则更新属性。

    工程图分线常用：轴线用 CENTER 点划线、隐藏线用 DASHED/HIDDEN 虚线、墙体轮廓用粗线（lineweight=50）。

    Args:
        params (CreateLayerInput): 图层名、颜色、线型、线宽。

    Returns:
        str: JSON。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().create_layer(
            params.name, params.color, params.linetype, params.lineweight,
            params.plot, params.description, params.locked, params.transparency)})
    except Exception as e:
        return _fail(e)


class SetLayerPropsInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., description="要修改的图层名", min_length=1, max_length=40)
    color: Optional[int] = Field(default=None, description="新颜色（AutoCAD 索引色 1-255），留空不改", ge=1, le=255)
    linetype: Optional[str] = Field(default=None, description="新线型（CONTINUOUS/DASHED/HIDDEN/CENTER/DOT/PHANTOM），留空不改",
                                    max_length=40)
    lineweight: Optional[int] = Field(default=None, description="新线宽（1/100mm），留空不改", ge=0, le=211)
    plot: Optional[bool] = Field(default=None, description="是否参与出图；留空不改")
    description: Optional[str] = Field(default=None, description="图层说明；留空不改", max_length=1024)
    locked: Optional[bool] = Field(default=None, description="是否锁定；留空不改")
    frozen: Optional[bool] = Field(default=None, description="是否冻结；留空不改")
    transparency: Optional[int] = Field(default=None, description="透明度百分比 0-90；留空不改", ge=0, le=90)


@_tool(
    name="cad_set_layer_props",
    annotations={
        "title": "修改图层属性",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_set_layer_props(params: SetLayerPropsInput) -> str:
    """修改已有图层的颜色/线型/线宽。未指定的属性保持不变。

    例如把某个图层改成浅色虚线：cad_set_layer_props(name='WATER', color=8, linetype='DASHED')。

    Args:
        params (SetLayerPropsInput): 图层名与要改的属性。

    Returns:
        str: JSON。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().set_layer_props(
            params.name, params.color, params.linetype, params.lineweight,
            params.plot, params.description, params.locked, params.frozen,
            params.transparency)})
    except Exception as e:
        return _fail(e)


class SetActiveLayerInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., description="要切换到的图层名（不存在则自动创建）", min_length=1, max_length=40)


@_tool(
    name="cad_set_active_layer",
    annotations={
        "title": "切换当前图层",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_set_active_layer(params: SetActiveLayerInput) -> str:
    """切换当前活动图层，之后绘制的图元都放入该图层。

    Args:
        params (SetActiveLayerInput): 目标图层名。

    Returns:
        str: JSON。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().set_active_layer(params.name)})
    except Exception as e:
        return _fail(e)


class CreateOrUpdateTextStyleInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., description="文字样式名称", min_length=1, max_length=40)
    model_height: float = Field(
        ...,
        description="模型空间文字样式高度；0 表示可变字高并保留当前 TEXTSIZE",
        ge=0,
        le=1000000,
    )
    font_file: str = Field(default="gbenor.shx", description="字体文件", min_length=1, max_length=120)
    big_font_file: str = Field(default="gbcbig.shx", description="中文大字体文件", max_length=120)
    width_factor: float = Field(default=1.0, description="字宽系数", gt=0, le=10)
    set_current: bool = Field(default=True, description="是否设为当前文字样式")


@_tool(
    name="cad_create_or_update_textstyle",
    annotations={
        "title": "创建或更新文字样式",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_create_or_update_textstyle(params: CreateOrUpdateTextStyleInput) -> str:
    """创建文字样式；支持固定字高及 model_height=0 的可变字高。"""
    try:
        result = _get_backend().create_or_update_textstyle(
            params.name, params.model_height, params.font_file,
            params.big_font_file, params.width_factor, params.set_current)
        return _ok({"ok": True, **result})
    except Exception as e:
        return _fail(e)


class CreateOrUpdateDimStyleInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., description="尺寸样式名称", min_length=1, max_length=40)
    overall_scale: float = Field(..., description="DIMSTYLE 全局比例 DIMSCALE，由 Agent 决定", gt=0, le=1000000)
    text_height: float = Field(default=3.5, description="图纸字高 DIMTXT（毫米）", gt=0, le=1000)
    arrow_size: float = Field(default=2.5, description="图纸箭头大小 DIMASZ（毫米）", gt=0, le=1000)
    oblique_stroke_size: float = Field(
        default=0.0,
        description="斜短线大小 DIMTSZ（图纸毫米）；0 使用箭头，>0 使用斜短线",
        ge=0,
        le=1000,
    )
    linear_scale_factor: float = Field(
        default=1.0,
        description="线性尺寸测量换算系数 DIMLFAC；1 不换算，0.001 将毫米显示为米",
        gt=0,
        le=1000000,
    )
    text_gap: float = Field(default=0.8, description="图纸文字间隙 DIMGAP（毫米）", ge=0, le=1000)
    precision: int = Field(default=2, description="线性尺寸小数位数 DIMDEC", ge=0, le=8)
    text_above: bool = Field(default=True, description="尺寸文字是否位于尺寸线上方")
    text_style: Optional[str] = Field(default=None, description="尺寸使用的文字样式；留空保持当前设置", max_length=40)
    set_current: bool = Field(default=True, description="是否设为当前尺寸样式")
    suppress_leading_zeros: bool = Field(default=False, description="是否抑制前导零")
    suppress_trailing_zeros: bool = Field(default=False, description="是否抑制尾零；False 时 12.5 按 precision=2 显示 12.50")
    decimal_separator: Literal[".", ","] = Field(default=".", description="小数分隔符")
    extension_line_offset: float = Field(default=0.625, description="尺寸界线起点偏移 DIMEXO", ge=0, le=1000000)
    extension_line_extension: float = Field(default=1.25, description="尺寸界线超出量 DIMEXE", ge=0, le=1000000)
    baseline_spacing: float = Field(default=3.75, description="基线尺寸间距 DIMDLI", ge=0, le=1000000)
    dimension_line_color: int = Field(default=256, description="尺寸线颜色 DIMCLRD，256=随层", ge=0, le=256)
    extension_line_color: int = Field(default=256, description="尺寸界线颜色 DIMCLRE，256=随层", ge=0, le=256)
    text_color: int = Field(default=256, description="尺寸文字颜色 DIMCLRT，256=随层", ge=0, le=256)
    dimension_line_lineweight: int = Field(default=-1, description="尺寸线线宽 DIMLWD，-1=随层", ge=-3, le=211)
    extension_line_lineweight: int = Field(default=-1, description="尺寸界线线宽 DIMLWE，-1=随层", ge=-3, le=211)


@_tool(
    name="cad_create_or_update_dimstyle",
    annotations={
        "title": "创建或更新尺寸样式",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_create_or_update_dimstyle(params: CreateOrUpdateDimStyleInput) -> str:
    """创建尺寸样式，并明确配置终止符与线性尺寸测量换算系数。"""
    try:
        result = _get_backend().create_or_update_dimstyle(
            name=params.name,
            overall_scale=params.overall_scale,
            text_height=params.text_height,
            arrow_size=params.arrow_size,
            text_gap=params.text_gap,
            precision=params.precision,
            text_above=params.text_above,
            text_style=params.text_style,
            set_current=params.set_current,
            oblique_stroke_size=params.oblique_stroke_size,
            linear_scale_factor=params.linear_scale_factor,
            suppress_leading_zeros=params.suppress_leading_zeros,
            suppress_trailing_zeros=params.suppress_trailing_zeros,
            decimal_separator=params.decimal_separator,
            extension_line_offset=params.extension_line_offset,
            extension_line_extension=params.extension_line_extension,
            baseline_spacing=params.baseline_spacing,
            dimension_line_color=params.dimension_line_color,
            extension_line_color=params.extension_line_color,
            text_color=params.text_color,
            dimension_line_lineweight=params.dimension_line_lineweight,
            extension_line_lineweight=params.extension_line_lineweight,
        )
        return _ok({"ok": True, **result})
    except Exception as e:
        return _fail(e)


class SetLinetypeSettingsInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    ltscale: float = Field(..., description="全局线型比例 LTSCALE，由 Agent 明确给出", gt=0, le=1000000)
    celtscale: float = Field(default=1.0, description="当前实体线型比例 CELTSCALE", gt=0, le=1000000)
    msltscale: Literal[0, 1] = Field(default=0, description="模型空间线型比例开关 MSLTSCALE")
    psltscale: Literal[0, 1] = Field(default=1, description="图纸空间线型比例开关 PSLTSCALE")
    regen: bool = Field(default=True, description="设置后是否重生成显示")


@_tool(
    name="cad_set_linetype_settings",
    annotations={
        "title": "设置完整线型环境",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_set_linetype_settings(params: SetLinetypeSettingsInput) -> str:
    """设置 LTSCALE/CELTSCALE/MSLTSCALE/PSLTSCALE；不做图幅或比例决策。"""
    try:
        result = _get_backend().set_linetype_settings(
            params.ltscale, params.celtscale, params.msltscale,
            params.psltscale, params.regen)
        return _ok({"ok": True, **result})
    except Exception as e:
        return _fail(e)


class GetDrawingSettingsInput(ToolInput):
    pass


@_tool(
    name="cad_get_drawing_settings",
    annotations={
        "title": "读取图纸级单位和关键设置",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_get_drawing_settings(params: GetDrawingSettingsInput) -> str:
    """读取明确列出的系统设置；无法核实的字段进入 unverified_fields。"""
    del params
    try:
        return _ok({"ok": True, **_get_backend().get_drawing_settings()})
    except Exception as e:
        return _fail(e)


class ListLayersDetailedInput(ToolInput):
    pass


@_tool(
    name="cad_list_layers_detailed",
    annotations={
        "title": "详细列出图层及实体数量",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_list_layers_detailed(params: ListLayersDetailedInput) -> str:
    """只读返回图层颜色、线型、线宽、打印状态和保护状态。"""
    del params
    try:
        return _ok({"ok": True, **_get_backend().list_layers_detailed()})
    except Exception as e:
        return _fail(e)


class ListTextstylesInput(ToolInput):
    pass


@_tool(
    name="cad_list_textstyles",
    annotations={
        "title": "列出文字样式及实际属性",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_list_textstyles(params: ListTextstylesInput) -> str:
    """只读返回文字样式；后端未暴露的属性不作推断。"""
    del params
    try:
        return _ok({"ok": True, **_get_backend().list_textstyles()})
    except Exception as e:
        return _fail(e)


class GetDraftingEnvironmentInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)


@_tool(
    name="cad_get_drafting_environment",
    annotations={
        "title": "读取当前制图环境",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_get_drafting_environment(params: GetDraftingEnvironmentInput) -> str:
    """读取当前文字样式、尺寸样式全局比例和线型变量。"""
    try:
        return _ok({"ok": True, **_get_backend().get_drafting_environment()})
    except Exception as e:
        return _fail(e)


class SetLinetypeScaleInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    scale: float = Field(..., description="线型比例因子；必须由 Agent 明确给出，不再自动推算", gt=0, le=1000000)


@_tool(
    name="cad_set_linetype_scale",
    annotations={
        "title": "设置线型比例",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
def cad_set_linetype_scale(params: SetLinetypeScaleInput) -> str:
    """兼容性工具：显式设置 LTSCALE。新流程优先用 cad_set_linetype_settings。

    Args:
        params (SetLinetypeScaleInput): scale —— Agent 已决定的线型比例因子。

    Returns:
        str: JSON。
    """
    try:
        return _ok({"ok": True, "message": _get_backend().set_linetype_scale(params.scale)})
    except Exception as e:
        return _fail(e)
