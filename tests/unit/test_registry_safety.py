from __future__ import annotations

import pytest

from cad_mcp.core.contracts import CadOperation, DrawingPlan
from cad_mcp.drawing.document import CadDocument
from cad_mcp.core.registry import (
    ManagedEntityRecord,
    operation_fingerprint,
    pack_metadata,
    reconcile_plan,
    unpack_metadata,
)
from cad_mcp.core.transactions import execute_operation


def _operation() -> CadOperation:
    return CadOperation(
        kind="line",
        semantic_id="S1",
        view_id="V1",
        role="geometry",
        params={"x1": 0, "y1": 0, "x2": 1, "y2": 0},
    )


def _plan(operation: CadOperation | None = None) -> DrawingPlan:
    return DrawingPlan(
        project_id="P2",
        revision="2",
        view_ids=["V1"],
        operations=[] if operation is None else [operation],
    )


def _record(handle: str, fingerprint: str, **kwargs) -> ManagedEntityRecord:
    return ManagedEntityRecord(
        handle=handle,
        semantic_id="S1",
        view_id="V1",
        role="geometry",
        geometry_hash=fingerprint,
        **kwargs,
    )


@pytest.mark.parametrize("key,value", [
    ("semantic_name", "二沉池"), ("semantic_type", "secondary_clarifier"),
    ("semantic_source", "design_model"), ("semantic_status", "declared"),
    ("parent_id", "T1"),
])
def test_descriptive_identity_does_not_change_geometry_fingerprint(key, value):
    original = _operation()
    enriched = original.model_copy(deep=True)
    enriched.metadata[key] = value
    assert operation_fingerprint(enriched) == operation_fingerprint(original)
    assert operation_fingerprint(enriched, include_identity_metadata=True) != operation_fingerprint(original)


def test_real_operation_changes_still_change_the_fingerprint():
    original = _operation()
    geometry = original.model_copy(deep=True)
    geometry.params["x2"] = 2
    metadata = original.model_copy(deep=True)
    metadata.metadata["component_kind"] = "partition_wall"
    assert operation_fingerprint(geometry) != operation_fingerprint(original)
    assert operation_fingerprint(metadata) != operation_fingerprint(original)


def test_replace_scope_never_deletes_foreign_project() -> None:
    foreign = _record("P1-H1", "old", project_id="P1")
    difference = reconcile_plan(_plan(), [foreign], "replace_scope")
    assert difference["delete"] == []
    assert difference["conflict"] == []


def test_replace_scope_requires_explicit_nonempty_view_scope() -> None:
    plan = DrawingPlan(project_id="P2", revision="2", operations=[])
    with pytest.raises(ValueError, match="view_id"):
        reconcile_plan(plan, [], "replace_scope")


def test_legacy_record_blocks_replace_scope_without_being_deleted() -> None:
    legacy = _record("LEGACY", "old")
    difference = reconcile_plan(_plan(), [legacy], "replace_scope")
    assert difference["delete"] == []
    assert difference["conflict"][0]["reason"] == "legacy_missing_project_id"


def test_multi_handle_operation_is_consumed_as_one_exact_group() -> None:
    operation = _operation()
    fingerprint = operation_fingerprint(operation)
    records = [
        _record("A", fingerprint, project_id="P2", operation_group=fingerprint,
                entity_index=0, entity_count=2),
        _record("B", fingerprint, project_id="P2", operation_group=fingerprint,
                entity_index=1, entity_count=2),
    ]
    difference = reconcile_plan(_plan(operation), records, "replace_scope")
    assert difference["delete"] == []
    assert difference["replace"] == []
    assert difference["unchanged"][0]["handles"] == ["A", "B"]


def test_changed_multi_handle_operation_replaces_whole_unambiguous_group() -> None:
    operation = _operation()
    records = [
        _record("A", "old", project_id="P2", operation_group="old-group"),
        _record("B", "old", project_id="P2", operation_group="old-group"),
    ]
    difference = reconcile_plan(_plan(operation), records, "update_managed")
    assert difference["replace"][0]["handles"] == ["A", "B"]
    assert difference["delete"] == []


def test_missing_member_of_exact_multi_handle_group_forces_rebuild() -> None:
    operation = _operation()
    fingerprint = operation_fingerprint(operation)
    remaining = _record(
        "A", fingerprint, project_id="P2", operation_group=fingerprint,
        entity_index=0, entity_count=2)
    difference = reconcile_plan(_plan(operation), [remaining], "update_managed")
    assert difference["unchanged"] == []
    assert difference["replace"][0]["handles"] == ["A"]
    assert difference["replace"][0]["incomplete_group"] is True


