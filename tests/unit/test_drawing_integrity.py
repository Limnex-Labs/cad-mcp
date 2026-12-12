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
