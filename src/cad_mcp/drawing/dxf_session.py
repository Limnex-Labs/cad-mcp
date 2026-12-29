"""DXF 图纸生命周期。"""

import ezdxf
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional
from uuid import uuid4
from cad_mcp.core.open_paths import resolve_open_drawing_path
from cad_mcp.core.runtime import health_metadata
from cad_mcp.drawing.file_names import _WINDOWS_INVALID_FILENAME_CHARS, _WINDOWS_RESERVED_NAMES
from cad_mcp.dwt.contracts import build_drawing_settings_payload


# 单位常量（ezdxf $INSUNITS）：4 = 毫米
UNIT_MM = 4

# 预设图层
LAYER_WALL = "WALL"
LAYER_DIM = "DIM"
LAYER_FURNITURE = "FURNITURE"
LAYER_TEXT = "TEXT"
LAYER_FILL = "FILL"

# 预设图层颜色（AutoCAD 索引色号）
LAYER_COLORS = {
    LAYER_WALL: 7,       # 白/黑
    LAYER_DIM: 2,        # 黄
    LAYER_FURNITURE: 5,  # 蓝
    LAYER_TEXT: 4,       # 青
    LAYER_FILL: 6,       # 品红
}


class DxfSessionMixin:
    """DXF 图纸生命周期。"""

    _SESSION_FIELDS = ("doc", "msp", "current_path", "active_layer",
                       "active_textstyle", "active_dimstyle", "_environment_revision")

    def _stash_drawing(self):
        if self.drawing_id is not None:
            self._drawings[self.drawing_id] = {
                name: getattr(self, name, None) for name in self._SESSION_FIELDS}

    @staticmethod
    def _path_key(path):
        return os.path.normcase(str(Path(path).resolve()))

    def _opened_at(self, path):
        self._stash_drawing()
        key = self._path_key(path)
        return next((identity for identity, state in self._drawings.items()
                     if self._path_key(state["current_path"]) == key), None)

    def list_drawings(self):
        """List retained in-memory drawings without saving any of them."""
        self._stash_drawing()
        return [{"drawing_id": identity, "path": str(state["current_path"]),
                 "active": identity == self.drawing_id, "entity_count": len(state["msp"])}
                for identity, state in self._drawings.items()]

    def activate_drawing(self, drawing_id):
        if drawing_id not in self._drawings:
            raise ValueError("图纸 ID 不存在或已经关闭")
        self._stash_drawing()
        self.drawing_id = drawing_id
        for name, value in self._drawings[drawing_id].items():
            setattr(self, name, value)
        return {"drawing_id": drawing_id, "path": str(self.current_path)}

    # ---------- 路径安全 ----------

    def _safe_path(self, filename: str) -> Path:
        """验证单个 DXF 文件名，并将结果限定在图纸目录内。"""
        if not isinstance(filename, str):
            raise ValueError("文件名必须是字符串")
        name = filename
        if (not name or name in {".", ".."} or Path(name).name != name
                or name[-1] in {" ", "."}
                or any(char in _WINDOWS_INVALID_FILENAME_CHARS or ord(char) < 32
                       for char in name)
                or len(name.encode("utf-16-le")) // 2 > 255):
            raise ValueError(f"文件名非法: {filename}")
        device_name = name.split(".", 1)[0].rstrip(" .").upper()
        if device_name in _WINDOWS_RESERVED_NAMES:
            raise ValueError(f"文件名使用了 Windows 保留名称: {filename}")
        candidate = self.drawings_dir / name
        if not candidate.suffix:
            candidate = candidate.with_suffix(".dxf")
        elif candidate.suffix.lower() != ".dxf":
            raise ValueError(f"DXF 模式只接受 .dxf 文件名: {filename}")
        if len(candidate.name.encode("utf-16-le")) // 2 > 255:
            raise ValueError(f"文件名过长: {filename}")
        root = self.drawings_dir.resolve()
        path = candidate.resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"文件名非法: {filename}")
        return path

    @staticmethod
    def _handle_str(handle_hex: str) -> str:
        """统一句柄显示：十六进制 → 十进制字符串。"""
        return str(int(handle_hex, 16))

    # ---------- 文档管理 ----------

    @staticmethod
    def _save_verified(doc: ezdxf.document.Drawing, path: Path, *, overwrite: bool) -> None:
        """在目标目录完整写出并重新打开 DXF，验证通过后再发布。"""
        original = doc.filename
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".dxf", delete=False) as stream:
            temporary = Path(stream.name)
        try:
            doc.saveas(temporary)
            ezdxf.readfile(temporary)
            if overwrite:
                temporary.replace(path)
            elif os.name == "nt":
                # Windows 的重命名在目标已存在时失败，避免覆盖并发创建的文件。
                temporary.rename(path)
            else:
                os.link(temporary, path)
            doc.filename = str(path)
        except Exception:
            doc.filename = original
            raise
        finally:
            temporary.unlink(missing_ok=True)

    def new_drawing(self, filename: str,
                    template_path: Optional[str] = None) -> Dict[str, Any]:
        """新建空白 DXF；DWT 模板只属于 acad 模式。"""
        if template_path:
            raise ValueError("template_path 仅适用于 acad 模式；dxf 模式不能加载 .dwt 模板")
        path = self._safe_path(filename)
        opened = self._opened_at(path)
        if opened is not None:
            return {"message": "已复用打开的图纸，保留未保存修改", "mode": "dxf",
                    **self.activate_drawing(opened)}
        if path.suffix.lower() != ".dxf":
            path = path.with_suffix(".dxf")
        if path.exists():
            raise ValueError(f"文件已存在: {path.name}（如需修改请用打开图纸）")
        doc = ezdxf.new("R2010", setup=True)
        doc.encoding = "utf-8"               # 中文文字不乱码
        doc.header["$INSUNITS"] = UNIT_MM    # 毫米
        # 中文字体样式：gbenor.shx 正体 + gbcbig.shx 大字体，AutoCAD 打开时中文不乱码
        if "GB" not in doc.styles:
            doc.styles.new("GB", dxfattribs={"font": "gbenor.shx", "bigfont": "gbcbig.shx"})
        doc.header["$TEXTSTYLE"] = "GB"
        for name, color in LAYER_COLORS.items():
            if name not in doc.layers:
                doc.layers.add(name, color=color)
        doc.header["$CLAYER"] = LAYER_WALL
        # Prepare and persist the new drawing before changing the active session.
        self._save_verified(doc, path, overwrite=False)
        self._stash_drawing()
        self.drawing_id = uuid4().hex
        self._environment_revision = None
        self.doc = doc
        self.msp = doc.modelspace()
        self.current_path = path
        self.active_layer = LAYER_WALL
        self.active_textstyle = "GB"
        self.active_dimstyle = "Standard"
        self._stash_drawing()
        message = f"已保存: {self.current_path}"
        return {
            "drawing_id": self.drawing_id,
            "message": message,
            "path": str(self.current_path),
            "mode": "dxf",
            "template_path": None,
            "template_source": "ezdxf_r2010",
        }

    def open_drawing(self, filename: str) -> str:
        """打开已有 DXF 图纸。"""
        path = resolve_open_drawing_path(
            filename,
            allowed_suffixes=(".dxf",),
            resolve_filename=self._safe_path,
        )
        opened = self._opened_at(path)
        if opened is not None:
            self.activate_drawing(opened)
            return f"已切换到 {path.name}，保留内存中的 {len(self.msp)} 个图元"
        doc = ezdxf.readfile(path)
        self._stash_drawing()
        self.drawing_id = uuid4().hex
        self._environment_revision = None
        self.doc = doc
        self.msp = self.doc.modelspace()
        self.current_path = path
        self.active_layer = self.doc.header.get("$CLAYER", LAYER_WALL)
        self.active_textstyle = self.doc.header.get("$TEXTSTYLE", "GB")
        self.active_dimstyle = self.doc.header.get("$DIMSTYLE", "Standard")
        self._stash_drawing()
        return f"已打开 {path.name}，共 {len(self.msp)} 个图元"

    def save(self) -> str:
        """保存当前图纸。"""
        self._check_doc()
        self._save_verified(self.doc, self.current_path, overwrite=True)
        return f"已保存: {self.current_path}"

    def close_drawing(self, save: bool = False) -> str:
        """显式保存或放弃当前内存文档，然后释放 DXF 后端状态。"""
        if self.doc is None:
            return "当前没有打开的 DXF 图纸"
        path = self.current_path
        if save:
            self.save()
        self._drawings.pop(self.drawing_id, None)
        self.drawing_id = None
        self.doc = None
        self.msp = None
        self.current_path = None
        self.active_layer = LAYER_WALL
        self.active_textstyle = "GB"
        self.active_dimstyle = "Standard"
        self._environment_revision = None
        if self._drawings:
            self.activate_drawing(next(reversed(self._drawings)))
        action = "已保存并关闭" if save else "已放弃内存修改并关闭"
        return f"{action}: {path}"

    def save_as(self, filename: str, overwrite: bool = False) -> Dict[str, Any]:
        """把当前 DXF 另存到受控图纸目录，不允许静默覆盖。"""
        self._check_doc()
        path = self._safe_path(filename)
        opened = self._opened_at(path)
        if opened is not None and opened != self.drawing_id:
            raise ValueError("目标路径属于另一张打开的图纸，请先关闭该图纸")
        if path.suffix.lower() != ".dxf":
            path = path.with_suffix(".dxf")
        if path.exists() and not overwrite:
            raise FileExistsError(f"目标文件已存在，未覆盖: {path}")
        self._save_verified(self.doc, path, overwrite=overwrite)
        self.current_path = path
        self._stash_drawing()
        return {"message": f"已另存为: {path}", "path": str(path), "mode": "dxf",
                "drawing_id": self.drawing_id}

    def clone_template_drawing(self, source_path: str, output_filename: str,
                               expected_sha256: Optional[str] = None,
                               overwrite: bool = False) -> Dict[str, Any]:
        raise NotImplementedError(
            "DWG 模板克隆仅 acad 模式支持；DXF 模式不能用重画图框替代")

    def get_info(self) -> str:
        """当前图纸信息：文件名、单位、图层、图元统计。"""
        if self.doc is None:
            return "当前没有打开的图纸"
        layers = [lay.dxf.name for lay in self.doc.layers]
        counts: Dict[str, int] = {}
        for e in self.msp:
            t = e.dxftype()
            counts[t] = counts.get(t, 0) + 1
        fname = self.current_path.name if self.current_path else "未保存"
        units = self.get_drawing_settings()["insertion_units"]
        label = {"millimeters": "毫米", "centimeters": "厘米", "meters": "米",
                 "inches": "英寸", "feet": "英尺", "unitless": "无单位"}.get(units, units or "无法验证")
        return (
            f"文件: {fname}\n"
            f"单位: {label}\n"
            f"图层({len(layers)}): {', '.join(layers)}\n"
            f"图元统计: {', '.join(f'{k}×{v}' for k, v in counts.items())}"
        )

    def get_drawing_settings(self) -> Dict[str, Any]:
        """读取 DXF 头变量；缺失字段明确列入 unverified_fields。"""

        self._check_doc()
        raw: Dict[str, Any] = {}
        for variable in (
            "INSUNITS", "MEASUREMENT", "LUNITS", "LUPREC", "AUNITS",
            "AUPREC", "DIMASSOC", "MIRRTEXT", "LWDISPLAY", "PSTYLEMODE",
        ):
            try:
                raw[variable] = self.doc.header[f"${variable}"]
            except Exception:
                pass
        try:
            current_layer = str(self.doc.header["$CLAYER"])
        except Exception:
            current_layer = None
        try:
            current_layout = str(self.doc.header["$CTAB"])
        except Exception:
            current_layout = None
        return build_drawing_settings_payload(
            "dxf", raw, current_layer, current_layout
        )

    def health(self, reconnect: bool = False) -> Dict[str, Any]:
        return {
            "mode": "dxf",
            "connected": True,
            "document_open": self.doc is not None,
            "document_state": "open" if self.doc is not None else "closed",
            "file": self.current_path.name if self.current_path else None,
            **health_metadata("dxf"),
        }
