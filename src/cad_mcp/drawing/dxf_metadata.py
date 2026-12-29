"""DXF 语义元数据和操作计划。"""

import ezdxf
import hashlib
from typing import Any, Dict, List, Optional
from cad_mcp.core.registry import (
    ManagedEntityRecord,
    XDATA_APP_NAME,
    canonical_json,
    pack_metadata,
    unpack_metadata,
)


class DxfMetadataMixin:
    """DXF 语义元数据和操作计划。"""

    # ---------- 环境工程语义元数据与批处理 ----------

    def set_entity_metadata(self, handle: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """把环境工程语义 ID 和摘要写入实体 XData。"""
        self._check_doc()
        entity = self._lookup_entity(handle)
        if entity is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        if XDATA_APP_NAME not in self.doc.appids:
            self.doc.appids.add(XDATA_APP_NAME)
        chunks = pack_metadata(metadata)
        entity.set_xdata(XDATA_APP_NAME, [(1000, chunk) for chunk in chunks])
        return {"handle": handle, "app_name": XDATA_APP_NAME,
                "chunk_count": len(chunks)}

    @staticmethod
    def _state_value(value: Any) -> Any:
        if hasattr(value, "x") and hasattr(value, "y"):
            return [float(value.x), float(value.y), float(getattr(value, "z", 0.0))]
        if isinstance(value, dict):
            return {str(key): DxfMetadataMixin._state_value(item)
                    for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))}
        if isinstance(value, (list, tuple)):
            return [DxfMetadataMixin._state_value(item) for item in value]
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        return str(value)

    def _entity_state_hash(self, entity: Any) -> str:
        kind = entity.dxftype()
        payload: Dict[str, Any] = {
            "type": kind,
            "layer": str(getattr(entity.dxf, "layer", "0")),
        }
        if kind in {"LINE", "POLYLINE", "LWPOLYLINE", "SPLINE"}:
            if entity.dxf.get("color", 256) != 256:
                payload["color"] = entity.dxf.color
            if entity.dxf.hasattr("true_color"):
                payload["true_color"] = entity.dxf.true_color
        if kind == "LINE":
            payload.update(start=self._state_value(entity.dxf.start),
                           end=self._state_value(entity.dxf.end))
        elif kind == "LWPOLYLINE":
            payload.update(points=self._state_value(list(entity.get_points("xyseb"))),
                           closed=bool(entity.closed))
        elif kind == "SPLINE":
            payload.update(fit_points=[list(pt) for pt in entity.fit_points],
                           control_points=[list(pt) for pt in entity.control_points],
                           weights=list(entity.weights), knots=list(entity.knots),
                           degree=int(entity.dxf.degree), flags=int(entity.dxf.flags))
        elif kind == "POLYLINE":
            payload["points"] = self._state_value(
                [vertex.dxf.location for vertex in getattr(entity, "vertices", [])])
            payload["closed"] = bool(getattr(entity, "is_closed", False))
        elif kind == "CIRCLE":
            payload.update(center=self._state_value(entity.dxf.center),
                           radius=float(entity.dxf.radius))
        elif kind == "ARC":
            payload.update(center=self._state_value(entity.dxf.center),
                           radius=float(entity.dxf.radius),
                           start_angle=float(entity.dxf.start_angle),
                           end_angle=float(entity.dxf.end_angle))
        elif kind == "TEXT":
            payload.update(text=str(entity.dxf.text),
                           insert=self._state_value(entity.dxf.insert),
                           height=float(entity.dxf.height),
                           rotation=float(getattr(entity.dxf, "rotation", 0.0)),
                           style=str(getattr(entity.dxf, "style", "Standard")))
        elif kind == "MTEXT":
            payload.update(text=str(entity.text),
                           insert=self._state_value(entity.dxf.insert),
                           height=float(entity.dxf.char_height),
                           width=float(entity.dxf.get("width") or 0.0),
                           rotation=float(getattr(entity.dxf, "rotation", 0.0)),
                           style=str(getattr(entity.dxf, "style", "Standard")))
        elif kind == "INSERT":
            payload.update(name=str(entity.dxf.name),
                           insert=self._state_value(entity.dxf.insert),
                           xscale=float(getattr(entity.dxf, "xscale", 1.0)),
                           yscale=float(getattr(entity.dxf, "yscale", 1.0)),
                           rotation=float(getattr(entity.dxf, "rotation", 0.0)))
        else:
            attributes = dict(entity.dxfattribs())
            for volatile in ("handle", "owner"):
                attributes.pop(volatile, None)
            payload["attributes"] = self._state_value(attributes)
        return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()

    def get_entity_state_hash(self, handle: str) -> str:
        self._check_doc()
        entity = self._lookup_entity(handle)
        if entity is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        return self._entity_state_hash(entity)

    def get_entity_metadata(self, handle: str) -> Optional[Dict[str, Any]]:
        self._check_doc()
        entity = self._lookup_entity(handle)
        if entity is None:
            raise ValueError(f"未找到句柄为 {handle} 的图元")
        return self._read_metadata(entity)

    def _read_metadata(self, entity: Any) -> dict[str, Any] | None:
        if not entity.has_xdata(XDATA_APP_NAME):
            return None
        try:
            tags = entity.get_xdata(XDATA_APP_NAME)
            return unpack_metadata([tag.value for tag in tags if tag.code == 1000])
        except (ezdxf.DXFValueError, TypeError, ValueError):
            raise ValueError(f"图元 {self._handle_str(entity.dxf.handle)} 的 XData 损坏") from None

    def list_managed_entities(self) -> List[ManagedEntityRecord]:
        self._check_doc()
        records: List[ManagedEntityRecord] = []
        for entity in self.msp:
            metadata = self._read_metadata(entity)
            if metadata is None:
                continue
            current_state_hash = self._entity_state_hash(entity)
            materialized_hash = metadata.get("materialized_hash")
            records.append(ManagedEntityRecord(
                handle=self._handle_str(entity.dxf.handle),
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
        """以 DXF 内存快照为事务边界执行完整操作计划。"""
        from cad_mcp.core.semantics import TRANSACTION_BACKEND
        from cad_mcp.core.transactions import execute_reconciled_plan

        self._check_doc()
        if TRANSACTION_BACKEND.get() is self:
            return execute_reconciled_plan(self, plan, policy)
        from cad_mcp.core.semantics import drawing_transaction
        with drawing_transaction(self):
            return execute_reconciled_plan(self, plan, policy)
