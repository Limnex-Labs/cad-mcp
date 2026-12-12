"""CLI 和 MCP 服务共用的工具预设，所有组合均使用显式允许列表。"""

from collections.abc import Iterable


def _names(names: str) -> frozenset[str]:
    return frozenset("cad_" + name for name in names.split())


_INSPECT = _names("""
    health switch_mode open_drawing list_drawings activate_drawing
    get_drawing_info get_drawing_settings get_geometry_extents
    list_entities query_entities get_entity_properties check_drawing
    get_entity_semantics check_semantics list_managed_entities
    list_layers_detailed list_textstyles list_dimstyles get_drafting_environment
""")
_WORK = _INSPECT | _names("""
    new_drawing save_drawing save_as close_drawing preview_region
    register_semantic_object regen
""")
_PLOT_INFO = _names("""
    list_layouts_detailed get_plot_environment list_page_setups evaluate_viewport_fit
    inspect_template_drawing load_template_manifest verify_template_manifest
    evaluate_template_sheet_scales preview_sheet_layout validate_sheet_layout
    preview_dwt_profile validate_dwt_profile
""")
_MODEL = _names("""
    load_drafting_profile list_drafting_profiles load_environment_rule_set
    list_environment_rule_sets validate_environment_model preview_environment_drawing
""")
PRESETS: dict[str, frozenset[str]] = {
    "basic": _WORK | _names("""
        create_layer set_layer_props set_active_layer create_or_update_textstyle
        create_or_update_dimstyle set_linetype_settings set_linetype_scale
        draw_line draw_rectangle draw_circle draw_arc draw_polyline draw_mline draw_centerline
        draw_text draw_mtext draw_table draw_hatch fill_closed_boundary_solid
        draw_dimension draw_dimension_at draw_angular_dimension draw_radius_dimension
        draw_diameter_dimension trim extend fillet chamfer offset explode join_polyline
        edit_entity_properties delete_entity move_entity copy_entity rotate_entity mirror_entity
        array_rect array_polar copy_linear make_block insert_block
    """),
    "engineering": _WORK | _MODEL | _names("""
        apply_environment_drawing insert_coordinate_label insert_elevation_label
        create_layer set_active_layer draw_line draw_polyline draw_circle draw_text draw_mtext
        draw_dimension draw_table insert_block edit_entity_properties set_block_attributes
        inspect_block_library audit_block_definition import_block_definitions
        preview_dwt_profile apply_dwt_profile validate_dwt_profile
    """),
    "layout": _WORK | _PLOT_INFO | _names("""
        clone_template_drawing draw_title_block create_layout rename_layout delete_layout
        insert_template_sheet fill_template_fields apply_sheet_layout create_viewport
        configure_layout_plot create_or_update_page_setup publish_layout_pdf export_pdf
        create_or_update_ctb convert_plot_style_mode set_drawing_settings apply_dwt_profile
        inspect_block_library import_block_definitions insert_block set_block_attributes
        bind_block_attribute_field
    """),
    "review": _INSPECT | _PLOT_INFO | _MODEL | _names("inspect_block_library audit_block_definition"),
}
TOOLSETS = ("all", "webcodex", *PRESETS)


def select_tools(requested: str, available: Iterable[str]) -> frozenset[str]:
    """解析预设并核对已注册工具。

    Args:
        requested: 预设名，空字符串等同于 all。
        available: 注册表中的原始工具名称。

    Returns:
        直接暴露的原始工具名。网关模式仅暴露网关，返回空集。

    Raises:
        ValueError: 预设未知或注册表缺少必需工具。
    """
    name = requested.strip().casefold() or "all"
    if name == "all":
        return frozenset(available)
    if name == "webcodex":
        return frozenset()
    if name not in PRESETS:
        raise ValueError(f"CAD_MCP_TOOLSET={name!r} 无效，可选值为 {', '.join(TOOLSETS)}")
    missing = PRESETS[name].difference(available)
    if missing:
        raise ValueError(f"{name} 预设缺少工具 {sorted(missing)}")
    return PRESETS[name]