def test_exact_groups_are_reserved_before_changed_groups() -> None:
    changed = _operation()
    exact = changed.model_copy(update={
        "params": {"x1": 10, "y1": 0, "x2": 11, "y2": 0}})
    exact_fingerprint = operation_fingerprint(exact)
    records = [
        _record("OLD", "old-group", project_id="P2",
                operation_group="old-group"),
        _record("EXACT", exact_fingerprint, project_id="P2",
                operation_group=exact_fingerprint),
    ]
    plan = DrawingPlan(
        project_id="P2", revision="2", view_ids=["V1"],
        operations=[changed, exact])
    difference = reconcile_plan(plan, records, "update_managed")
    assert difference["unchanged"][0]["handles"] == ["EXACT"]
    assert difference["replace"][0]["handles"] == ["OLD"]


def test_create_only_reports_conflict_instead_of_duplicate_create() -> None:
    difference = reconcile_plan(
        _plan(_operation()),
        [_record("A", "old", project_id="P2")],
        "create_only",
    )
    assert difference["create"] == []
    assert difference["conflict"][0]["reason"] == "managed_entity_differs_create_only"


def test_xdata_chunks_are_utf8_byte_bounded_and_round_trip() -> None:
    metadata = {"text": "汉" * 240, "project_id": "P2"}
    chunks = pack_metadata(metadata)
    assert all(len(chunk.encode("utf-8")) <= 240 for chunk in chunks)
    assert unpack_metadata(chunks) == metadata


def test_execute_operation_writes_group_metadata_to_every_handle() -> None:
    class Backend:
        def __init__(self):
            self.metadata = {}

        def draw_line(self, *args, **kwargs):
            return {"handles": ["A", "B"]}

        def get_entity_state_hash(self, handle):
            return f"state-{handle}"

        def set_entity_metadata(self, handle, metadata):
            self.metadata[handle] = metadata

        def get_entity_metadata(self, handle):
            return self.metadata.get(handle)

    backend = Backend()
    execute_operation(
        backend, _operation(), project_id="P2", revision="2")
    assert set(backend.metadata) == {"A", "B"}
    assert backend.metadata["A"]["project_id"] == "P2"
    assert backend.metadata["A"]["entity_index"] == 0
    assert backend.metadata["B"]["entity_index"] == 1
    assert backend.metadata["A"]["entity_count"] == 2
    assert backend.metadata["A"]["operation_group"] == backend.metadata["B"]["operation_group"]


def test_dxf_table_returns_every_created_handle(tmp_path) -> None:
    backend = CadDocument(tmp_path)
    backend.new_drawing("table.dxf")
    before = len(backend.msp)
    result = backend.draw_table(
        0, 0, [20, 30], 5, ["A", "B"], [["1", "2"]], "TITLE", "TABLE")
    assert result["handles_count"] == len(result["handles"])
    assert result["handles_count"] == len(backend.msp) - before
    assert len(set(result["handles"])) == result["handles_count"]


def test_aud036_038_empty_selection_and_key(tmp_path, monkeypatch):
    import json
    from cad_mcp import server
    from cad_mcp.core.compiler import compile_environment_model
    from cad_mcp.core.contracts import EnvironmentModel
    from cad_mcp.core.registry import index_records, operation_key

    model = EnvironmentModel(
        project_id="P",
        project_name="test",
        views=[dict(id="V1", name="V", view_type="plan", scale_denominator=1)],
    )
    assert compile_environment_model(model, None)[0].view_ids == ["V1"]
    cad = CadDocument(tmp_path)
    cad.new_drawing("empty")
    monkeypatch.setattr(server, "_backend", cad)
    execute_operation(cad, _operation(), project_id="P")
    before = cad.list_managed_entities()
    for dry in [True, False]:
        request = server.ApplyEnvironmentDrawingInput(
            model=model, view_ids=[], policy="replace_scope", dry_run=dry
        )
        assert not json.loads(server.cad_apply_environment_drawing(request))["ok"]
        assert cad.list_managed_entities() == before
    op = _operation().model_copy(update=dict(semantic_id="a|b", view_id="c", role="d"))
    records = [
        ManagedEntityRecord(
            handle=str(i), semantic_id=a, view_id=b, role="d", project_id="P2", geometry_hash="old"
        )
        for i, (a, b) in enumerate([("a|b", "c"), ("a", "b|c")])
    ]
    assert index_records(records)[operation_key(op)] == records[:1]
    assert reconcile_plan(_plan(op), records)["replace"][0]["handles"] == ["0"]


