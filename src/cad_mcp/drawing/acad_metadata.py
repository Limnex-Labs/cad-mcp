"""AutoCAD 语义元数据和操作计划。"""

import hashlib
import math
import pythoncom
import win32com.client
from typing import Any, Dict, List, Optional
from cad_mcp.core.registry import (
    ManagedEntityRecord,
    XDATA_APP_NAME,
    canonical_json,
    pack_metadata,
    unpack_metadata,
)
from cad_mcp.drawing.com_read import bounding_box, out_pair


# 建块事务要求逐项可读的几何证据。不能使用允许缺项的增量同步摘要或仅靠包围盒。
_TEXT_FIELDS = ("TextString", "InsertionPoint", "Height", "Rotation", "StyleName", "Normal",
                "Alignment", "TextAlignmentPoint", "ObliqueAngle", "ScaleFactor", "Thickness",
                "Backward", "UpsideDown")
_ATTRIBUTE_FIELDS = (*_TEXT_FIELDS, "TagString", "Invisible", "Constant", "MTextAttribute")
_DIMENSION_FIELDS = ("Measurement", "Normal", "Rotation", "StyleName", "ScaleFactor",
                     "TextPosition", "TextOverride", "TextRotation", "TextHeight", "TextColor",
                     "DimensionLineColor")
_BLOCK_FIELDS = {
    "AcDbHatch": ("HatchObjectType", "HatchStyle", "PatternName", "PatternType", "PatternAngle",
                  "PatternScale", "Area", "Elevation", "Normal", "Origin", "AssociativeHatch", "NumberOfLoops"),
    "AcDbSpline": ("Degree", "Closed", "IsPeriodic", "IsRational", "ControlPoints", "Knots",
                   "NumberOfControlPoints", "NumberOfFitPoints"),
    "AcDbMline": ("Coordinates", "StyleName", "MLineScale", "Justification"),
    "AcDbRay": ("BasePoint", "DirectionVector"),
    "AcDbXline": ("BasePoint", "DirectionVector"),
    "AcDbRotatedDimension": _DIMENSION_FIELDS,
    "AcDbAlignedDimension": (*_DIMENSION_FIELDS, "ExtLine1Point", "ExtLine2Point"),
    "AcDbRadialDimension": _DIMENSION_FIELDS,
    "AcDbDiametricDimension": _DIMENSION_FIELDS,
    "AcDb2LineAngularDimension": (*_DIMENSION_FIELDS, "ExtLine1StartPoint", "ExtLine1EndPoint",
                                 "ExtLine2StartPoint", "ExtLine2EndPoint"),
    "AcDb3PointAngularDimension": (*_DIMENSION_FIELDS, "ExtLine1EndPoint", "ExtLine2EndPoint"),
    "AcDbLine": ("StartPoint", "EndPoint", "Normal", "Thickness"),
    "AcDbPolyline": ("Coordinates", "Closed", "Elevation", "Thickness", "Normal"),
    "AcDb2dPolyline": ("Coordinates", "Closed", "Elevation", "Thickness", "Normal", "Type"),
    "AcDb3dPolyline": ("Coordinates", "Closed", "Type"),
    "AcDbCircle": ("Center", "Radius", "Normal", "Thickness"),
    "AcDbArc": ("Center", "Radius", "StartAngle", "EndAngle", "Normal", "Thickness"),
    "AcDbEllipse": ("Center", "MajorAxis", "RadiusRatio", "StartParameter", "EndParameter", "Normal"),
    "AcDbPoint": ("Coordinates", "Normal", "Thickness"),
    "AcDbSolid": ("Coordinates", "Normal", "Thickness"),
    "AcDbFace": ("Coordinates",),
    "AcDbText": _TEXT_FIELDS,
    "AcDbMText": ("TextString", "InsertionPoint", "Width", "Height", "Rotation", "StyleName",
                  "Normal", "AttachmentPoint", "DrawingDirection", "LineSpacingFactor", "LineSpacingStyle"),
    "AcDbAttributeDefinition": (*_ATTRIBUTE_FIELDS, "PromptString", "Preset", "Verify"),
    "AcDbAttribute": _ATTRIBUTE_FIELDS,
    "AcDbBlockReference": ("Name", "EffectiveName", "InsertionPoint", "Normal", "Rotation",
                            "XScaleFactor", "YScaleFactor", "ZScaleFactor", "HasAttributes",
                            "IsDynamicBlock"),
    "AcDbViewport": ("Center", "Width", "Height", "Target", "Direction", "TwistAngle",
                     "CustomScale", "LensLength", "DisplayLocked"),
}


