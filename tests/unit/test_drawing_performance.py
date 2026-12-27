"""用读取次数和故障注入验证图纸查询及事务优化。"""

from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from cad_mcp import server
from cad_mcp.drawing.autocad import AcadBackend
from cad_mcp.drawing.document import CadDocument


@pytest.fixture
def strict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> CadDocument:
    cad = CadDocument(tmp_path)
    cad.new_drawing("strict.dxf")
    monkeypatch.setattr(server, "_backend", cad)
    monkeypatch.setattr(server, "_SETTINGS", replace(server._SETTINGS, semantic_policy="strict"))
    return cad


def test_dxf_query_visits_only_requested_range(strict: CadDocument) -> None:
    line = strict.msp.add_line((0, 0), (1, 1))
    circle = strict.msp.add_circle((1, 2), 1)
    reads = []

    class Space:
        def __len__(self) -> int:
            return 5000

        def __getitem__(self, index: int) -> object:
            reads.append(index)
            assert 4500 <= index <= 4503
            return circle if index % 2 else line

    strict.msp = Space()
    page = strict.query_entities(offset=4500, limit=2, entity_type="circle")
    assert reads == [4500, 4501, 4502, 4503]
    assert [row["index"] for row in page["entities"]] == [4501, 4503]
    assert page["next_offset"] == 4504 and page["scanned"] == 4
    assert page["modelspace_count"] == 5000


def test_dxf_paging_after_deletion(strict: CadDocument) -> None:
    first, second, third = [strict.draw_line(x, 0, x, 1)["handle"] for x in range(3)]
    strict.delete_entity(first)
    page = strict.query_entities(limit=1)
    assert page["entities"][0]["handle"] == second
    last = strict.query_entities(offset=page["next_offset"], limit=1)
    assert last["entities"][0]["handle"] == third and last["next_offset"] is None
    strict._get_entity(second).destroy()
    assert strict.query_entities()["modelspace_count"] == 1


def test_direct_native_lookup_checks_identity_and_owner(tmp_path: Path) -> None:
    cad = AcadBackend(tmp_path)
    cad.msp = SimpleNamespace(ObjectID=23)
    cad.doc = SimpleNamespace(_oleobj_=object(), HandleToObject=Mock())
    entity = SimpleNamespace(Handle="FF", OwnerID=23, Document=cad.doc)
    cad.doc.HandleToObject.return_value = entity
    assert cad._find("255") is entity
    cad.doc.HandleToObject.assert_called_once_with("FF")
    entity.OwnerID = 99
    assert cad._find("255") is None
    entity.OwnerID = 23
    entity.Document = SimpleNamespace(_oleobj_=object())
    assert cad._find("255") is None
    entity.Document = cad.doc
    entity.Handle = "FE"
    assert cad._find("255") is None
    cad.doc.HandleToObject.side_effect = TimeoutError("busy")
    with pytest.raises(TimeoutError):
        cad._find("255")


def test_native_fallback_and_list_cursor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cad = AcadBackend(tmp_path)
    monkeypatch.setattr(cad, "_check_doc", lambda: None)
    cad.doc = SimpleNamespace()
    rows = [SimpleNamespace(Handle=str(i), EntityName="line", Layer=str(i % 2)) for i in range(1, 9)]
    cad.msp = SimpleNamespace(Count=len(rows), Item=Mock(side_effect=rows.__getitem__))
    assert cad._find("2") is rows[1]
    cad.msp.Item.reset_mock()
    assert "7 | line" in cad.list_entities(offset=6, limit=1)
    assert [call.args[0] for call in cad.msp.Item.call_args_list] == [6, 7]
    assert "5 | line" in cad.list_entities(layer="1", offset=2, limit=1)