@pytest.mark.parametrize("fault", ["decode", "transport", "bulge"])
def test_aud050_051_052_native_read(tmp_path, fault):
    from types import SimpleNamespace
    from cad_mcp.drawing.autocad import AcadBackend

    cad = AcadBackend(tmp_path)
    cad._check_doc = lambda: None

    def read(app):
        if fault == "transport":
            raise OSError("transport")
        return ([1000], ["secret_invalid"])

    entity = SimpleNamespace(
        Handle="A",
        EntityName="AcDbPolyline",
        GetXData=read,
        Coordinates=(0, 0, 1, 1),
        Closed=False,
        GetBulge=lambda i: 0,
    )
    items = [SimpleNamespace(GetXData=lambda app: (None, None)), entity]
    cad.msp = SimpleNamespace(Count=2, Item=items.__getitem__)
    if fault == "bulge":
        before = cad._entity_state_hash(entity)
        entity.GetBulge = lambda i: 0.5
        assert cad._entity_state_hash(entity) != before
        entity.GetBulge = lambda i: 1 / 0
        with pytest.raises(Exception):
            cad._entity_state_hash(entity)
    else:
        with pytest.raises(Exception) as error:
            cad.list_managed_entities()
        assert "secret_invalid" not in str(error.value) and "10" in str(error.value)


def test_aud051_053_dxf_restore(tmp_path, monkeypatch):
    from cad_mcp.core.registry import XDATA_APP_NAME
    from cad_mcp.core import transactions

    cad = CadDocument(tmp_path)
    cad.new_drawing("test")
    line = cad.msp.add_line((0, 0), (1, 1))
    assert cad.list_managed_entities() == []
    line.set_xdata(XDATA_APP_NAME, [(1000, "secret_invalid")])
    with pytest.raises(ValueError) as exc:
        cad.apply_operation_plan(_plan(_operation()))
    assert "secret_invalid" not in str(exc.value) and len(cad.msp) == 1
    cad.msp[0].discard_xdata(XDATA_APP_NAME)
    cad._environment_revision = "original"
    name = cad.doc.filename
    styles = (cad.active_layer, cad.active_textstyle, cad.active_dimstyle)

    def fail(*args, **kwargs):
        cad.draw_circle(2, 2, 1)
        cad.active_textstyle = "broken"
        raise RuntimeError("operation")

    monkeypatch.setattr(transactions, "execute_operation", fail)
    with pytest.raises(RuntimeError, match="operation"):
        cad.apply_operation_plan(_plan(_operation()))
    assert cad.doc.filename == name and cad._environment_revision == "original"
    assert styles == (cad.active_layer, cad.active_textstyle, cad.active_dimstyle) and len(cad.msp) == 1


def test_aud086_087_geometry_and_color(tmp_path):
    cad = CadDocument(tmp_path)
    cad.new_drawing("spline")
    spline = cad.msp.add_open_spline([(0, 0, 0), (1, 1, 0), (2, 1, 0), (3, 0, 0)])
    initial = cad._entity_state_hash(spline)
    cad.save()
    cad.close_drawing()
    cad.open_drawing("spline.dxf")
    spline = cad.msp[0]
    assert initial == cad._entity_state_hash(spline)
    spline.control_points[0] = (1, 0, 0)
    assert initial != cad._entity_state_hash(spline)
    execute_operation(cad, _operation(), project_id="P2")
    line = cad.msp[-1]
    assert not cad.list_managed_entities()[0].manually_modified
    line.dxf.color = 3
    assert reconcile_plan(_plan(_operation()), cad.list_managed_entities())["conflict"]
    line.dxf.color = 256
    line.rgb = (20, 30, 40)
    assert cad.list_managed_entities()[0].manually_modified


def test_aud052_087_legacy_requires_review_and_native_color(tmp_path):
    from types import SimpleNamespace
    from cad_mcp.drawing.autocad import AcadBackend

    native = AcadBackend(tmp_path)
    entity = SimpleNamespace(EntityName="AcDbLine", Color=256, StartPoint=(0, 0, 0), EndPoint=(1, 0, 0))
    initial = native._entity_state_hash(entity)
    entity.Color = 1
    assert native._entity_state_hash(entity) != initial
    entity.Color = 256
    entity.TrueColor = SimpleNamespace(ColorMethod=194, Red=1, Green=2, Blue=3)
    assert native._entity_state_hash(entity) != initial
    cad = CadDocument(tmp_path)
    cad.new_drawing("legacy")
    execute_operation(cad, _operation(), project_id="P2")
    record = cad.list_managed_entities()[0]
    previous = record.metadata.copy()
    del previous["state_hash_version"]
    cad.set_entity_metadata(record.handle, previous)
    for policy in ("update_managed", "replace_scope"):
        result = reconcile_plan(_plan(_operation()), cad.list_managed_entities(), policy)
        assert result["conflict"][0]["reason"] == "legacy_state_requires_review"
    assert cad.get_entity_metadata(record.handle) == previous
