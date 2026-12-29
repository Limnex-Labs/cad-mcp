"""会话后端与 AutoCAD 操作锁。"""

import sys
from typing import Any
from cad_mcp.config import Settings
from cad_mcp.core.runtime import UnsupportedModeError, failure_json, success_json
from cad_mcp.drawing.document import CadDocument


class _AcadLockProxy:
    """acad 后端锁代理：所有公开方法调用期间持有"操作级锁"，结束自动释放。

    让 Claude Code / Codex 等多个客户端都能操作同一个 AutoCAD，只是**交替进行**：
    谁调用工具谁短暂持锁，做完立刻还，不会把任何一方锁死。
    锁的获取/释放由本代理在方法调用前后自动完成，工具函数无需改动。
    dxf 模式不经此代理（不碰 AutoCAD，无需锁）。
    """

    # Property edits and native fillet/chamfer/extend own undo groups after preflight.
    # followed by U could otherwise undo the preceding successful operation.
    _MUTATING_METHODS = {
        "create_layer", "set_layer_props", "set_active_layer",
        "create_or_update_textstyle", "create_or_update_dimstyle",
        "set_linetype_scale", "set_linetype_settings",
        "draw_line", "draw_rectangle", "draw_circle", "draw_arc",
        "draw_polyline", "draw_mline", "draw_text", "draw_mtext", "trim",
        "draw_dimension", "draw_dimension_at", "draw_angular_dimension",
        "draw_radius_dimension", "draw_diameter_dimension", "draw_hatch", "draw_centerline",
        "fill_closed_boundary_solid",
        "make_block", "insert_block", "draw_title_block", "draw_table",
        "delete_entity", "move_entity", "copy_entity", "rotate_entity",
        "mirror_entity", "array_rect", "array_polar", "offset", "copy_linear",
        "explode", "join_polyline",
        "apply_operation_plan", "set_entity_metadata",
        "create_layout", "insert_template_sheet", "fill_template_fields",
        "fill_template_table", "create_viewport", "configure_layout_plot",
        "set_drawing_settings", "convert_plot_style_mode",
        "rename_layer", "delete_layer", "rename_layout", "delete_layout",
        "create_or_update_page_setup", "create_or_update_attribute_block",
        "set_block_attributes", "bind_block_attribute_field",
        "import_block_definitions", "export_block_library",
        "insert_coordinate_label", "insert_elevation_label",
        "create_or_update_ctb", "apply_dwt_profile",
    }

    # health 是连接诊断与恢复入口。若旧 COM 引用已经失效，先执行普通操作的
    # 空闲检查会把 health 本身挡在重连逻辑之外；因此仅 health 跳过该检查。
    # 单实例锁仍照常获取，其他所有公开操作也仍必须先确认 AutoCAD 空闲。
    _READINESS_EXEMPT_METHODS = {"health"}

    def __init__(self, backend):
        object.__setattr__(self, "_b", backend)

    def __getattr__(self, name):
        attr = getattr(self._b, name)
        if callable(attr) and not name.startswith("_"):
            def locked(*args, **kwargs):
                self._b._acquire_autocad_lock()
                undo_started = False
                try:
                    if name not in self._READINESS_EXEMPT_METHODS:
                        self._b._wait_operation_ready()
                    if name in self._MUTATING_METHODS and kwargs.get("dry_run") is not True:
                        guard = getattr(self._b, "_guard_compatibility_write", None)
                        if guard and getattr(self._b.doc, "_obj", None) is not None:
                            return guard(attr, *args, **kwargs)
                        undo_started = self._b._begin_undo()
                    result = attr(*args, **kwargs)
                    self._b._commit_undo(undo_started)
                    return result
                except Exception as exc:
                    if getattr(exc, "rollback_status", None) == "failed_or_unverified":
                        self._b._semantic_write_blocked = True
                    try:
                        self._b._rollback_undo(undo_started)
                    except Exception:
                        pass
                    if undo_started:
                        try:
                            # U returning normally is not a state comparison.
                            # Verified transactions own their snapshot outside
                            # this compatibility proxy; other failures stop writes.
                            exc.rollback_status = "failed_or_unverified"
                        except Exception:
                            pass
                    raise
                finally:
                    self._b._release_autocad_lock()
            return locked
        return attr


def _create_backend(mode: str):
    """按模式创建绘图后端：acad=默认模式，直接操控本地 AutoCAD；dxf=文件模式，无需 CAD。"""
    if mode == "acad":
        try:
            from cad_mcp.drawing.autocad import AcadBackend
        except (ImportError, OSError) as exc:
            raise UnsupportedModeError("无法加载 AutoCAD 组件，请检查 Windows 和 pywin32 环境") from exc
        return _AcadLockProxy(AcadBackend(_settings().drawings_dir))
    return CadDocument(_settings().drawings_dir)


def _raw_backend(backend):
    return getattr(backend, "_b", backend)


def _detect_mode(backend) -> str:
    native = sys.modules.get("cad_mcp.drawing.autocad")
    return "acad" if native and isinstance(_raw_backend(backend), native.AcadBackend) else "dxf"


def _backend_has_open_drawing(backend) -> bool:
    return getattr(_raw_backend(backend), "doc", None) is not None


def _ok(payload) -> str:
    """统一成功响应（JSON 文本，便于 AI 解析）。"""
    return success_json(payload)


def _fail(e: Exception) -> str:
    """统一错误响应。"""
    operation = sys._getframe(1).f_code.co_name
    return failure_json(e, operation)


def _settings() -> Settings:
    from cad_mcp import server

    return server._SETTINGS


def _get_backend() -> Any:
    from cad_mcp import server

    return server._get_backend()


def _backend_mode(backend: Any) -> str:
    from cad_mcp import server

    return server._backend_mode(backend)
