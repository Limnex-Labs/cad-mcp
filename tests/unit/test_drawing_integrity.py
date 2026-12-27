"""校验 DXF 保存失败、模型空间归属及双后端操作结果。"""

from dataclasses import replace
import json
from pathlib import Path

import ezdxf
import pytest

from cad_mcp import server
from cad_mcp.core.runtime import CadMcpError
from cad_mcp.drawing.autocad import AcadBackend
from cad_mcp.drawing.document import CadDocument


@pytest.fixture
def drawing(tmp_path: Path) -> CadDocument:
    cad = CadDocument(tmp_path)
    cad.new_drawing("原图.dxf")
    return cad


@pytest.mark.parametrize("operation", ["save", "save_as", "close", "new"])
@pytest.mark.parametrize("failure", ["partial", "invalid"])
def test_failed_publication_preserves_files_and_session(
    drawing: CadDocument, monkeypatch: pytest.MonkeyPatch, operation: str, failure: str,
) -> None:
    folder = drawing.drawings_dir
    target = folder / "另存.dxf"
    target.write_bytes(b"original target")
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    drawing.draw_line(0, 0, 10, 0)
    document = drawing.doc
    filename = document.filename

    def broken_save(doc: ezdxf.document.Drawing, path: Path) -> None:
        doc.filename = str(path)
        path.write_bytes(b"partial")
        if failure == "partial":
            raise OSError("disk full")

    monkeypatch.setattr(type(document), "saveas", broken_save)
    with pytest.raises((OSError, ezdxf.DXFError)):
        if operation == "save":
            drawing.save()
        elif operation == "close":
            drawing.close_drawing(save=True)
        elif operation == "new":
            drawing.new_drawing("新图.dxf")
        else:
            drawing.save_as(target.name, overwrite=True)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert drawing.doc is document and drawing.doc.filename == filename
    assert drawing.current_path == Path(filename) and len(drawing.msp) == 1


