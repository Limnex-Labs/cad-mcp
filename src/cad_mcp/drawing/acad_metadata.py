"""AutoCAD 语义元数据和操作计划。"""

import hashlib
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
    def _xdata_chunks(result: Any) -> List[str]:
        """规范化 AutoCAD GetXData 的多种“无数据”返回形式。

        不同 AutoCAD/pywin32 组合可能返回 None、(None, None)、空数组，
        或正常的 (type_codes, values)。没有本应用 XData 时统一返回空列表。
        """
        if not isinstance(result, (tuple, list)) or len(result) != 2:
            return []
        type_codes, values = result
        if type_codes is None or values is None:
            return []
        try:
            pairs = zip(type_codes, values)
        except TypeError:
            return []
        chunks: List[str] = []
        for code, value in pairs:
            try:
                is_text = int(code) == 1000
            except (TypeError, ValueError):
                continue
            if is_text and value is not None:
                chunks.append(str(value))
        return chunks

    def get_entity_metadata(self, handle: str) -> Optional[Dict[str, Any]]:
        self._check_doc()
        entity = self._find(handle)
        if entity is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        try:
            result = out_pair(entity,"GetXData",leading=(XDATA_APP_NAME,))
        except Exception:
            return None
        chunks = self._xdata_chunks(result)
        return unpack_metadata(chunks) if chunks else None

    def list_managed_entities(self) -> List[ManagedEntityRecord]:
        self._check_doc()
        records: List[ManagedEntityRecord] = []
        for index in range(self.msp.Count):
            entity = self.msp.Item(index)
            try:
                result = out_pair(entity,"GetXData",leading=(XDATA_APP_NAME,))
            except Exception:
                continue
            chunks = self._xdata_chunks(result)
            if not chunks:
                continue
            try:
                metadata = unpack_metadata(chunks)
            except (ValueError, TypeError):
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