def _block_value(value: Any) -> Any:
    if isinstance(value, (tuple, list)) and value:
        return tuple(_block_value(v) for v in value)
    if type(value) in (str, bool, int) or (type(value) is float and math.isfinite(value)):
        return value
    raise ValueError("块定义属性为空或不可验证")


def _true_color(color: Any) -> tuple[int, int, int, int]:
    # COM 返回可变对象，必须在撤销前复制通道及颜色来源。
    method = color.ColorMethod
    channels = color.Red, color.Green, color.Blue
    if type(method) is not int or any(type(v) is not int or not 0 <= v <= 255 for v in channels):
        raise ValueError("块内图元真彩色不可验证")
    return (method, *channels)


def _hatch_state(entity: Any, state: dict[str, Any]) -> None:
    count = state["NumberOfLoops"]
    if type(count) is not int or count < 1:
        raise ValueError("填充边界数量不可验证")
    loops = []
    for index in range(count):
        edges = entity.GetLoopAt(index)
        if not isinstance(edges, (tuple, list)):
            edges = (edges,)
        if not edges or any(edge.EntityName == "AcDbHatch" for edge in edges):
            raise ValueError("填充边界为空或无效")
        loops.append([block_entity_state(edge) for edge in edges])
    state["loops"] = loops
    if state["HatchObjectType"] == 1:
        for key in ("GradientName", "GradientAngle", "GradientCentered"):
            state[key] = _block_value(getattr(entity, key))
        state["GradientColor1"] = _true_color(entity.GradientColor1)
        state["GradientColor2"] = _true_color(entity.GradientColor2)
    elif state["PatternType"] == 0:
        state["PatternDouble"] = _block_value(entity.PatternDouble)
        state["PatternSpace"] = _block_value(entity.PatternSpace)


def _spline_state(entity: Any, state: dict[str, Any]) -> None:
    count, fit = state["NumberOfControlPoints"], state["NumberOfFitPoints"]
    if (type(count) is not int or count < 2 or len(state["ControlPoints"]) != 3 * count
            or type(fit) is not int or fit < 0):
        raise ValueError("样条曲线控制点或拟合点数量无效")
    if state["IsRational"]:
        state["Weights"] = _block_value(entity.Weights)
        if len(state["Weights"]) != count:
            raise ValueError("样条曲线权重不完整")
    if fit:
        state["FitPoints"] = _block_value(entity.FitPoints)
        if len(state["FitPoints"]) != 3 * fit:
            raise ValueError("样条曲线拟合点不完整")
        for key in ("FitTolerance", "StartTangent", "EndTangent"):
            state[key] = _block_value(getattr(entity, key))