def test_no_overwrite_even_if_created_during_save(
    drawing: CadDocument, monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = drawing.drawings_dir / "concurrent.dxf"
    save = drawing.doc.saveas

    def concurrent_save(path: Path) -> None:
        save(path)
        target.write_bytes(b"other session")

    monkeypatch.setattr(drawing.doc, "saveas", concurrent_save)
    with pytest.raises(FileExistsError):
        drawing.save_as(target.name)
    assert target.read_bytes() == b"other session"
    assert drawing.doc.filename == str(drawing.current_path)


@pytest.mark.parametrize("space", ["block", "paper"])
def test_reject_foreign_entities_before_any_change(drawing: CadDocument, space: str) -> None:
    owner = drawing.doc.blocks.new("SHARED") if space == "block" else drawing.doc.layout()
    line = owner.add_line((0, 0), (2, 0))
    hidden = str(int(line.dxf.handle, 16))
    if space == "block":
        drawing.msp.add_blockref("SHARED", (0, 0))
        drawing.msp.add_blockref("SHARED", (5, 0))
    valid = drawing.draw_line(0, 0, 10, 0)["handle"]
    count = len(drawing.msp)
    for operation, args in (
        (drawing.delete_entity, (hidden,)),
        (drawing.move_entity, (hidden, 1, 1)),
        (drawing.rotate_entity, (hidden, 0, 0, 20)),
        (drawing.mirror_entity, (hidden, 0, 0, 1, 1)),
        (drawing.copy_entity, (hidden, 2, 1)),
        (drawing.copy_linear, ([valid, hidden], 2, 1, 2)),
        (drawing.make_block, ("INVALID", [valid, hidden])),
    ):
        with pytest.raises(ValueError, match="模型空间"):
            operation(*args)
    assert len(drawing.msp) == count and line.is_alive
    assert line.dxf.start == (0, 0, 0) and line.dxf.end == (2, 0, 0)
    assert "INVALID" not in drawing.doc.blocks


@pytest.mark.parametrize("policy", ["strict", "legacy"])
def test_missing_target_reports_failure(
    drawing: CadDocument, monkeypatch: pytest.MonkeyPatch, policy: str,
) -> None:
    monkeypatch.setattr(server, "_backend", drawing)
    monkeypatch.setattr(server, "_SETTINGS", replace(server._SETTINGS, semantic_policy=policy))
    for raw in (
        server.cad_delete_entity(server.DeleteEntityInput(handle="999999")),
        server.cad_move_entity(server.MoveEntityInput(handle="999999", dx=1, dy=1)),
    ):
        result = json.loads(raw)
        assert result["ok"] is False and result["error_detail"]["code"] == "NOT_FOUND"


def test_native_missing_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backend = AcadBackend(tmp_path)
    monkeypatch.setattr(backend, "_check_doc", lambda: None)
    monkeypatch.setattr(backend, "_find", lambda handle: None)
    for operation, args in ((backend.delete_entity, ("999",)), (backend.move_entity, ("999", 1, 1))):
        with pytest.raises(CadMcpError) as error:
            operation(*args)
        assert error.value.code == "NOT_FOUND"


def test_units_and_live_entity_count(drawing: CadDocument) -> None:
    for code, label in ((4, "毫米"), (6, "米"), (0, "无单位"), (99, "无法验证")):
        drawing.doc.header["$INSUNITS"] = code
        assert f"单位: {label}\n" in drawing.get_info()
    handle = drawing.draw_line(0, 0, 10, 0)["handle"]
    drawing.delete_entity(handle)
    assert drawing.list_drawings()[0]["entity_count"] == drawing.query_entities()["modelspace_count"] == 0


@pytest.mark.parametrize("angle", [360, 359.999])
def test_aud001_002_003_rotation_and_polar(drawing, angle):
    import math

    h = drawing.draw_line(11, 5, 10, 5)["handle"]
    line = drawing._get_entity(h)
    for degrees, start in [(90, (10, 6, 0)), (-90, (11, 5, 0))]:
        drawing.rotate_entity(h, 10, 5, degrees)
        assert tuple(line.dxf.start) == pytest.approx(start, abs=1e-8)
        assert tuple(line.dxf.end) == pytest.approx((10, 5, 0), abs=1e-8)
    for count in (3, 4):
        drawing.array_polar([h], 10, 5, count, angle)
        for i, copy in enumerate(list(drawing.msp)[1 - count :], 1):
            a = math.radians(angle * i / (count if angle == 360 else count - 1))
            assert tuple(copy.dxf.start) == pytest.approx(
                (10 + math.cos(a), 5 + math.sin(a), 0), abs=1e-8
            )
        assert tuple(line.dxf.start) == pytest.approx((11, 5, 0), abs=1e-8)


def test_aud004_offset_and_diagonal(drawing):
    h = drawing.draw_line(11, 5, 12, 7)["handle"]
    drawing.mirror_entity(h, 10, 0, 10, 1)
    assert tuple(drawing.msp[-1].dxf.start) == pytest.approx((9, 5, 0), abs=1e-8)
    drawing.mirror_entity(h, 11, 5, 12, 7)
    assert tuple(drawing.msp[-1].dxf.start) == pytest.approx((11, 5, 0), abs=1e-8)
    assert tuple(drawing.msp[-1].dxf.end) == pytest.approx((12, 7, 0), abs=1e-8)


@pytest.mark.parametrize(
    ("method", "args"),
    [("copy_linear", (1, 0, 2)), ("array_rect", (3, 1, 1, 1)), ("array_polar", (1, 2, 3))],
)
def test_aud006_007_batches(drawing, monkeypatch, tmp_path, method, args):
    from unittest.mock import Mock

    handles = [drawing.draw_line(i, 0, i, 2)["handle"] for i in (1, 2)]
    with monkeypatch.context() as scope:
        scope.setattr(drawing.msp[1], "copy", Mock(side_effect=RuntimeError("copy")))
        with pytest.raises(RuntimeError):
            getattr(drawing, method)(handles, *args)
        assert len(drawing.msp) == 2
    getattr(drawing, method)(handles, *args)
    assert len(drawing.msp) == 6
    cad = AcadBackend(tmp_path)
    cad._check_doc = lambda: None
    entity = Mock()
    cad._find = lambda h: entity if h == "1" else None
    with pytest.raises(ValueError, match="999"):
        getattr(cad, method)(["1", "999"], *args)
    assert not entity.method_calls


@pytest.mark.parametrize("second", ["010", "999"])
def test_aud008_invalid_block_source(tmp_path, second):
    from unittest.mock import Mock

    cad = AcadBackend(tmp_path)
    cad._check_doc = lambda: None
    cad._block_exists = lambda name: False
    cad.doc = Mock()
    entity = Mock(Handle="A")
    cad._find = lambda h: entity if int(h) == 10 else None
    with pytest.raises(ValueError):
        cad.make_block("A", ["10", second])
    assert not cad.doc.method_calls and not entity.method_calls


def test_aud010_054_055_lossy_edits(drawing):
    a = drawing.msp.add_line((0, 0), (10, 0))
    b = drawing.msp.add_line((5, -1, 2), (5, 1, 2))
    c = drawing.msp.add_line((10, 0, 1), (10, 1, 1))
    wide = drawing.msp.add_lwpolyline([(0, 0, 1, 2, 0), (10, 0, 0, 0, 0)], format="xyseb")
    planar = drawing.msp.add_line((5, -1), (5, 1))
    h = lambda e: drawing._handle_str(e.dxf.handle)
    before = list(wide.get_points("xyseb"))
    with pytest.raises(ValueError):
        drawing.join_polyline([h(a), h(c)])
    with pytest.raises(ValueError):
        drawing.trim(h(a), [h(b)], 1, 0)
    with pytest.raises(ValueError):
        drawing.trim(h(wide), [h(planar)], 1, 0)
    assert list(wide.get_points("xyseb")) == before
    assert a.dxf.end == (10, 0, 0) and c.dxf.start == (10, 0, 1)
    drawing.trim(h(a), [h(planar)], 1, 0)
    assert a.dxf.end == (5, 0, 0)


def test_aud095_unknown_extent(drawing, monkeypatch):
    from types import SimpleNamespace
    from cad_mcp.drawing import document

    assert drawing.get_geometry_extents() == {"empty": True, "entity_count": 0}
    drawing.draw_line(0, 0, 1, 1)
    monkeypatch.setattr(document.bbox, "extents", lambda _: SimpleNamespace(has_data=False))
    with pytest.raises(ValueError):
        drawing.get_geometry_extents()
