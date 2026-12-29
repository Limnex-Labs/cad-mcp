"""DWT 配置、块库和打印资源。"""

from pydantic import Field, model_validator
from typing import Any, Dict, List, Literal, Optional
from cad_mcp.core.runtime import UnsupportedModeError
from cad_mcp.dwt.contracts import DraftingProfileV2, load_dwt_profile_v2
from cad_mcp.service.registry import SemanticToolInput, ToolInput, _tool
from cad_mcp.service.runtime import _backend_mode, _fail, _get_backend, _ok


# ================= 工具：通用 DWT 2.0 =================

def _required_v2_profile(path: str) -> tuple[DraftingProfileV2, Dict[str, Any]]:
    profile, evidence = load_dwt_profile_v2(path)
    return profile, evidence


class SetDrawingSettingsInput(ToolInput):
    insertion_units: Literal["millimeters"] = Field(default="millimeters", description="插入单位；当前图纸环境接口只接受 millimeters")
    measurement_system: Literal["metric"] = Field(default="metric", description="测量环境；当前只接受公制 metric")
    linear_unit_format: Literal["decimal"] = Field(default="decimal", description="长度显示格式；当前只接受 decimal")
    linear_precision: int = Field(default=2, ge=0, le=8, description="长度显示的小数位数，不改变实际几何精度")
    angular_unit_format: Literal["decimal_degrees"] = Field(default="decimal_degrees", description="角度显示格式；当前只接受 decimal_degrees")
    angular_precision: int = Field(default=2, ge=0, le=8, description="角度显示的小数位数")
    associative_dimensions: bool = Field(default=True, description="是否启用关联尺寸系统设置；不证明已有尺寸已建立关联")
    mirror_text: bool = Field(default=False, description="镜像操作时是否同时镜像文字方向")
    display_lineweights: bool = Field(default=True, description="是否在画面显示线宽，不等于打印线宽开关")


