"""图纸模板、布局视口与出图。"""

from pydantic import ConfigDict, Field, model_validator
from typing import Any, Dict, List, Literal, Optional, Tuple
from cad_mcp.core.runtime import UnsupportedModeError
from cad_mcp.engineering.layouts import LayoutRequest
from cad_mcp.engineering.templates import (
    evaluate_sheet_scales,
    load_template_manifest,
    verify_template_source,
)
from cad_mcp.service.registry import SemanticToolInput, ToolInput, _tool
from cad_mcp.service.runtime import _fail, _get_backend, _ok


class ExportPdfInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    filename: str = Field(..., description="PDF 文件名，如 '沉淀池平面图.pdf'（不写扩展名自动补 .pdf）", min_length=1, max_length=120)


@_tool(
    name="cad_export_pdf",
    annotations={
        "title": "导出 PDF 打印稿",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
def cad_export_pdf(params: ExportPdfInput) -> str:
    """把当前图纸输出为 PDF 打印稿（用 AutoCAD 的 DWG To PDF 驱动，图面范围适配纸张）。

    ⚠️ 仅 acad 模式（直接操控本地 AutoCAD）可用。dxf 模式没有渲染引擎，
    请先 cad_switch_mode 切到 acad 模式打开图纸再导出，或在 AutoCAD 里手动打印。

    Args:
        params (ExportPdfInput): 文件名。

    Returns:
        str: JSON，含 PDF 路径。
    """
    try:
        backend = _get_backend()
        if not hasattr(backend, "export_pdf"):
            return _ok({"ok": False,
                        "message": "导出 PDF 仅 acad 模式可用。请先用 cad_switch_mode 切到 acad 模式并打开图纸，再调用本工具；或直接在 AutoCAD 里打印为 PDF"})
        return _ok({"ok": True, "message": backend.export_pdf(params.filename)})
    except Exception as e:
        return _fail(e)


# ================= 工具：模板、固定图框和布局 =================

class SaveAsInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    filename: str = Field(min_length=1, max_length=180, description="输出文件名，写入受控图纸目录；扩展名必须符合所用工具")
    overwrite: bool = Field(default=False, description="是否允许覆盖已有目标文件；默认禁止覆盖")


@_tool(name="cad_save_as", annotations={"title": "另存当前图纸",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_save_as(params: SaveAsInput) -> str:
    """将当前图纸另存到受控目录，默认拒绝覆盖；返回实际保存路径。"""
    try:
        return _ok({"ok": True, **_get_backend().save_as(params.filename, params.overwrite)})
    except Exception as e:
        return _fail(e)


class CloneTemplateDrawingInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    source_path: str = Field(description="只读模板 DWG 的完整绝对路径", min_length=1, max_length=1000)
    output_filename: str = Field(description="工作副本文件名，输出到受控图纸目录", min_length=1, max_length=180)
    expected_sha256: str = Field(
        pattern=r"^[0-9a-fA-F]{64}$",
        description="必须与 cad_inspect_template_drawing 返回的 source_sha256 一致")
    overwrite: bool = Field(default=False, description="是否允许覆盖已有目标文件；默认禁止覆盖")


@_tool(name="cad_clone_template_drawing", annotations={"title": "从 DWG 模板创建工作副本",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_clone_template_drawing(params: CloneTemplateDrawingInput) -> str:
    """按预期哈希核验并克隆只读 DWG 模板为工作副本；仅 acad 支持。"""
    try:
        return _ok({"ok": True, **_get_backend().clone_template_drawing(
            params.source_path, params.output_filename,
            params.expected_sha256, params.overwrite)})
    except Exception as e:
        return _fail(e)


class InspectTemplateDrawingInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    source_path: str = Field(description="只读模板 DWG 的完整绝对路径",
                             min_length=1, max_length=1000)


@_tool(name="cad_inspect_template_drawing", annotations={
           "title": "只读检查 DWG 模板资产", "readOnlyHint": True,
           "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
def cad_inspect_template_drawing(params: InspectTemplateDrawingInput) -> str:
    """只读检查源 DWG 的哈希、单位和模板资产；仅 acad 支持，不保存源文件。"""
    try:
        backend = _get_backend()
        if not hasattr(backend, "inspect_template_drawing"):
            raise RuntimeError("DWG 模板资产检查仅 acad 模式支持")
        return _ok({"ok": True, **backend.inspect_template_drawing(params.source_path)})
    except Exception as e:
        return _fail(e)


class TemplateManifestPathInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    manifest_path: str = Field(min_length=1, max_length=1000, description="图框模板清单 JSON 文件路径；相对源文件路径按清单目录解析")


@_tool(name="cad_verify_template_manifest", annotations={"title": "核验模板清单和源 DWG",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": False})
def cad_verify_template_manifest(params: TemplateManifestPathInput) -> str:
    """按清单核验源文件存在性与 SHA-256；不连接 CAD，不证明图框内容正确。"""
    try:
        manifest = load_template_manifest(params.manifest_path)
        return _ok({"ok": True, "template_id": manifest.template_id,
                    "sheet_ids": [sheet.id for sheet in manifest.sheets],
                    "source": verify_template_source(manifest)})
    except Exception as e:
        return _fail(e)


@_tool(name="cad_load_template_manifest", annotations={"title": "加载模板资产清单",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": False})
def cad_load_template_manifest(params: TemplateManifestPathInput) -> str:
    """加载并核验 DWG 模板清单到 acad 后端缓存；不插入图框。"""
    try:
        backend = _get_backend()
        if not hasattr(backend, "load_template_manifest"):
            raise RuntimeError("模板 DWG 清单仅 acad 模式可加载")
        return _ok({"ok": True, **backend.load_template_manifest(params.manifest_path)})
    except Exception as e:
        return _fail(e)


class EvaluateTemplateSheetScalesInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    manifest_path: str = Field(min_length=1, max_length=1000, description="图框模板清单 JSON 文件路径；相对源文件路径按清单目录解析")
    sheet_id: str = Field(min_length=1, max_length=120, description="模板清单中已声明的图幅 ID")
    content_bounds: Tuple[float, float, float, float] = Field(description="模型内容范围 [xmin,ymin,xmax,ymax]；使用模型坐标，不是纸面毫米")
    candidate_denominators: List[float] = Field(min_length=1, max_length=100, description="待逐一核算的正比例分母列表，例如 50 表示 1:50；工具不替用户选择")
    annotation_padding_model: float = Field(default=0, ge=0, description="范围四周预留的标注空间，单位与模型坐标一致")
    model_mm_per_unit: float = Field(default=1.0, gt=0, le=1e9, description="每一模型单位对应的毫米数；毫米模型为 1，米模型为 1000")


@_tool(name="cad_evaluate_template_sheet_scales", annotations={
           "title": "按固定模板图框校核比例", "readOnlyHint": True,
           "destructiveHint": False, "idempotentHint": True, "openWorldHint": False})
def cad_evaluate_template_sheet_scales(params: EvaluateTemplateSheetScalesInput) -> str:
    """按模板有效区域、内容范围和候选比例计算适配情况；不连接 CAD，也不替用户选择比例。"""
    try:
        manifest = load_template_manifest(params.manifest_path)
        sheet = next((item for item in manifest.sheets if item.id == params.sheet_id), None)
        if sheet is None:
            raise ValueError(f"模板中不存在图幅 {params.sheet_id}")
        return _ok({"ok": True, **evaluate_sheet_scales(
            params.content_bounds, sheet, params.candidate_denominators,
            params.annotation_padding_model, params.model_mm_per_unit)})
    except Exception as e:
        return _fail(e)


class CreateLayoutInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120, description="待创建或更新的资源名称，须符合后端命名规则")
    replace: bool = Field(default=False, description="是否允许替换同名资源；默认保留已有资源")


@_tool(name="cad_create_layout", annotations={"title": "创建纸空间布局",
           "readOnlyHint": False, "destructiveHint": True,
           "idempotentHint": True, "openWorldHint": False})
def cad_create_layout(params: CreateLayoutInput) -> str:
    """在 acad 中创建纸空间布局；替换同名布局须显式开启 replace，不自动保存。"""
    try:
        backend = _get_backend()
        if not hasattr(backend, "create_layout"):
            raise RuntimeError("纸空间布局工具仅 acad 模式支持")
        return _ok({"ok": True, **backend.create_layout(params.name, params.replace)})
    except Exception as e:
        return _fail(e)


class InsertTemplateSheetInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    template_id: str = Field(description="已加载的模板标识，与模板清单中的 template_id 一致")
    sheet_id: str = Field(description="模板清单中已声明的图幅 ID")
    layout_name: str = Field(description="目标纸空间布局名称；不能将 Model 当作纸空间布局")
    x: float = Field(default=0, description="插入点 X 坐标；模板插入使用纸空间坐标，多行文字使用模型坐标")
    y: float = Field(default=0, description="插入点 Y 坐标；模板插入使用纸空间坐标，多行文字使用模型坐标")


@_tool(name="cad_insert_template_sheet", annotations={"title": "插入原始模板图框",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_insert_template_sheet(params: InsertTemplateSheetInput) -> str:
    """将已加载清单中的固定图框插入指定 acad 布局，按真实范围回读验证。"""
    try:
        backend = _get_backend()
        if not hasattr(backend, "insert_template_sheet"):
            raise RuntimeError("DWG 模板图框插入仅 acad 模式支持")
        return _ok({"ok": True, **backend.insert_template_sheet(
            params.template_id, params.sheet_id, params.layout_name, params.x, params.y)})
    except Exception as e:
        return _fail(e)


class FillTemplateFieldsInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    template_id: str = Field(description="已加载的模板标识，与模板清单中的 template_id 一致")
    sheet_id: str = Field(description="模板清单中已声明的图幅 ID")
    layout_name: str = Field(description="目标纸空间布局名称；不能将 Model 当作纸空间布局")
    values: Dict[str, Any] = Field(max_length=256, description="字段名或属性标签到待填写值的映射；按当前模板或块的真实标签填写")
    layer: str = Field(default="ENV-ANNO", description="目标图层名称；允许 null 时沿用当前图层或工具规定的默认图层")


@_tool(name="cad_fill_template_fields", annotations={"title": "填写模板标题栏字段",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_fill_template_fields(params: FillTemplateFieldsInput) -> str:
    """填写模板属性或锚点文字，严格模式须传 semantic；仅 acad，不自动保存。"""
    try:
        backend = _get_backend()
        if not hasattr(backend, "fill_template_fields"):
            raise RuntimeError("模板字段填写仅 acad 模式支持")
        return _ok({"ok": True, **backend.fill_template_fields(
            params.template_id, params.sheet_id, params.layout_name,
            params.values, params.layer)})
    except Exception as e:
        return _fail(e)


class PreviewSheetLayoutInput(LayoutRequest, ToolInput):
    pass


class ApplySheetLayoutInput(LayoutRequest, SemanticToolInput):
    confirmation_token: str = Field(min_length=1, max_length=200, description="同参数、同目标状态的预览返回的确认令牌；状态改变或过期后重新预览")


class ValidateSheetLayoutInput(LayoutRequest, ToolInput):
    pass


def _sheet_backend():
    backend = _get_backend()
    if not hasattr(backend, "preview_sheet_layout"):
        raise UnsupportedModeError("完整图框布局仅支持 acad 模式")
    return backend


@_tool(name="cad_preview_sheet_layout", annotations={"title":"预览纸框匹配与模型布局",
    "readOnlyHint":True,"destructiveHint":False,"idempotentHint":True,"openWorldHint":False})
def cad_preview_sheet_layout(params: PreviewSheetLayoutInput) -> str:
    """只读预览：纸框匹配→有效绘图区→指定内容与比例；有冲突不发确认令牌。"""
    try:
        return _ok({"ok":True,**_sheet_backend().preview_sheet_layout(**params.model_dump())})
    except Exception as exc:
        return _fail(exc)


@_tool(name="cad_apply_sheet_layout", annotations={"title":"应用已确认的完整布局",
    "readOnlyHint":False,"destructiveHint":True,"idempotentHint":False,"openWorldHint":False})
def cad_apply_sheet_layout(params: ApplySheetLayoutInput) -> str:
    """凭有效预览令牌在一个撤销组内应用；只更新同 layout_id 的受管对象，不保存。"""
    try:
        return _ok({"ok":True,**_sheet_backend().apply_sheet_layout(
            **params.model_dump(exclude={"semantic"}),
            semantic_binding=params.semantic.model_dump() if params.semantic else None)})
    except Exception as exc:
        return _fail(exc)


@_tool(name="cad_validate_sheet_layout", annotations={"title":"独立核验布局与视口",
    "readOnlyHint":True,"destructiveHint":False,"idempotentHint":True,"openWorldHint":False})
def cad_validate_sheet_layout(params: ValidateSheetLayoutInput) -> str:
    """独立读取纸张、图框及原生视口数据，不以模型图面体检替代布局检查。"""
    try:
        return _ok({"ok":True,**_sheet_backend().validate_sheet_layout(**params.model_dump())})
    except Exception as exc:
        return _fail(exc)


class CreateViewportInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    layout_name: str = Field(description="目标纸空间布局名称；不能将 Model 当作纸空间布局")
    center_x: float = Field(description="视口中心的纸空间 X 坐标，毫米")
    center_y: float = Field(description="视口中心的纸空间 Y 坐标，毫米")
    width: float = Field(gt=0, description="视口的纸面宽度或多行文字的排版宽度，须为正数")
    height: float = Field(gt=0, description="视口的纸面高度或文字字高；允许 null 的文字高度沿用当前样式")
    model_center_x: float = Field(description="视口显示的模型中心 WCS X 坐标")
    model_center_y: float = Field(description="视口显示的模型中心 WCS Y 坐标")
    scale_denominator: float = Field(gt=0, description="比例分母；视口 100 表示 1:100，自定义打印比例须结合分子")
    lock: bool = Field(default=True, description="创建后是否锁定视口比例和视图")
    model_mm_per_unit: float = Field(default=1.0, gt=0, le=1e9, description="每一模型单位对应的毫米数；毫米模型为 1，米模型为 1000")


@_tool(name="cad_create_viewport", annotations={"title": "创建并锁定布局视口",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_create_viewport(params: CreateViewportInput) -> str:
    """在 acad 纸空间创建模型视口并设置中心、比例和锁定状态；不自动保存。"""
    try:
        backend = _get_backend()
        if not hasattr(backend, "create_viewport"):
            raise RuntimeError("布局视口仅 acad 模式支持")
        return _ok({"ok": True, **backend.create_viewport(
            params.layout_name, params.center_x, params.center_y,
            params.width, params.height, params.model_center_x,
            params.model_center_y, params.scale_denominator, params.lock,
            model_mm_per_unit=params.model_mm_per_unit)})
    except Exception as e:
        return _fail(e)


class ConfigureLayoutPlotInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    layout_name: str = Field(description="目标纸空间布局名称；不能将 Model 当作纸空间布局")
    media_name: str = Field(description="当前设备实际列出的介质名称，不根据纸张尺寸猜名称")
    style_sheet: str = Field(default="monochrome.ctb", description="当前 AutoCAD 可用的 CTB 或 STB 打印样式表名称")
    device: str = Field(default="DWG To PDF.pc3", description="当前 AutoCAD 实际存在的打印设备或 PC3 名称")
    rotation: Literal[0, 90, 180, 270] = Field(default=0, description="旋转角度，单位为度；布局打印仅接受其枚举列出的方向")
    plot_type: Literal["display", "extents", "limits", "view", "window", "layout"] = Field(default="layout", description="打印范围类型，按字段枚举选择；布局工作流使用 layout")
    paper_units: Literal["millimeters", "inches", "pixels"] = Field(default="millimeters", description="打印纸张单位，不改变模型坐标单位")
    scale_mode: Literal["standard", "custom", "fit"] = Field(default="standard", description="打印比例方式：standard 标准比例、custom 自定义分子分母、fit 适合纸张")
    scale_numerator: Optional[float] = Field(default=None, gt=0, le=1000000, description="自定义打印比例分子；与分母同时提供")
    scale_denominator: Optional[float] = Field(default=None, gt=0, le=1000000, description="比例分母；视口 100 表示 1:100，自定义打印比例须结合分子")
    center_plot: bool = Field(default=False, description="是否启用打印居中，布局打印按实际可支持的方式回读")
    plot_with_lineweights: bool = Field(default=True, description="是否按对象或图层线宽打印")
    plot_with_plot_styles: bool = Field(default=True, description="是否使用指定打印样式表")
    apply_named_page_setup: Optional[str] = Field(default=None, min_length=1, max_length=255, description="先应用此已存在的命名页面设置；null 时不复制页面设置")

    @model_validator(mode="after")
    def validate_custom_scale(self):
        if self.scale_mode == "custom" and (
            self.scale_numerator is None or self.scale_denominator is None
        ):
            raise ValueError("custom 比例必须同时提供 scale_numerator 和 scale_denominator")
        return self


@_tool(name="cad_configure_layout_plot", annotations={"title": "配置布局精确出图",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": False})
def cad_configure_layout_plot(params: ConfigureLayoutPlotInput) -> str:
    """设置 acad 布局的实际设备、介质、样式表和打印比例，并回读结果。"""
    try:
        backend = _get_backend()
        if not hasattr(backend, "configure_layout_plot"):
            raise RuntimeError("布局出图配置仅 acad 模式支持")
        return _ok({"ok": True, **backend.configure_layout_plot(
            params.layout_name, params.media_name, params.style_sheet,
            params.device, params.rotation,
            params.plot_type, params.paper_units, params.scale_mode,
            params.scale_numerator, params.scale_denominator,
            params.center_plot, params.plot_with_lineweights,
            params.plot_with_plot_styles, params.apply_named_page_setup)})
    except Exception as e:
        return _fail(e)


class PublishLayoutPdfInput(ToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    layout_name: str = Field(description="目标纸空间布局名称；不能将 Model 当作纸空间布局")
    filename: str = Field(description="输出文件名，写入受控图纸目录；扩展名必须符合所用工具")


@_tool(name="cad_publish_layout_pdf", annotations={"title": "按布局发布 PDF",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_publish_layout_pdf(params: PublishLayoutPdfInput) -> str:
    """将指定 acad 布局发布为 PDF；会创建文件，需事先核验页面设置及输出路径。"""
    try:
        backend = _get_backend()
        if not hasattr(backend, "publish_layout_pdf"):
            raise RuntimeError("布局 PDF 发布仅 acad 模式支持")
        return _ok({"ok": True, **backend.publish_layout_pdf(
            params.layout_name, params.filename)})
    except Exception as e:
        return _fail(e)


class DrawMTextInput(SemanticToolInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=10000, description="多行文字内容；保留用户明确提供的文字和格式")
    x: float = Field(description="插入点 X 坐标；模板插入使用纸空间坐标，多行文字使用模型坐标")
    y: float = Field(description="插入点 Y 坐标；模板插入使用纸空间坐标，多行文字使用模型坐标")
    width: float = Field(gt=0, description="视口的纸面宽度或多行文字的排版宽度，须为正数")
    height: Optional[float] = Field(default=None, gt=0, description="视口的纸面高度或文字字高；允许 null 的文字高度沿用当前样式")
    rotation: float = Field(default=0, ge=-360, le=360, description="旋转角度，单位为度；布局打印仅接受其枚举列出的方向")
    layer: Optional[str] = Field(default=None, description="目标图层名称；允许 null 时沿用当前图层或工具规定的默认图层")


@_tool(name="cad_draw_mtext", annotations={"title": "绘制原生多行文字",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_draw_mtext(params: DrawMTextInput) -> str:
    """创建原生多行文字；提供排版宽度、字高、旋转及语义归属，不自动保存图纸。"""
    try:
        result = _get_backend().draw_mtext(
            params.text, params.x, params.y, params.width, params.height,
            params.rotation, params.layer)
        return _ok({"ok": True, **result})
    except Exception as e:
        return _fail(e)