@pytest.mark.parametrize("kind", ["line", "circle"])
def test_transform_preserves_identity_without_serializing_drawing(
    strict: CadDocument, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    handle = (strict.draw_line(0, 0, 1, 0) if kind == "line" else strict.draw_circle(0, 0, 1))["handle"]
    entity = strict._get_entity(handle)
    strict.set_entity_metadata(handle, {"entity_uid": "before"})
    write = Mock(wraps=strict.doc.write)
    monkeypatch.setattr(strict.doc, "write", write)
    move = server.MoveEntityInput(handle=handle, dx=1, dy=2)
    rotate = server.RotateEntityInput(handle=handle, base_x=0, base_y=0, angle=90)
    assert json.loads(server.cad_move_entity(move))["ok"]
    assert json.loads(server.cad_rotate_entity(rotate))["ok"]
    point = entity.dxf.start if kind == "line" else entity.dxf.center
    assert tuple(point) == pytest.approx((-2, 1, 0))
    assert strict.get_entity_metadata(handle) == {"entity_uid": "before"}
    write.assert_not_called()
    for angle, expected in [(90, (14, -7, 0)), (-90, (-2, 1, 0))]:
        rotate = server.RotateEntityInput(handle=handle, base_x=10, base_y=5, angle=angle)
        assert json.loads(server.cad_rotate_entity(rotate))["ok"]
        point = entity.dxf.start if kind == "line" else entity.dxf.center
        assert tuple(point) == pytest.approx(expected, abs=1e-8)
        assert strict._get_entity(handle) is entity
        assert strict.get_entity_metadata(handle) == {"entity_uid": "before"}
        write.assert_not_called()


def test_transform_failure_restores_geometry_and_xdata(
    strict: CadDocument, monkeypatch: pytest.MonkeyPatch,
) -> None:
    handle = strict.draw_line(0, 0, 1, 0)["handle"]
    strict.set_entity_metadata(handle, {"entity_uid": "before"})
    original = strict.move_entity

    def fail(handle: str, dx: float, dy: float) -> None:
        original(handle, dx, dy)
        strict.set_entity_metadata(handle, {"entity_uid": "changed"})
        raise RuntimeError("injected failure")

    monkeypatch.setattr(strict, "move_entity", fail)
    result = json.loads(server.cad_move_entity(server.MoveEntityInput(handle=handle, dx=3, dy=1)))
    assert not result["ok"] and result["semantic_rollback_status"] == "succeeded"
    assert strict._get_entity(handle).dxf.start == (0, 0, 0)
    assert strict.get_entity_metadata(handle) == {"entity_uid": "before"}


def test_unexpected_topology_change_stops_writes(
    strict: CadDocument, monkeypatch: pytest.MonkeyPatch,
) -> None:
    handle = strict.draw_line(0, 0, 1, 0)["handle"]

    def unexpected(handle: str, dx: float, dy: float) -> str:
        strict.draw_circle(0, 0, 1)
        return "unexpected"

    monkeypatch.setattr(strict, "move_entity", unexpected)
    result = json.loads(server.cad_move_entity(server.MoveEntityInput(handle=handle, dx=1, dy=1)))
    assert not result["ok"] and strict._semantic_write_blocked
    assert not json.loads(server.cad_delete_entity(server.DeleteEntityInput(handle=handle)))["ok"]


def test_property_edit_uses_one_snapshot_and_checks_readback(
    strict: CadDocument, monkeypatch: pytest.MonkeyPatch,
) -> None:
    handle = strict.draw_line(0, 0, 1, 0)["handle"]
    write = Mock(wraps=strict.doc.write)
    monkeypatch.setattr(strict.doc, "write", write)
    params = server.EditEntityPropertiesInput(handle=handle, properties={"color": 3}, dry_run=False)
    result = json.loads(server.cad_edit_entity_properties(params))
    assert result["ok"] and result["verified"]
    write.assert_called_once()


def test_failed_nested_edit_restores_the_outer_snapshot(
    strict: CadDocument, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cad_mcp.drawing.entity_properties import EntityAccess

    handle = strict.draw_line(0, 0, 1, 0)["handle"]
    before = strict.get_entity_state_hash(handle)
    original = EntityAccess.write

    def fail(access: EntityAccess, name: str, value: int) -> None:
        original(access, name, value)
        raise RuntimeError("injected after write")

    monkeypatch.setattr(EntityAccess, "write", fail)
    params = server.EditEntityPropertiesInput(handle=handle, properties={"color": 3}, dry_run=False)
    result = json.loads(server.cad_edit_entity_properties(params))
    assert not result["ok"] and result["semantic_rollback_status"] == "succeeded"
    assert strict.get_entity_state_hash(handle) == before
    assert strict.doc.filename == str(strict.current_path)


def test_other_entities_retain_full_snapshot(strict: CadDocument, monkeypatch: pytest.MonkeyPatch) -> None:
    handle = strict.draw_text("test", 0, 0, 3)["handle"]
    write = Mock(wraps=strict.doc.write)
    monkeypatch.setattr(strict.doc, "write", write)
    params = server.MoveEntityInput(handle=handle, dx=1, dy=2)
    assert json.loads(server.cad_move_entity(params))["ok"]
    write.assert_called_once()


@pytest.mark.parametrize("fault", ["wrong_handle", "extra_entity"])
def test_single_creation_checks_reported_handle_against_drawing(
    strict: CadDocument, monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:
    from cad_mcp.core.semantics import SemanticBinding, SemanticObject, register_object

    register_object(strict, SemanticObject(project_id="p", object_id="tank", name="池",
                                           object_type="tank", source="test"))
    existing = strict.draw_line(0, 0, 1, 0)["handle"]
    original = strict.draw_circle

    def inconsistent(*args: object) -> dict[str, object]:
        result = original(*args)
        if fault == "wrong_handle":
            result["handle"] = existing
        else:
            original(*args)
        return result

    monkeypatch.setattr(strict, "draw_circle", inconsistent)
    binding = SemanticBinding(project_id="p", object_id="tank", role="轮廓")
    params = server.DrawCircleInput(cx=0, cy=0, radius=1, semantic=binding)
    result = json.loads(server.cad_draw_circle(params))
    assert not result["ok"] and result["error_detail"]["code"] == "SEMANTIC_VERIFY_FAILED"
    assert result["error_detail"]["details"]["rollback_status"] == "succeeded"
    assert len(strict.msp) == 1 and strict.get_entity_metadata(existing) is None