@_tool(name="cad_set_drawing_settings", annotations={"title": "设置 DWT 图纸环境",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": False})
def cad_set_drawing_settings(params: SetDrawingSettingsInput) -> str:
    """按明确字段设置毫米/公制 DWT 环境，并逐项读回 before/after。"""
    try:
        result = _get_backend().set_drawing_settings(**params.model_dump(mode="python"))
        return _ok({"ok": True, **result})
    except Exception as e:
        return _fail(e)


class ListDimstylesInput(ToolInput):
    pass


@_tool(name="cad_list_dimstyles", annotations={"title": "列出尺寸样式详情",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": False})
def cad_list_dimstyles(params: ListDimstylesInput) -> str:
    """只读列出尺寸样式；不能无副作用读取的字段进入 unverified_fields。"""
    try:
        return _ok({"ok": True, **_get_backend().list_dimstyles()})
    except Exception as e:
        return _fail(e)


class ListLayoutsDetailedInput(ToolInput):
    pass


@_tool(name="cad_list_layouts_detailed", annotations={"title": "列出布局和出图设置",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": False})
def cad_list_layouts_detailed(params: ListLayoutsDetailedInput) -> str:
    """只读列出布局和可核实的打印设置；无法读取的字段保持未验证。"""
    try:
        return _ok({"ok": True, **_get_backend().list_layouts_detailed()})
    except Exception as e:
        return _fail(e)


class GetPlotEnvironmentInput(ToolInput):
    pass


@_tool(name="cad_get_plot_environment", annotations={"title": "读取实际打印资源",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": True})
def cad_get_plot_environment(params: GetPlotEnvironmentInput) -> str:
    """读取 AutoCAD 实际 CTB/STB、PC3 和纸张证据，不填默认假设。"""
    try:
        return _ok({"ok": True, **_get_backend().get_plot_environment()})
    except Exception as e:
        return _fail(e)


class ListPageSetupsInput(ToolInput):
    pass


@_tool(name="cad_list_page_setups", annotations={"title": "列出命名页面设置",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": False})
def cad_list_page_setups(params: ListPageSetupsInput) -> str:
    """只读列出命名页面设置；DXF 无法可靠枚举时返回 unverified_fields。"""
    try:
        return _ok({"ok": True, **_get_backend().list_page_setups()})
    except Exception as e:
        return _fail(e)


class ConvertPlotStyleModeInput(ToolInput):
    target_mode: Literal["ctb", "stb"] = Field(description="目标打印样式模式：ctb 或 stb")
    expected_current_mode: Optional[Literal["ctb", "stb"]] = Field(default=None, description="预期当前打印样式模式；null 不附加该前置断言")
    dry_run: bool = Field(default=True, description="true 只预检或返回计划，false 才正式执行；预览不保证原生操作或资源必定可用")


@_tool(name="cad_convert_plot_style_mode", annotations={"title": "检查或转换 CTB/STB 模式",
           "readOnlyHint": False, "destructiveHint": True,
           "idempotentHint": True, "openWorldHint": False})
def cad_convert_plot_style_mode(params: ConvertPlotStyleModeInput) -> str:
    """预检或请求 CTB/STB 转换；仅 acad，当前无法可靠执行时明确返回不支持。"""
    try:
        result = _get_backend().convert_plot_style_mode(
            params.target_mode, params.expected_current_mode, dry_run=params.dry_run
        )
        return _ok({"ok": True, **result})
    except Exception as e:
        return _fail(e)


class RenameLayoutInput(ToolInput):
    old_name: str = Field(min_length=1, max_length=255, description="待改名的现有图层或布局名称")
    new_name: str = Field(min_length=1, max_length=255, description="新名称；已有同名或受保护对象会被拒绝")


@_tool(name="cad_rename_layout", annotations={"title": "重命名布局",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_rename_layout(params: RenameLayoutInput) -> str:
    """按明确旧名称重命名纸空间布局，拒绝保护对象或同名冲突；不自动保存。"""
    try:
        return _ok({"ok": True, **_get_backend().rename_layout(params.old_name, params.new_name)})
    except Exception as e:
        return _fail(e)


class PageSetupScaleInput(ToolInput):
    mode: Literal["standard", "custom", "fit"] = Field(default="standard", description="目标选择类别：pair 为两个拾取，polyline 为整条多段线")
    standard_scale: Optional[str] = Field(default="1:1", min_length=1, max_length=80, description="标准打印比例名称，例如 1:1；custom 或 fit 时按接口组合要求填写")
    numerator: Optional[float] = Field(default=None, gt=0, le=1000000, description="自定义打印比例分子")
    denominator: Optional[float] = Field(default=None, gt=0, le=1000000, description="自定义打印比例分母")

    @model_validator(mode="after")
    def validate_scale(self):
        if self.mode == "custom" and (self.numerator is None or self.denominator is None):
            raise ValueError("custom 比例必须同时提供 numerator 和 denominator")
        return self


class CreateOrUpdatePageSetupInput(ToolInput):
    name: str = Field(min_length=1, max_length=255, description="待创建或更新的资源名称，须符合后端命名规则")
    device: str = Field(min_length=1, max_length=500, description="当前 AutoCAD 实际存在的打印设备或 PC3 名称")
    media_name: str = Field(min_length=1, max_length=500, description="当前设备实际列出的介质名称，不根据纸张尺寸猜名称")
    rotation: Literal[0, 90, 180, 270] = Field(default=0, description="旋转角度，单位为度；布局打印仅接受其枚举列出的方向")
    plot_style_sheet: str = Field(min_length=1, max_length=500, description="本机已核实的 CTB/STB 打印样式表名称")
    plot_type: Literal["display", "extents", "limits", "view", "window", "layout"] = Field(default="layout", description="打印范围类型，按字段枚举选择；布局工作流使用 layout")
    paper_units: Literal["millimeters", "inches", "pixels"] = Field(default="millimeters", description="打印纸张单位，不改变模型坐标单位")
    plot_scale: PageSetupScaleInput = Field(default_factory=PageSetupScaleInput, description="打印比例对象；standard、custom、fit 对应不同必填组合")
    center_plot: bool = Field(default=False, description="是否启用打印居中，布局打印按实际可支持的方式回读")
    plot_with_lineweights: bool = Field(default=True, description="是否按对象或图层线宽打印")
    plot_with_plot_styles: bool = Field(default=True, description="是否使用指定打印样式表")
    replace: bool = Field(default=False, description="是否允许替换同名资源；默认保留已有资源")


@_tool(name="cad_create_or_update_page_setup", annotations={"title": "创建或更新命名页面设置",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": True})
def cad_create_or_update_page_setup(params: CreateOrUpdatePageSetupInput) -> str:
    """在 acad 创建或更新命名页面设置，使用本机真实打印资源并回读验证。"""
    try:
        payload = params.model_dump(mode="python")
        return _ok({"ok": True, **_get_backend().create_or_update_page_setup(**payload)})
    except Exception as e:
        return _fail(e)


class PreviewDwtProfileInput(ToolInput):
    profile_path: str = Field(min_length=1, max_length=2000, description="严格 DraftingProfile 2.0 UTF-8 JSON 的完整路径")
    target_drawing: str = Field(min_length=1, max_length=2000, description="目标图纸的明确身份路径；须与当前绑定图纸一致，不会据此自动打开图纸")
    update_existing: bool = Field(default=True, description="是否按配置更新已存在的受管资源")
    preserve_unmanaged: bool = Field(default=True, description="是否保留配置未声明的对象；不能据此自动删除用户内容")


@_tool(name="cad_preview_dwt_profile", annotations={"title": "预览 DWT 配置计划",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": True})
def cad_preview_dwt_profile(params: PreviewDwtProfileInput) -> str:
    """只生成计划和确认令牌，绝不写图纸或文件。"""
    try:
        profile, evidence = _required_v2_profile(params.profile_path)
        result = _get_backend().preview_dwt_profile(
            profile,
            profile_path=evidence["path"],
            profile_sha256=evidence["sha256"],
            target_drawing=params.target_drawing,
            update_existing=params.update_existing,
            preserve_unmanaged=params.preserve_unmanaged,
        )
        return _ok({"ok": True, "dry_run": True, **result})
    except Exception as e:
        return _fail(e)


class ApplyDwtProfileInput(SemanticToolInput):
    profile_path: str = Field(min_length=1, max_length=2000, description="严格 DraftingProfile 2.0 UTF-8 JSON 的完整路径")
    target_drawing: Optional[str] = Field(default=None, min_length=1, max_length=2000, description="目标图纸的明确身份路径；须与当前绑定图纸一致，不会据此自动打开图纸")
    dry_run: bool = Field(default=True, description="true 只预检或返回计划，false 才正式执行；预览不保证原生操作或资源必定可用")
    update_existing: bool = Field(default=True, description="是否按配置更新已存在的受管资源")
    preserve_unmanaged: bool = Field(default=True, description="是否保留配置未声明的对象；不能据此自动删除用户内容")
    confirmation_token: Optional[str] = Field(default=None, min_length=1, max_length=80, description="同参数、同目标状态的预览返回的确认令牌；状态改变或过期后重新预览")


@_tool(name="cad_apply_dwt_profile", annotations={"title": "预览或应用 DWT 配置",
           "readOnlyHint": False, "destructiveHint": True,
           "idempotentHint": True, "openWorldHint": True})
def cad_apply_dwt_profile(params: ApplyDwtProfileInput) -> str:
    """首次 dry_run；正式执行需同一状态生成的 confirmation_token。"""
    try:
        profile, evidence = _required_v2_profile(params.profile_path)
        backend = _get_backend()
        common = {
            "profile_path": evidence["path"],
            "profile_sha256": evidence["sha256"],
            "target_drawing": params.target_drawing,
            "update_existing": params.update_existing,
            "preserve_unmanaged": params.preserve_unmanaged,
        }
        if params.dry_run:
            result = backend.preview_dwt_profile(profile, **common)
            return _ok({"ok": True, "dry_run": True, **result})
        result = backend.apply_dwt_profile(
            profile, **common, confirmation_token=params.confirmation_token
        )
        return _ok({"ok": True, "dry_run": False, **result})
    except Exception as e:
        return _fail(e)


class ValidateDwtProfileInput(ToolInput):
    profile_path: str = Field(min_length=1, max_length=2000, description="严格 DraftingProfile 2.0 UTF-8 JSON 的完整路径")
    preserve_unmanaged: bool = Field(default=True, description="是否保留配置未声明的对象；不能据此自动删除用户内容")


@_tool(name="cad_validate_dwt_profile", annotations={"title": "校验当前图纸的 DWT 配置",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": True})
def cad_validate_dwt_profile(params: ValidateDwtProfileInput) -> str:
    """按严格 DraftingProfile 2.0 逐项核对当前环境，返回差异和未验证项；只读。"""
    try:
        profile, evidence = _required_v2_profile(params.profile_path)
        result = _get_backend().validate_dwt_profile(
            profile, preserve_unmanaged=params.preserve_unmanaged
        )
        return _ok({
            "ok": True,
            "profile_path": evidence["path"],
            "profile_sha256": evidence["sha256"],
            **result,
        })
    except Exception as e:
        return _fail(e)


class RenameLayerInput(ToolInput):
    old_name: str = Field(min_length=1, max_length=255, description="待改名的现有图层或布局名称")
    new_name: str = Field(min_length=1, max_length=255, description="新名称；已有同名或受保护对象会被拒绝")


@_tool(name="cad_rename_layer", annotations={"title": "重命名图层",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_rename_layer(params: RenameLayerInput) -> str:
    """重命名已有图层并回读核验，保护图层或重名冲突会被拒绝。"""
    try:
        return _ok({"ok": True, **_get_backend().rename_layer(params.old_name, params.new_name)})
    except Exception as e:
        return _fail(e)


class DeleteLayerInput(ToolInput):
    names: List[str] = Field(min_length=1, max_length=100, description="本次明确选中的图层或布局名称列表")
    require_empty: bool = Field(default=True, description="是否要求目标为空；默认保护有内容的图层或布局")
    allow_nonempty: bool = Field(default=False, description="是否明确允许处理非空图层；须同时关闭 require_empty，先检查删除计划")
    dry_run: bool = Field(default=True, description="true 只预检或返回计划，false 才正式执行；预览不保证原生操作或资源必定可用")

    @model_validator(mode="after")
    def validate_guard(self):
        if self.require_empty and self.allow_nonempty:
            raise ValueError("require_empty=true 时不能同时 allow_nonempty=true")
        return self


@_tool(name="cad_delete_layer", annotations={"title": "预览或删除图层",
           "readOnlyHint": False, "destructiveHint": True,
           "idempotentHint": True, "openWorldHint": False})
def cad_delete_layer(params: DeleteLayerInput) -> str:
    """按名称预览或删除图层，默认要求为空；非空处理须显式授权，不自动保存。"""
    try:
        if len({name.casefold() for name in params.names}) != len(params.names):
            raise ValueError("图层列表包含重复名称")
        return _ok({"ok": True, **_get_backend().delete_layer(
            params.names,
            require_empty=params.require_empty,
            allow_nonempty=params.allow_nonempty,
            dry_run=params.dry_run,
        )})
    except Exception as e:
        return _fail(e)


class DeleteLayoutInput(ToolInput):
    names: List[str] = Field(min_length=1, max_length=100, description="本次明确选中的图层或布局名称列表")
    require_empty: bool = Field(default=True, description="是否要求目标为空；默认保护有内容的图层或布局")
    dry_run: bool = Field(default=True, description="true 只预检或返回计划，false 才正式执行；预览不保证原生操作或资源必定可用")


@_tool(name="cad_delete_layout", annotations={"title": "预览或删除布局",
           "readOnlyHint": False, "destructiveHint": True,
           "idempotentHint": True, "openWorldHint": False})
def cad_delete_layout(params: DeleteLayoutInput) -> str:
    """按名称预览或删除布局，默认要求为空并保护 Model 和必要布局；不自动保存。"""
    try:
        return _ok({"ok": True, **_get_backend().delete_layout(
            params.names, require_empty=params.require_empty, dry_run=params.dry_run
        )})
    except Exception as e:
        return _fail(e)


class AttributeDefinitionInput(ToolInput):
    tag: str = Field(min_length=1, max_length=255, description="ATTDEF 属性标签，须在该块定义内唯一；插入和更新时按真实标签匹配")
    prompt: str = Field(default="", max_length=255, description="创建属性时显示的提示文字")
    default_value: str = Field(default="", max_length=256, description="属性的初始字符串值")
    text_style: Optional[str] = Field(default=None, min_length=1, max_length=255, description="已存在的文字样式名；null 时沿用当前样式")
    text_height: float = Field(default=2.5, gt=0, le=1000000, description="属性文字高度，使用模型单位")
    position: List[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=2, max_length=3, description="属性插入位置 [x,y] 或 [x,y,z]")
    rotation: float = Field(default=0.0, ge=-360, le=360, description="旋转角度，单位为度；布局打印仅接受其枚举列出的方向")
    constant: bool = Field(default=False, description="是否为常量属性")
    invisible: bool = Field(default=False, description="属性是否隐藏")
    verify: bool = Field(default=False, description="是否要求属性输入核验")
    preset: bool = Field(default=False, description="是否使用预置值而不提示")


class CreateOrUpdateAttributeBlockInput(ToolInput):
    block_name: str = Field(min_length=1, max_length=255, description="块定义名称；坐标/标高标注使用该名称创建或引用相应定义")
    base_point: List[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=2, max_length=3, description="块定义基点 [x,y] 或 [x,y,z]，使用原图坐标")
    entity_handles: List[str] = Field(default_factory=list, max_length=10000, description="纳入块定义的当前图纸实体十进制句柄列表")
    attribute_definitions: List[AttributeDefinitionInput] = Field(default_factory=list, max_length=500, description="ATTDEF 属性定义列表，包含标签、位置、字高及显示开关")
    replace: bool = Field(default=False, description="是否允许替换同名资源；默认保留已有资源")
    dry_run: bool = Field(default=True, description="true 只预检或返回计划，false 才正式执行；预览不保证原生操作或资源必定可用")
    annotative: bool = Field(default=False, description="是否创建原生注释性块；true 仅 acad 支持")


@_tool(name="cad_create_or_update_attribute_block", annotations={"title": "创建带属性定义的块",
           "readOnlyHint": False, "destructiveHint": True,
           "idempotentHint": True, "openWorldHint": False})
def cad_create_or_update_attribute_block(params: CreateOrUpdateAttributeBlockInput) -> str:
    """预览或创建含 ATTDEF 的块定义；原生注释性仅 acad，严格模式须提供语义归属。"""
    try:
        backend = _get_backend()
        if params.annotative and _backend_mode(backend) != "acad":
            raise UnsupportedModeError("原生注释性属性块仅支持 acad 模式")
        if params.dry_run:
            return _ok({
                "ok": True, "dry_run": True, "block_name": params.block_name,
                "entity_handle_count": len(params.entity_handles),
                "attribute_tags": [item.tag for item in params.attribute_definitions],
                "replace": params.replace, "annotative": params.annotative,
                "would_write": False,
            })
        result = backend.create_or_update_attribute_block(
            params.block_name,
            params.base_point,
            params.entity_handles,
            [item.model_dump(mode="python") for item in params.attribute_definitions],
            params.replace,
            annotative=params.annotative,
        )
        return _ok({"ok": True, "dry_run": False, **result})
    except Exception as e:
        return _fail(e)


class SetBlockAttributesInput(ToolInput):
    block_handle: str = Field(min_length=1, max_length=40, description="待修改的块引用十进制句柄，不是块定义名")
    values: Dict[str, str] = Field(max_length=256, description="字段名或属性标签到待填写值的映射；按当前模板或块的真实标签填写")


@_tool(name="cad_set_block_attributes", annotations={"title": "填写块属性",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": False})
def cad_set_block_attributes(params: SetBlockAttributesInput) -> str:
    """按当前块引用的真实属性标签更新字符串值，返回已更新、未变和缺失标签。"""
    try:
        return _ok({"ok": True, **_get_backend().set_block_attributes(
            params.block_handle, params.values
        )})
    except Exception as e:
        return _fail(e)


class BindBlockAttributeFieldInput(ToolInput):
    block_handle: str = Field(min_length=1, max_length=40, description="待修改的块引用十进制句柄，不是块定义名")
    attribute_tag: str = Field(min_length=1, max_length=255, description="块中真实存在的属性标签")
    source_type: Literal["object"] = Field(default="object", description="字段来源类别，按枚举选择对象属性、坐标或标高")
    source_handle: str = Field(min_length=1, max_length=40, description="关联来源实体的十进制句柄，须在当前图纸中存在")
    source_property: str = Field(min_length=1, max_length=80, description="来源对象的可关联属性名称，须能由 AutoCAD 字段读取")
    linear_scale_factor: float = Field(default=1.0, gt=0, le=1000000, description="字段显示值的长度换算因子；只改显示，不缩放几何")
    precision: int = Field(default=3, ge=0, le=8, description="显示小数位数，不代表工程计算精度")
    prefix: str = Field(default="", max_length=80, description="显示数值前的文字")
    suffix: str = Field(default="", max_length=80, description="显示数值后的文字")
    update_on_regen: bool = Field(default=True, description="是否要求字段在 AutoCAD REGEN 后更新，必须回读验证关联")


@_tool(name="cad_bind_block_attribute_field", annotations={"title": "绑定块属性到 AutoCAD 字段",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": False})
def cad_bind_block_attribute_field(params: BindBlockAttributeFieldInput) -> str:
    """在 acad 为块属性建立原生对象字段并验证关联，不用静态文字冒充成功。"""
    try:
        return _ok({"ok": True, **_get_backend().bind_block_attribute_field(
            **params.model_dump(mode="python", exclude={"semantic"})
        )})
    except Exception as e:
        return _fail(e)


class ImportBlockDefinitionsInput(ToolInput):
    source_path: str = Field(min_length=1, max_length=2000, description="现有源 DWG 的完整路径；以只读方式检查或导入，不保存源文件")
    block_names: List[str] = Field(min_length=1, max_length=500, description="明确选择的块定义名称列表，不自动推断目标块")
    expected_sha256: Optional[str] = Field(
        default=None, pattern=r"^[0-9a-fA-F]{64}$",
        description="正式导入时必填；通常使用 dry_run 返回的 source_hash")
    replace_existing: bool = Field(default=False, description="是否允许替换当前图纸已有同名块定义，默认禁止")
    dry_run: bool = Field(default=True, description="true 只预检或返回计划，false 才正式执行；预览不保证原生操作或资源必定可用")


@_tool(name="cad_import_block_definitions", annotations={"title": "从外部 DWG 导入块定义",
           "readOnlyHint": False, "destructiveHint": True,
           "idempotentHint": True, "openWorldHint": True})
def cad_import_block_definitions(params: ImportBlockDefinitionsInput) -> str:
    """预检或从已核验的 DWG 块库导入指定定义，仅 acad，默认不替换同名块。"""
    try:
        backend = _get_backend()
        if params.dry_run:
            inspection = backend.inspect_block_library(source_path=params.source_path)
            if (params.expected_sha256 is not None
                    and inspection["file_hash"].lower() != params.expected_sha256.lower()):
                raise ValueError("块库文件与 expected_sha256 不一致")
            missing = [name for name in params.block_names if name.casefold() not in {
                item.casefold() for item in inspection["block_names"]
            }]
            if missing:
                raise ValueError("源块库缺少块定义: " + ", ".join(missing))
            return _ok({
                "ok": True, "dry_run": True,
                "source_path": inspection["source_path"],
                "source_hash": inspection["file_hash"],
                "expected_sha256": params.expected_sha256,
                "block_names": params.block_names,
                "replace_existing": params.replace_existing,
                "would_write": False,
            })
        if params.expected_sha256 is None:
            raise ValueError("正式导入前必须提供 dry_run 核对过的 expected_sha256")
        result = backend.import_block_definitions(
            source_path=params.source_path,
            block_names=params.block_names,
            replace_existing=params.replace_existing,
            expected_sha256=params.expected_sha256,
        )
        return _ok({"ok": True, "dry_run": False, **result})
    except Exception as e:
        return _fail(e)


class ExportBlockLibraryInput(ToolInput):
    target_path: str = Field(min_length=1, max_length=2000, description="块库目标 DWG 的完整路径；覆盖受 replace 控制")
    block_names: List[str] = Field(min_length=1, max_length=500, description="明确选择的块定义名称列表，不自动推断目标块")
    replace: bool = Field(default=False, description="是否允许替换同名资源；默认保留已有资源")
    dry_run: bool = Field(default=True, description="true 只预检或返回计划，false 才正式执行；预览不保证原生操作或资源必定可用")


@_tool(name="cad_export_block_library", annotations={"title": "预览或导出 DWG 块库",
           "readOnlyHint": False, "destructiveHint": True,
           "idempotentHint": False, "openWorldHint": True})
def cad_export_block_library(params: ExportBlockLibraryInput) -> str:
    """预检或导出明确指定的块定义到 DWG 块库，仅 acad，默认不覆盖已有文件。"""
    try:
        return _ok({"ok": True, **_get_backend().export_block_library(
            target_path=params.target_path,
            block_names=params.block_names,
            replace=params.replace,
            dry_run=params.dry_run,
        )})
    except Exception as e:
        return _fail(e)


class InspectBlockLibraryInput(ToolInput):
    source_path: str = Field(min_length=1, max_length=2000, description="现有源 DWG 的完整路径；以只读方式检查或导入，不保存源文件")


@_tool(name="cad_inspect_block_library", annotations={"title": "检查外部 DWG 块库",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": True})
def cad_inspect_block_library(params: InspectBlockLibraryInput) -> str:
    """只读检查 DWG 块库文件哈希、单位和定义清单；仅 acad，不保存源文件。"""
    try:
        return _ok({"ok": True, **_get_backend().inspect_block_library(
            source_path=params.source_path
        )})
    except Exception as e:
        return _fail(e)


class AuditBlockDefinitionInput(ToolInput):
    source_path: str = Field(
        min_length=1,
        max_length=2000,
        description="要读取的现有 DWG 完整绝对路径",
    )
    block_name: str = Field(
        min_length=1,
        max_length=255,
        description="要审查的块定义名称",
    )
    manifest_path: str = Field(
        min_length=1,
        max_length=2000,
        description="显式规格卡完整绝对路径；文件名必须以 _manifest.json 结尾",
    )


@_tool(name="cad_audit_block_definition", annotations={"title": "按规格卡审查指定 DWG 块",
           "readOnlyHint": True, "destructiveHint": False,
           "idempotentHint": True, "openWorldHint": True})
def cad_audit_block_definition(params: AuditBlockDefinitionInput) -> str:
    """返回指定块的递归实体树、几何分析、三态比较和独立几何指纹。"""
    try:
        return _ok({"ok": True, **_get_backend().audit_block_definition(
            source_path=params.source_path,
            block_name=params.block_name,
            manifest_path=params.manifest_path,
        )})
    except Exception as e:
        return _fail(e)


class InsertCoordinateLabelInput(SemanticToolInput):
    target_x: float = Field(description="被标注位置的 WCS X 坐标")
    target_y: float = Field(description="被标注位置的 WCS Y 坐标")
    target_handle: Optional[str] = Field(default=None, min_length=1, max_length=40, description="关联标注的目标实体十进制句柄；静态标注可为 null")
    display_unit: Literal["m", "mm"] = Field(default="m", description="标注显示单位；m 以毫米值乘 0.001，mm 保持原数值")
    precision: int = Field(default=3, ge=0, le=8, description="显示小数位数，不代表工程计算精度")
    suppress_trailing_zeros: bool = Field(default=False, description="是否省略数值末尾无意义的零")
    associative: bool = Field(default=True, description="是否建立原生关联；关联字段仅 acad 支持，DXF 只支持显式静态方式")
    block_name: str = Field(default="CAD_MCP_COORD_LABEL", min_length=1, max_length=255, description="块定义名称；坐标/标高标注使用该名称创建或引用相应定义")
    layer: str = Field(default="ANNO-COORD", min_length=1, max_length=255, description="目标图层名称；允许 null 时沿用当前图层或工具规定的默认图层")
    text_style: Optional[str] = Field(default=None, min_length=1, max_length=255, description="已存在的文字样式名；null 时沿用当前样式")


@_tool(name="cad_insert_coordinate_label", annotations={"title": "插入坐标属性块标注",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_insert_coordinate_label(params: InsertCoordinateLabelInput) -> str:
    """创建坐标标注；acad 可验证原生关联，DXF 只接受显式非关联静态标注。"""
    try:
        return _ok({"ok": True, **_get_backend().insert_coordinate_label(
            **params.model_dump(mode="python", exclude={"semantic"})
        )})
    except Exception as e:
        return _fail(e)


class InsertElevationLabelInput(SemanticToolInput):
    target_point: List[float] = Field(min_length=2, max_length=3, description="被标注点的 WCS [x,y] 或 [x,y,z]；二维输入补 Z=0")
    target_handle: Optional[str] = Field(default=None, min_length=1, max_length=40, description="关联标注的目标实体十进制句柄；静态标注可为 null")
    elevation_source: str = Field(default="auto", min_length=1, max_length=80, description="标高来源属性选择；auto 由支持的目标类型确定，不能臆造来源")
    display_unit: Literal["m", "mm"] = Field(default="m", description="标注显示单位；m 以毫米值乘 0.001，mm 保持原数值")
    precision: int = Field(default=3, ge=0, le=8, description="显示小数位数，不代表工程计算精度")
    suppress_trailing_zeros: bool = Field(default=False, description="是否省略数值末尾无意义的零")
    associative: bool = Field(default=True, description="是否建立原生关联；关联字段仅 acad 支持，DXF 只支持显式静态方式")
    block_name: str = Field(default="CAD_MCP_ELEV_LABEL", min_length=1, max_length=255, description="块定义名称；坐标/标高标注使用该名称创建或引用相应定义")
    layer: str = Field(default="ANNO-ELEV", min_length=1, max_length=255, description="目标图层名称；允许 null 时沿用当前图层或工具规定的默认图层")
    text_style: Optional[str] = Field(default=None, min_length=1, max_length=255, description="已存在的文字样式名；null 时沿用当前样式")
    positive_sign: bool = Field(default=False, description="正标高是否显示加号；原生字段无法验证时拒绝关联写入")
    zero_format: str = Field(default="0.000", min_length=1, max_length=40, description="零标高的显示字符串；关联字段无法验证条件格式时拒绝写入")


@_tool(name="cad_insert_elevation_label", annotations={"title": "插入标高属性块标注",
           "readOnlyHint": False, "destructiveHint": False,
           "idempotentHint": False, "openWorldHint": False})
def cad_insert_elevation_label(params: InsertElevationLabelInput) -> str:
    """创建标高标注；保留显示格式，无法验证关联字段时停止，DXF 仅支持静态方式。"""
    try:
        return _ok({"ok": True, **_get_backend().insert_elevation_label(
            **params.model_dump(mode="python", exclude={"semantic"})
        )})
    except Exception as e:
        return _fail(e)


class CreateOrUpdateCtbInput(ToolInput):
    name: str = Field(min_length=5, max_length=255, description="待创建或更新的资源名称，须符合后端命名规则")
    target_directory: str = Field(min_length=1, max_length=2000, description="CTB 输出目录完整路径；该能力当前可能返回 UNSUPPORTED_OPERATION")
    color_policy: Literal["all_black"] = Field(default="all_black", description="打印颜色策略，使用枚举允许的原色或黑色方式")
    use_object_lineweight: bool = Field(default=True, description="是否沿用对象线宽")
    grayscale: bool = Field(default=False, description="是否灰度打印")
    replace: bool = Field(default=False, description="是否允许替换同名资源；默认保留已有资源")
    dry_run: bool = Field(default=True, description="true 只预检或返回计划，false 才正式执行；预览不保证原生操作或资源必定可用")


@_tool(name="cad_create_or_update_ctb", annotations={"title": "检查 CTB 创建请求",
           "readOnlyHint": False, "destructiveHint": True,
           "idempotentHint": True, "openWorldHint": True})
def cad_create_or_update_ctb(params: CreateOrUpdateCtbInput) -> str:
    """预检 CTB 输出计划；当前无法可靠自动生成时返回 UNSUPPORTED_OPERATION，不创建伪文件。"""
    try:
        return _ok({"ok": True, **_get_backend().create_or_update_ctb(
            **params.model_dump(mode="python", exclude={"semantic"})
        )})
    except Exception as e:
        return _fail(e)
