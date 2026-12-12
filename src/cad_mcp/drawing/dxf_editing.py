"""DXF 图元查询、编辑与批量操作。"""

import math
from ezdxf import bbox
from ezdxf.math import offset_vertices_2d
from typing import Any, Dict, List, Optional
from cad_mcp.core.geometry import validate_bulk_creation
from cad_mcp.core.runtime import CadMcpError


class DxfEditingMixin:
    """DXF 图元查询、编辑与批量操作。"""

    # ---------- 查询 / 修改 ----------

    def preview_region(self, **kwargs) -> Dict[str, Any]:
        """对当前内存文档生成局部图像，不保存图纸。"""
        from cad_mcp.drawing.preview import render_region
        self._check_doc()
        return render_region(self.doc, mode="dxf", **kwargs)

    def get_entity_properties(self, handle: str) -> Dict[str, Any]:
        """读取模型空间实体属性及可编辑字段。"""
        from cad_mcp.drawing.entity_properties import get_entity_properties
        return get_entity_properties(self, handle, "dxf")

    def edit_entity_properties(self, handle: str, properties: Dict[str, Any],
                               *, dry_run: bool = True) -> Dict[str, Any]:
        """先预检，按白名单修改实体并回读验证；默认零写入预览。"""
        from cad_mcp.drawing.entity_properties import edit_entity_properties
        return edit_entity_properties(self, handle, properties, dry_run=dry_run, mode="dxf")

    def list_entities(self, layer: Optional[str] = None,
                      offset: int = 0, limit: int = 100) -> str:
        """分页列出图元。句柄统一为十进制。"""
        self._check_doc()
        if offset < 0 or not 1 <= limit <= 500:
            raise ValueError("offset 必须大于等于 0，limit 必须在 1 到 500 之间")
        rows = []
        matched = 0
        has_more = False
        for e in self.msp:
            if layer and e.dxf.layer != layer:
                continue
            if matched < offset:
                matched += 1
                continue
            if len(rows) >= limit:
                has_more = True
                break
            rows.append(f"{self._handle_str(e.dxf.handle)} | {e.dxftype()} | 图层:{e.dxf.layer}")
            matched += 1
        if not rows:
            return ("图纸为空" if offset == 0 and layer is None else
                    f"从 offset={offset} 起没有匹配图元")
        note = (f"\n[分页] offset={offset}，返回 {len(rows)} 条"
                + (f"；后面还有数据，请用 offset={offset + len(rows)} 继续" if has_more else "；已到末页"))
        return "\n".join(rows) + note

    def _get_entity(self, handle: str) -> Any | None:
        """普通操作只能访问当前模型空间的顶层图元。"""
        entity = self._lookup_entity(handle)
        if entity is not None and entity.dxf.get("owner") != self.msp.layout_key:
            raise ValueError("仅支持模型空间实体，不支持块定义、纸空间或非图形对象")
        return entity

    def _require_entity(self, handle: str) -> Any:
        entity = self._get_entity(handle)
        if entity is None:
            raise CadMcpError(f"未找到句柄为 {handle} 的图元", code="NOT_FOUND",
                              hint="重新查询模型空间实体并核对十进制句柄")
        return entity

    def _lookup_entity(self, handle: str) -> Any | None:
        """按句柄（十进制字符串）从文档实体库取图元。

        ezdxf 实体库的键是十六进制字符串，故查找时把十进制句柄转回十六进制。
        """
        if self.doc is None:
            return None
        try:
            hex_key = format(int(handle), "X")   # 十进制 → 十六进制大写
            entity = self.doc.entitydb.get(hex_key)
            if entity is not None and not entity.is_alive:
                return None
            return entity
        except (ValueError, KeyError):
            return None

    def delete_entity(self, handle: str) -> str:
        """按句柄删除图元。"""
        self._check_doc()
        e = self._require_entity(handle)
        kind, layer = e.dxftype(), e.dxf.layer
        self.msp.delete_entity(e)
        return f"已删除 {kind}（句柄 {handle}，图层 {layer}）"

    def move_entity(self, handle: str, dx: float, dy: float) -> str:
        """按句柄移动图元（位移 dx, dy）。"""
        self._check_doc()
        e = self._require_entity(handle)
        e.translate(dx, dy, 0)
        return f"已移动图元 {handle}，位移 ({dx}, {dy})"

    def copy_entity(self, handle: str, dx: float, dy: float) -> Dict[str, Any]:
        """复制图元并偏移 (dx, dy)，返回新副本句柄。原图元保持不变。"""
        self._check_doc()
        e = self._require_entity(handle)
        new_e = e.copy()                 # ezdxf 的 copy() 返回独立副本（不挂任何容器）
        new_e.dxf.layer = e.dxf.layer
        self.msp.add_entity(new_e)       # 加入模型空间并分配新句柄
        try:
            new_e.translate(dx, dy, 0)
        except NotImplementedError:
            self.msp.delete_entity(new_e)
            raise ValueError(f"图元类型 {e.dxftype()} 暂不支持复制平移")
        return {"type": e.dxftype(), "handle": self._handle_str(new_e.dxf.handle),
                "layer": new_e.dxf.layer, "copied_from": handle}

    def _copy_and_translate(self, e, dx: float, dy: float):
        """复制单个图元并平移，返回新句柄；平移失败（类型不支持）则返回 None。"""
        new_e = None
        try:
            new_e = e.copy()
            new_e.dxf.layer = e.dxf.layer
            self.msp.add_entity(new_e)
            new_e.translate(dx, dy, 0)
        except NotImplementedError:
            if new_e is not None and new_e.is_alive and new_e.dxf.owner == self.msp.layout_key:
                self.msp.delete_entity(new_e)
            return None
        return self._handle_str(new_e.dxf.handle)

    def array_rect(self, handles: List[str], rows: int, cols: int,
                   row_spacing: float, col_spacing: float) -> str:
        """矩形阵列：把指定图元按 rows 行 × cols 列复制，原件保留在第 0 行第 0 列。

        row_spacing 为行间距（Y 方向），col_spacing 为列间距（X 方向）。
        返回新副本句柄数。
        """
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
        created = []
        sources = [self._require_entity(h) for h in handles]
        for e in sources:
            for r in range(rows):
                for c in range(cols):
                    if r == 0 and c == 0:
                        continue            # 原件位置，不重复复制
                    h2 = self._copy_and_translate(e, c * col_spacing, r * row_spacing)
                    if h2 is not None:
                        created.append(h2)
        if not created:
            raise ValueError("没有找到可阵列的图元")
        return (f"已阵列 {len(handles)} 个图元为 {rows} 行 × {cols} 列"
                f"（行距 {row_spacing}，列距 {col_spacing}），新增 {len(created)} 个副本")

    def array_polar(self, handles: List[str], cx: float, cy: float,
                    count: int, total_angle: float = 360) -> str:
        """环形阵列：把指定图元绕圆心 (cx, cy) 均布复制 count 个，原件保留在第 0 个。

        total_angle=360 时整圈均布（相邻夹角 = 360/count）；
        部分角度（如 90）时按 count-1 等分分布在该角内。
        """
        self._check_doc()
        if count < 2:
            raise ValueError("环形阵列数量至少 2 个")
        validate_bulk_creation(len(handles), count - 1, "环形阵列")
        if count == 2 and total_angle >= 360:
            total_angle = 180                # 2 个整圈会重合，按半圈处理更合理
        full = total_angle >= 359.999
        created = []
        sources = [self._require_entity(h) for h in handles]
        for e in sources:
            for i in range(1, count):
                ang = i * (total_angle / count if full else total_angle / (count - 1))
                rad = math.radians(ang)
                try:
                    new_e = e.copy()
                    new_e.dxf.layer = e.dxf.layer
                    self.msp.add_entity(new_e)
                except Exception:
                    continue
                from ezdxf.math import Matrix44
                m = (Matrix44.translate(cx, cy, 0) *
                     Matrix44.z_rotate(rad) *
                     Matrix44.translate(-cx, -cy, 0))
                try:
                    new_e.transform(m)
                except NotImplementedError:
                    self.msp.delete_entity(new_e)
                    continue
                created.append(self._handle_str(new_e.dxf.handle))
        if not created:
            raise ValueError("没有找到可阵列的图元")
        return (f"已环形阵列 {len(handles)} 个图元绕 ({cx}, {cy}) 均布 {count} 个"
                f"（总角 {total_angle}°），新增 {len(created)} 个副本")

    def copy_linear(self, handles: List[str], dx: float, dy: float, copies: int) -> str:
        """线性复制：把指定图元按位移 (dx, dy) 等间距复制 copies 份。

        第 i 份偏移 (dx*i, dy*i)，原件保留。适合多排隔墙、等距布管等。
        """
        self._check_doc()
        if copies < 1:
            raise ValueError("份数至少为 1")
        validate_bulk_creation(len(handles), copies, "线性复制")
        if dx == 0 and dy == 0:
            raise ValueError("位移 (dx, dy) 不能同时为 0")
        created = []
        sources = [self._require_entity(h) for h in handles]
        for e in sources:
            for i in range(1, copies + 1):
                h2 = self._copy_and_translate(e, dx * i, dy * i)
                if h2 is not None:
                    created.append(h2)
        if not created:
            raise ValueError("没有找到可复制的图元")
        return (f"已线性复制 {len(handles)} 个图元 × {copies} 份"
                f"（位移 {dx},{dy}），新增 {len(created)} 个副本")

    def offset(self, handle: str, distance: float) -> Dict[str, Any]:
        """按曲线自身方向做真正的几何偏移；保留源图元。"""
        self._check_doc()
        if abs(distance) <= 1e-12:
            raise ValueError("偏移距离不能为 0")
        source = self._get_entity(handle)
        if source is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        kind = source.dxftype()
        layer = str(source.dxf.layer)
        created = []

        if kind == "LINE":
            start = source.dxf.start
            end = source.dxf.end
            dx = float(end.x - start.x)
            dy = float(end.y - start.y)
            length = math.hypot(dx, dy)
            if length <= 1e-12:
                raise ValueError("零长度 LINE 不能偏移")
            ox, oy = -dy / length * distance, dx / length * distance
            created.append(self.msp.add_line(
                (float(start.x) + ox, float(start.y) + oy),
                (float(end.x) + ox, float(end.y) + oy),
                dxfattribs={"layer": layer},
            ))
        elif kind in ("CIRCLE", "ARC"):
            radius = float(source.dxf.radius) + distance
            if radius <= 1e-12:
                raise ValueError("偏移后半径必须大于 0")
            center = source.dxf.center
            if kind == "CIRCLE":
                created.append(self.msp.add_circle(
                    (float(center.x), float(center.y)), radius,
                    dxfattribs={"layer": layer},
                ))
            else:
                created.append(self.msp.add_arc(
                    (float(center.x), float(center.y)), radius,
                    start_angle=float(source.dxf.start_angle),
                    end_angle=float(source.dxf.end_angle),
                    dxfattribs={"layer": layer},
                ))
        elif kind in ("LWPOLYLINE", "POLYLINE"):
            part, closed = self._polyline_part(source)
            if any(abs(vertex[2]) > 1e-12 for vertex in part):
                raise ValueError("DXF 后端暂不支持含圆弧段的多段线偏移；acad 模式可调用 AutoCAD 原生 OFFSET")
            points = [(vertex[0], vertex[1]) for vertex in part]
            offset_distance = distance
            if closed:
                signed_area = sum(
                    points[i][0] * points[(i + 1) % len(points)][1]
                    - points[(i + 1) % len(points)][0] * points[i][1]
                    for i in range(len(points))
                ) / 2.0
                if abs(signed_area) <= 1e-12:
                    raise ValueError("零面积闭合多段线不能确定内外偏移方向")
                # offset_vertices_2d 的正值始终向路径左侧；公开接口中闭合曲线正值表示向外。
                offset_distance = -distance if signed_area > 0 else distance
            offset_points = [(float(p.x), float(p.y))
                             for p in offset_vertices_2d(points, offset_distance, closed=closed)]
            created.append(self.msp.add_lwpolyline(
                offset_points,
                close=closed,
                dxfattribs={"layer": layer},
            ))
        else:
            raise ValueError(
                f"DXF 后端不支持 {kind} 偏移；支持 LINE / CIRCLE / ARC / "
                "直线段 LWPOLYLINE / 2D POLYLINE，更多类型请切换 acad 模式")

        return {
            "source_handle": handle,
            "source_type": kind,
            "distance": distance,
            "source_retained": True,
            "entities": [self._entity_summary(entity) for entity in created],
        }

    def rotate_entity(self, handle: str, base_x: float, base_y: float, angle: float) -> str:
        """旋转图元：绕基点 (base_x, base_y) 逆时针旋转 angle 度。"""
        self._check_doc()
        e = self._require_entity(handle)
        from ezdxf.math import Matrix44
        # 平移到原点 → 绕 Z 旋转 → 平移回：Matrix44 列向量约定，m1*m2 表示先应用 m2
        m = (Matrix44.translate(base_x, base_y, 0) *
             Matrix44.z_rotate(math.radians(angle)) *
             Matrix44.translate(-base_x, -base_y, 0))
        try:
            e.transform(m)
        except NotImplementedError:
            raise ValueError(f"图元类型 {e.dxftype()} 暂不支持旋转")
        return f"已旋转图元 {handle}，绕 ({base_x}, {base_y}) 逆时针 {angle}°"

    def mirror_entity(self, handle: str, x1: float, y1: float, x2: float, y2: float) -> str:
        """镜像图元：关于直线 (x1,y1)-(x2,y2) 镜像。"""
        self._check_doc()
        e = self._require_entity(handle)
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length == 0:
            raise ValueError("镜像线两端点重合")
        ux, uy = dx / length, dy / length
        from ezdxf.math import Matrix44
        # 关于过原点方向 (ux,uy) 的直线反射矩阵（ezdxf 要求扁平 16 元素，行主序）
        ref = Matrix44([
            2 * ux * ux - 1, 2 * ux * uy, 0, 0,
            2 * ux * uy, 2 * uy * uy - 1, 0, 0,
            0, 0, 1, 0,
            0, 0, 0, 1,
        ])
        m = Matrix44.translate(x1, y1, 0) * ref * Matrix44.translate(-x1, -y1, 0)
        try:
            e.transform(m)
        except NotImplementedError:
            raise ValueError(f"图元类型 {e.dxftype()} 暂不支持镜像")
        return f"已镜像图元 {handle}（镜像线 {x1},{y1} - {x2},{y2}）"

    def query_entities(self, layer: Optional[str] = None,
                       entity_type: Optional[str] = None,
                       offset: int = 0, limit: int = 50,
                       include_bounds: bool = False) -> Dict[str, Any]:
        """从模型空间索引 offset 开始分页返回，达到 limit 后停止扫描。"""
        self._check_doc()
        entities = self.msp
        wanted_type = entity_type.upper() if entity_type else None
        matched = []
        total = len(entities)
        i = min(offset, total)
        while i < total and len(matched) < limit:
            e = entities[i]
            if not e.is_alive:
                # 第三方操作可能仅销毁实体而未从布局摘除，按存活图元重算游标。
                entities = [item for item in self.msp if item.is_alive]
                total = len(entities)
                matched.clear()
                i = min(offset, total)
                continue
            if layer and e.dxf.layer != layer:
                i += 1
                continue
            if wanted_type and e.dxftype().upper() != wanted_type:
                i += 1
                continue
            row = {
                "index": i,
                "handle": self._handle_str(e.dxf.handle),
                "type": e.dxftype(),
                "layer": e.dxf.layer,
            }
            if include_bounds:
                eb = bbox.extents([e])
                if eb.has_data:
                    row["bounds"] = {
                        "min": [float(eb.extmin.x), float(eb.extmin.y)],
                        "max": [float(eb.extmax.x), float(eb.extmax.y)],
                    }
            matched.append(row)
            i += 1
        return {
            "entities": matched,
            "offset": offset,
            "limit": limit,
            "modelspace_count": total,
            "next_offset": i if i < total else None,
            "scanned": max(i - offset, 0),
        }
