"""AutoCAD 图元查询、编辑与批量操作。"""

import math
import pythoncom
from typing import Any, Dict, List, Optional
from cad_mcp.core.geometry import validate_bulk_creation
from cad_mcp.core.runtime import CadMcpError
from cad_mcp.drawing.com_read import bounding_box


class AcadEditingMixin:
    """AutoCAD 图元查询、编辑与批量操作。"""

    # ---------- 查询 / 修改 ----------

    def preview_region(self, **kwargs) -> Dict[str, Any]:
        """临时导出当前文档后渲染局部图像，不另存或调整视图。"""
        from cad_mcp.drawing.preview import preview_acad_region
        self._check_doc()
        return preview_acad_region(self, **kwargs)

    def get_entity_properties(self, handle: str) -> Dict[str, Any]:
        """读取模型空间实体属性及可编辑字段。"""
        from cad_mcp.drawing.entity_properties import get_entity_properties
        return get_entity_properties(self, handle, "acad")

    def edit_entity_properties(self, handle: str, properties: Dict[str, Any],
                               *, dry_run: bool = True) -> Dict[str, Any]:
        """先预检，按白名单修改实体并回读验证；默认零写入预览。"""
        from cad_mcp.drawing.entity_properties import edit_entity_properties
        return edit_entity_properties(self, handle, properties, dry_run=dry_run, mode="acad")

    def chamfer(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """预检后调用原生 CHAMFER；本方法自行管理撤销组，预览不写入。"""
        from cad_mcp.drawing.chamfer import chamfer
        return chamfer(self, payload)

    def extend_entity(self, subject_handle: str, boundary_handles: List[str], endpoint: str,
                      *, extend_edges: bool = False, dry_run: bool = True) -> Dict[str, Any]:
        """通过原生 EXTEND 延伸指定一端，预检后建立独立撤销组并验证结果。"""
        from cad_mcp.drawing.native_extend import extend_native
        return extend_native(self, subject_handle, boundary_handles, endpoint,
                             extend_edges=extend_edges, dry_run=dry_run)

    def _find(self, handle: str) -> Any | None:
        """按句柄（十进制字符串）在模型空间查找图元。"""
        from cad_mcp.drawing.autocad import _ComRetryProxy, _raise_scan_transport_error

        try:
            target = int(handle)
        except (ValueError, TypeError):
            return None
        if target <= 0:
            return None
        try:
            entity = self.doc.HandleToObject(format(target, "X"))
            if entity is None or int(entity.Handle, 16) != target:
                return None
            if int(entity.OwnerID) != int(self.msp.ObjectID):
                return None
            owner = _ComRetryProxy._unwrap(entity.Document)
            current = _ComRetryProxy._unwrap(self.doc)
            if owner is current or owner._oleobj_ == current._oleobj_:
                return entity
            return None
        except (AttributeError, pythoncom.com_error) as exc:
            # 旧版接口可能缺少归属字段，回到已绑定的模型空间逐项确认。
            _raise_scan_transport_error(exc)
        for i in range(self.msp.Count):
            self._scan_checkpoint(i)
            e = self.msp.Item(i)
            if int(e.Handle, 16) == target:
                return e
        return None

    def list_entities(self, layer: Optional[str] = None,
                      offset: int = 0, limit: int = 100) -> str:
        self._check_doc()
        if offset < 0 or not 1 <= limit <= 500:
            raise ValueError("offset 必须大于等于 0，limit 必须在 1 到 500 之间")
        rows = []
        has_more = False
        start = 0 if layer else offset
        matched = start
        for i in range(start, self.msp.Count):
            self._scan_checkpoint(i - start)
            e = self.msp.Item(i)
            if layer and e.Layer != layer:
                continue
            if matched < offset:
                matched += 1
                continue
            if len(rows) >= limit:
                has_more = True
                break
            rows.append(f"{self._handle_str(e.Handle)} | {e.EntityName} | 图层:{e.Layer}")
            matched += 1
        if not rows:
            return ("图纸为空" if offset == 0 and layer is None else
                    f"从 offset={offset} 起没有匹配图元")
        note = (f"\n[分页] offset={offset}，返回 {len(rows)} 条"
                + (f"；后面还有数据，请用 offset={offset + len(rows)} 继续" if has_more else "；已到末页"))
        return "\n".join(rows) + note

    def delete_entity(self, handle: str) -> str:
        self._check_doc()
        e = self._find(handle)
        if e is None:
            raise CadMcpError(f"未找到句柄为 {handle} 的图元", code="NOT_FOUND",
                              hint="重新查询模型空间实体并核对十进制句柄")
        kind, layer = e.EntityName, e.Layer
        e.Delete()
        return f"已删除 {kind}（句柄 {handle}，图层 {layer}）"

    def move_entity(self, handle: str, dx: float, dy: float) -> str:
        from cad_mcp.drawing.autocad import _pt

        self._check_doc()
        e = self._find(handle)
        if e is None:
            raise CadMcpError(f"未找到句柄为 {handle} 的图元", code="NOT_FOUND",
                              hint="重新查询模型空间实体并核对十进制句柄")
        e.Move(_pt(0, 0, 0), _pt(dx, dy, 0))
        return f"已移动图元 {handle}，位移 ({dx}, {dy})"

    def copy_entity(self, handle: str, dx: float, dy: float) -> Dict[str, Any]:
        """复制图元并偏移 (dx, dy)，返回新副本句柄。原图元保持不变。"""
        from cad_mcp.drawing.autocad import _pt

        self._check_doc()
        e = self._find(handle)
        if e is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        new_e = e.Copy()
        new_e.Move(_pt(0, 0, 0), _pt(dx, dy, 0))
        return {"type": e.EntityName, "handle": self._handle_str(new_e.Handle),
                "layer": new_e.Layer, "copied_from": handle}

    def _copy_and_move(self, e, dx: float, dy: float):
        """复制单个图元并平移，返回新句柄。"""
        from cad_mcp.drawing.autocad import _pt

        new_e = e.Copy()
        new_e.Move(_pt(0, 0, 0), _pt(dx, dy, 0))
        return self._handle_str(new_e.Handle)

    def _batch_sources(self, handles: list[str]) -> list[Any]:
        sources = []
        for handle in handles:
            entity = self._find(handle)
            if entity is None:
                raise ValueError(f"未找到模型空间图元: {handle}")
            sources.append(entity)
        return sources

    def array_rect(self, handles: List[str], rows: int, cols: int,
                   row_spacing: float, col_spacing: float) -> str:
        """矩形阵列：每个原件只调用一次 AutoCAD 原生 ArrayRectangular。"""
        self._check_doc()
        if rows < 1 or cols < 1:
            raise ValueError("行数、列数至少为 1")
        if rows == 1 and cols == 1:
            raise ValueError("1 行 1 列没有阵列意义，请至少 2 行或 2 列")
        validate_bulk_creation(len(handles), rows * cols - 1, "矩形阵列")
        if row_spacing == 0 and rows > 1:
            raise ValueError("多行时行距不能为 0")
        if col_spacing == 0 and cols > 1:
            raise ValueError("多列时列距不能为 0")
        source_count = 0
        for e in self._batch_sources(handles):
            e.ArrayRectangular(rows, cols, 1, row_spacing, col_spacing, 1.0)
            source_count += 1
            self._yield_com()
        if source_count == 0:
            raise ValueError("没有找到可阵列的图元")
        created = source_count * (rows * cols - 1)
        return (f"已用 AutoCAD 原生阵列将 {source_count} 个图元排为 {rows} 行 × {cols} 列"
                f"（行距 {row_spacing}，列距 {col_spacing}），新增 {created} 个副本")

    def array_polar(self, handles: List[str], cx: float, cy: float,
                    count: int, total_angle: float = 360) -> str:
        """环形阵列：每个原件只调用一次 AutoCAD 原生 ArrayPolar。"""
        from cad_mcp.drawing.autocad import _pt

        self._check_doc()
        if count < 2:
            raise ValueError("环形阵列数量至少 2 个")
        validate_bulk_creation(len(handles), count - 1, "环形阵列")
        if count == 2 and total_angle >= 360:
            total_angle = 180
        source_count = 0
        for e in self._batch_sources(handles):
            e.ArrayPolar(count, math.radians(total_angle), _pt(cx, cy))
            source_count += 1
            self._yield_com()
        if source_count == 0:
            raise ValueError("没有找到可阵列的图元")
        created = source_count * (count - 1)
        return (f"已用 AutoCAD 原生阵列将 {source_count} 个图元绕 ({cx}, {cy}) 均布 {count} 个"
                f"（总角 {total_angle}°），新增 {created} 个副本")

    def copy_linear(self, handles: List[str], dx: float, dy: float, copies: int) -> str:
        """线性复制；单轴使用原生阵列，斜向复制分段让出消息泵。"""
        self._check_doc()
        if copies < 1:
            raise ValueError("份数至少为 1")
        validate_bulk_creation(len(handles), copies, "线性复制")
        if dx == 0 and dy == 0:
            raise ValueError("位移 (dx, dy) 不能同时为 0")
        source_count = 0
        for e in self._batch_sources(handles):
            if dx == 0:
                e.ArrayRectangular(copies + 1, 1, 1, dy, 1.0, 1.0)
            elif dy == 0:
                e.ArrayRectangular(1, copies + 1, 1, 1.0, dx, 1.0)
            else:
                for i in range(1, copies + 1):
                    self._copy_and_move(e, dx * i, dy * i)
                    if i % 8 == 0:
                        self._yield_com()
            source_count += 1
            self._yield_com()
        if source_count == 0:
            raise ValueError("没有找到可复制的图元")
        created = source_count * copies
        mode = "AutoCAD 原生单轴阵列" if dx == 0 or dy == 0 else "受控斜向复制"
        return (f"已用{mode}复制 {source_count} 个图元 × {copies} 份"
                f"（位移 {dx},{dy}），新增 {created} 个副本")

    def offset(self, handle: str, distance: float) -> Dict[str, Any]:
        """调用 AutoCAD 曲线对象原生 Offset；保留源图元并返回新句柄。"""
        self._check_doc()
        if abs(distance) <= 1e-12:
            raise ValueError("偏移距离不能为 0")
        source = self._find(handle)
        if source is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        source_type = str(source.EntityName)
        offset_method = getattr(source, "Offset", None)
        if not callable(offset_method):
            raise ValueError(
                f"图元类型 {source_type} 不支持 AutoCAD 原生 OFFSET；"
                "常见支持类型为 LINE / ARC / CIRCLE / ELLIPSE / POLYLINE / SPLINE / XLINE")
        result = offset_method(float(distance))
        created = list(result) if result is not None else []
        if not created:
            raise RuntimeError(f"{source_type} 偏移后没有生成图元")
        return {
            "source_handle": handle,
            "source_type": source_type,
            "distance": distance,
            "source_retained": True,
            "entities": [self._entity_summary(entity) for entity in created],
        }

    def rotate_entity(self, handle: str, base_x: float, base_y: float, angle: float) -> str:
        """旋转图元：绕基点 (base_x, base_y) 逆时针 angle 度。"""
        from cad_mcp.drawing.autocad import _pt

        self._check_doc()
        e = self._find(handle)
        if e is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        e.Rotate(_pt(base_x, base_y), math.radians(angle))
        return f"已旋转图元 {handle}，绕 ({base_x}, {base_y}) 逆时针 {angle}°"

    def mirror_entity(self, handle: str, x1: float, y1: float, x2: float, y2: float) -> str:
        """镜像图元：关于直线 (x1,y1)-(x2,y2) 镜像。"""
        from cad_mcp.drawing.autocad import _pt

        self._check_doc()
        e = self._find(handle)
        if e is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        if (x1, y1) == (x2, y2):
            raise ValueError("镜像线两端点重合")
        clone = e.Mirror(_pt(x1, y1), _pt(x2, y2))
        if clone is None or int(clone.Handle, 16) == int(e.Handle, 16) or self._find(self._handle_str(clone.Handle)) is None:
            raise RuntimeError("无法核实镜像副本")
        return f"已镜像图元 {handle}（镜像线 {x1},{y1} - {x2},{y2}）"

    def query_entities(self, layer: Optional[str] = None,
                       entity_type: Optional[str] = None,
                       offset: int = 0, limit: int = 50,
                       include_bounds: bool = False) -> Dict[str, Any]:
        """从模型空间索引 offset 开始分页查询，达到 limit 后立即停止 COM 扫描。"""
        from cad_mcp.drawing.autocad import _raise_scan_transport_error

        self._check_doc()
        total = int(self.msp.Count)
        wanted = entity_type.lower() if entity_type else None
        rows = []
        i = min(offset, total)
        while i < total and len(rows) < limit:
            self._scan_checkpoint(i - offset)
            e = self.msp.Item(i)
            kind = str(e.EntityName)
            entity_layer = str(e.Layer)
            if ((not layer or entity_layer == layer)
                    and (not wanted or kind.lower() == wanted
                         or kind.lower().removeprefix("acdb") == wanted.removeprefix("acdb"))):
                row = {
                    "index": i,
                    "handle": self._handle_str(e.Handle),
                    "type": kind,
                    "layer": entity_layer,
                }
                if include_bounds:
                    try:
                        mn, mx = bounding_box(e)
                        row["bounds"] = {
                            "min": [float(mn[0]), float(mn[1])],
                            "max": [float(mx[0]), float(mx[1])],
                        }
                    except Exception as exc:
                        _raise_scan_transport_error(exc)
                        row["bounds"] = None
                rows.append(row)
            i += 1
        return {
            "entities": rows,
            "offset": offset,
            "limit": limit,
            "modelspace_count": total,
            "next_offset": i if i < total else None,
            "scanned": max(i - offset, 0),
        }