def block_entity_state(entity: Any) -> Dict[str, Any]:
    """严格读取原生块内图元的几何和颜色，供建块事务核对恢复结果。

    Args:
        entity: 从原生块或填充边界读取的图元。
    Returns:
        不持有可变 COM 对象的属性快照。
    Raises:
        ValueError: 图元类型不支持或属性不完整。原生读取异常直接传递给事务。
    """
    kind = entity.EntityName
    if kind not in _BLOCK_FIELDS:
        raise ValueError(f"无法完整核实块内图元类型 {kind}")
    state = {key: _block_value(getattr(entity, key))
             for key in ("Handle", "Layer", *_BLOCK_FIELDS[kind])}
    state["type"] = kind
    index = entity.Color
    if type(index) is not int or not 0 <= index <= 256:
        raise ValueError("块内图元索引色不可验证")
    state["Color"] = index
    state["TrueColor"] = _true_color(entity.TrueColor)
    if kind == "AcDbHatch":
        _hatch_state(entity, state)
    elif kind == "AcDbSpline":
        _spline_state(entity, state)
    elif kind == "AcDbMline":
        coords = state["Coordinates"]
        if not isinstance(coords, tuple) or len(coords) < 6 or len(coords) % 3:
            raise ValueError("多线坐标不完整")
    elif kind.endswith("Dimension"):
        # 原生旋转标注不公开全部定义点，结合度量、文字和样式核对实际范围。
        state["bounds"] = bounding_box(entity)
    for key in ("StartPoint", "EndPoint", "Normal", "Center", "InsertionPoint",
                "TextAlignmentPoint", "MajorAxis", "Target", "Direction", "TextPosition",
                "ExtLine1Point", "ExtLine2Point", "ExtLine1StartPoint", "ExtLine1EndPoint",
                "ExtLine2StartPoint", "ExtLine2EndPoint", "BasePoint", "DirectionVector",
                "StartTangent", "EndTangent"):
        if key in state and (not isinstance(state[key], tuple) or len(state[key]) != 3):
            raise ValueError(f"块内图元的 {key} 不是完整三维坐标")
    if kind in ("AcDbPoint", "AcDbSolid", "AcDbFace"):
        coords = state["Coordinates"]
        if not isinstance(coords, tuple) or len(coords) != (3 if kind == "AcDbPoint" else 12):
            raise ValueError("块内图元坐标不完整")
    if kind in ("AcDbPolyline", "AcDb2dPolyline", "AcDb3dPolyline"):
        stride = 2 if kind == "AcDbPolyline" else 3
        coords = state["Coordinates"]
        if not isinstance(coords, tuple) or len(coords) < 2 * stride or len(coords) % stride:
            raise ValueError("块内多段线坐标不完整")
        if kind != "AcDb3dPolyline":
            # 可变宽多段线不能依赖 ConstantWidth，逐顶点读取起止宽度和凸度。
            state["segments"] = [
                (_block_value(entity.GetBulge(i)),
                 _block_value(out_pair(entity, "GetWidth", leading=(i,), variant_type=pythoncom.VT_R8)))
                for i in range(len(coords) // stride)
            ]
    if state.get("MTextAttribute"):
        state["MTextAttributeContent"] = _block_value(entity.MTextAttributeContent)
    if state.get("HasAttributes"):
        attributes = [*entity.GetAttributes(), *entity.GetConstantAttributes()]
        if not attributes:
            raise ValueError("块参照属性未能读回")
        state["attributes"] = [block_entity_state(item) for item in attributes]
    if state.get("IsDynamicBlock"):
        state["properties"] = [(p.PropertyName, _block_value(p.Value))
                               for p in entity.GetDynamicBlockProperties()]
    return state


class AcadMetadataMixin:
    """AutoCAD 语义元数据和操作计划。"""

    # ---------- 环境工程语义元数据与批处理 ----------

    def _ensure_xdata_app(self) -> None:
        self._check_doc()
        try:
            self.doc.RegisteredApplications.Item(XDATA_APP_NAME)
        except Exception:
            self.doc.RegisteredApplications.Add(XDATA_APP_NAME)

    def set_entity_metadata(self, handle: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """把环境工程语义 ID 和摘要写入实体 XData。"""
        self._check_doc()
        entity = self.doc.HandleToObject(format(int(handle), "X"))
        self._ensure_xdata_app()
        chunks = pack_metadata(metadata)
        type_codes = [1001] + [1000] * len(chunks)
        values = [XDATA_APP_NAME, *chunks]
        codes_variant = win32com.client.VARIANT(
            pythoncom.VT_ARRAY | pythoncom.VT_I2, type_codes)
        values_variant = win32com.client.VARIANT(
            pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, values)
        entity.SetXData(codes_variant, values_variant)
        return {"handle": handle, "app_name": XDATA_APP_NAME,
                "chunk_count": len(chunks)}

    @staticmethod
    def _com_state_value(value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            return [AcadMetadataMixin._com_state_value(item) for item in value]
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        try:
            return list(value)
        except Exception:
            return str(value)

    def _entity_state_hash(self, entity: Any) -> str:
        kind = str(getattr(entity, "EntityName", "UNKNOWN"))
        payload: Dict[str, Any] = {
            "type": kind,
            "layer": str(getattr(entity, "Layer", "0")),
        }
        if kind in {"AcDbLine", "AcDbPolyline", "AcDb2dPolyline", "AcDb3dPolyline", "AcDbSpline"}:
            color = getattr(entity, "Color", 256)
            if color != 256:
                payload["color"] = int(color)
            true_color = getattr(entity, "TrueColor", None)
            if true_color is not None and int(true_color.ColorMethod) == 194:
                payload["rgb"] = [int(true_color.Red), int(true_color.Green), int(true_color.Blue)]
        if kind in ("AcDbPolyline", "AcDb2dPolyline"):
            vertices = len(entity.Coordinates) // (2 if kind == "AcDbPolyline" else 3)
            segments = vertices if entity.Closed else vertices - 1
            payload["bulges"] = [float(entity.GetBulge(i)) for i in range(segments)]
        property_names = {
            "AcDbLine": ("StartPoint", "EndPoint"),
            "AcDbPolyline": ("Coordinates", "Closed", "ConstantWidth"),
            "AcDb2dPolyline": ("Coordinates", "Closed"),
            "AcDb3dPolyline": ("Coordinates", "Closed"),
            "AcDbCircle": ("Center", "Radius"),
            "AcDbArc": ("Center", "Radius", "StartAngle", "EndAngle"),
            "AcDbText": ("TextString", "InsertionPoint", "Height", "Rotation", "StyleName"),
            "AcDbMText": ("TextString", "InsertionPoint", "Width", "Height", "Rotation", "StyleName"),
            "AcDbBlockReference": ("EffectiveName", "Name", "InsertionPoint",
                                    "XScaleFactor", "YScaleFactor", "Rotation"),
        }
        names = property_names.get(kind, ())
        for name in names:
            try:
                payload[name] = self._com_state_value(getattr(entity, name))
            except Exception:
                continue
        if not names:
            try:
                low, high = bounding_box(entity)
                payload["bounds"] = [self._com_state_value(low), self._com_state_value(high)]
            except Exception:
                pass
        return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()

    def get_entity_state_hash(self, handle: str) -> str:
        self._check_doc()
        entity = self._find(handle)
        if entity is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        return self._entity_state_hash(entity)

    @staticmethod
    def _xdata_chunks(result: Any, expected_app: str | None = None) -> List[str]:
        """规范化 AutoCAD GetXData 的多种“无数据”返回形式。

        不同 AutoCAD/pywin32 组合可能返回 None、(None, None)、空数组，
        或正常的 (type_codes, values)。没有本应用 XData 时统一返回空列表。
        """
        codes, values = result
        if codes is None and values is None:
            return []
        if codes is None or values is None or len(codes) != len(values):
            raise ValueError("XData 类型和值不匹配")
        chunks = []
        for index, (code, value) in enumerate(zip(codes, values)):
            # 布局与语义对象共用解析器，应用名只允许出现在首项。
            if index == 0 and int(code) == 1001 and isinstance(value, str) and value:
                if expected_app is not None and value != expected_app:
                    raise ValueError("XData 应用名不匹配")
                continue
            if int(code) != 1000 or not isinstance(value, str):
                raise ValueError("XData 数据类型无效")
            chunks.append(value)
        if len(codes) and not chunks:
            raise ValueError("XData 无内容")
        return chunks

    def _read_metadata(self, entity: Any) -> dict[str, Any] | None:
        try:
            chunks = self._xdata_chunks(out_pair(entity, "GetXData", leading=(XDATA_APP_NAME,)), XDATA_APP_NAME)
            return unpack_metadata(chunks) if chunks else None
        except Exception:
            raise ValueError(f"图元 {self._handle_str(entity.Handle)} 的 XData 读取失败或损坏") from None

    def get_entity_metadata(self, handle: str) -> Optional[Dict[str, Any]]:
        self._check_doc()
        entity = self._find(handle)
        if entity is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        return self._read_metadata(entity)

    def list_managed_entities(self) -> List[ManagedEntityRecord]:
        self._check_doc()
        records: List[ManagedEntityRecord] = []
        for index in range(self.msp.Count):
            entity = self.msp.Item(index)
            metadata = self._read_metadata(entity)
            if metadata is None:
                continue
            current_state_hash = self._entity_state_hash(entity)
            materialized_hash = metadata.get("materialized_hash")
            records.append(ManagedEntityRecord(
                handle=self._handle_str(entity.Handle),
                semantic_id=str(metadata.get("semantic_id", "")),
                view_id=metadata.get("view_id"),
                role=str(metadata.get("role", "geometry")),
                geometry_hash=str(metadata.get("geometry_hash", "")),
                project_id=(str(metadata["project_id"])
                            if metadata.get("project_id") else None),
                operation_group=(str(metadata["operation_group"])
                                 if metadata.get("operation_group") else None),
                entity_index=(metadata.get("entity_index")
                              if isinstance(metadata.get("entity_index"), int) else None),
                entity_count=(metadata.get("entity_count")
                              if isinstance(metadata.get("entity_count"), int) else None),
                materialized_hash=(str(materialized_hash)
                                   if materialized_hash is not None else None),
                current_state_hash=current_state_hash,
                manually_modified=(materialized_hash is not None
                                   and str(materialized_hash) != current_state_hash),
                metadata=metadata,
            ))
        return records

    def apply_operation_plan(self, plan, policy: str = "update_managed") -> Dict[str, Any]:
        """在一个 AutoCAD 撤销组中执行完整环境工程操作计划。"""
        self._check_doc()
        from cad_mcp.core.transactions import execute_reconciled_plan
        started = self._begin_undo()
        try:
            result = execute_reconciled_plan(self, plan, policy)
            self._commit_undo(started)
            return result
        except Exception:
            self._rollback_undo(started)
            raise
