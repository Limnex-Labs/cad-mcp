"""AutoCAD 图纸生命周期。"""

import os
import time
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple
from cad_mcp.core.open_paths import resolve_open_drawing_path
from cad_mcp.core.runtime import health_metadata, record_error
from cad_mcp.drawing.file_names import _WINDOWS_INVALID_FILENAME_CHARS, _WINDOWS_RESERVED_NAMES
from cad_mcp.dwt.autocad import _safe_get


# 保存格式常量（AutoCAD 文件格式枚举）：64 = ac2018_dwg
SAVE_FORMAT_DWG = 64


class AcadSessionMixin:
    """AutoCAD 图纸生命周期。"""

    def _safe_path(
        self,
        filename: str,
        *,
        default_suffix: str = ".dwg",
        allowed_suffixes: Sequence[str] = (".dwg", ".dxf"),
    ) -> Path:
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
        normalized_allowed = tuple(suffix.lower() for suffix in allowed_suffixes)
        if not candidate.suffix:
            candidate = candidate.with_suffix(default_suffix)
        elif candidate.suffix.lower() not in normalized_allowed:
            expected = "、".join(normalized_allowed)
            raise ValueError(f"文件扩展名非法，应为 {expected}: {filename}")
        if len(candidate.name.encode("utf-16-le")) // 2 > 255:
            raise ValueError(f"文件名过长: {filename}")
        root = self.drawings_dir.resolve()
        path = candidate.resolve()
        if not path.is_relative_to(root):
            raise ValueError(f"文件名非法: {filename}")
        return path

    @staticmethod
    def _lock_paths(path: Path) -> Tuple[Path, Path]:
        """Return AutoCAD's sibling lock paths without deleting either file."""

        return path.with_suffix(".dwl"), path.with_suffix(".dwl2")

    def _assert_no_external_lock(self, path: Path) -> None:
        locks = [lock for lock in self._lock_paths(path) if lock.exists()]
        if locks:
            raise PermissionError(
                "检测到 AutoCAD 文档锁，无法证明它是残留文件；为避免损坏并发编辑，"
                "不会自动删除或绕过。请先在占用该文件的 AutoCAD 中关闭图纸，再重试。"
                f" 锁文件: {', '.join(str(lock) for lock in locks)}"
            )

    def _resolve_new_drawing_template(self, acad,
                                      template_path: Optional[str] = None) -> Tuple[Path, str]:
        """解析新建模板：显式路径优先，否则读取 AutoCAD 的 QNEW 默认模板。"""
        if template_path:
            raw = os.path.expandvars(template_path.strip())
            source = "explicit"
            template = Path(raw).expanduser()
            if not template.is_absolute():
                raise ValueError("template_path 必须是 .dwt 文件的完整绝对路径")
        else:
            try:
                raw = str(acad.Preferences.Files.QNewTemplateFile).strip()
            except Exception as exc:
                raise RuntimeError(
                    "无法读取 AutoCAD 的快速新建默认模板设置（QNewTemplateFile）") from exc
            if not raw:
                raise RuntimeError(
                    "AutoCAD 尚未设置快速新建默认模板。请在“选项→文件→样板设置→"
                    "快速新建的默认样板文件名”中配置，或向 cad_new_drawing 传入 template_path。")
            raw = os.path.expandvars(raw)
            source = "cad_qnew"
            template = Path(raw).expanduser()
            if not template.is_absolute():
                try:
                    template_dir = Path(str(acad.Preferences.Files.TemplateDwgPath))
                    template = template_dir / template
                except Exception as exc:
                    raise RuntimeError(
                        f"AutoCAD 返回了相对模板路径，但无法读取样板目录: {raw}") from exc

        template = template.resolve()
        if template.suffix.lower() != ".dwt":
            raise ValueError(f"新建模板必须是 .dwt 文件: {template}")
        if not template.is_file():
            raise FileNotFoundError(f"新建模板不存在或不可访问: {template}")
        return template, source

    def new_drawing(self, filename: str,
                    template_path: Optional[str] = None) -> Dict[str, Any]:
        """连接 AutoCAD，使用显式模板或 CAD 的 QNEW 默认模板新建文档。"""
        # 先校验文件名，避免文件名错误时已经在 AutoCAD 中创建空白文档。
        path = self._safe_path(filename, allowed_suffixes=(".dwg",))
        if path.exists():
            raise FileExistsError(f"目标文件已存在，未新建也未覆盖: {path}")
        self._assert_no_external_lock(path)
        acad = self._connect()
        self._wait_acad_ready(acad)
        template, template_source = self._resolve_new_drawing_template(acad, template_path)
        self._own_document = False
        doc = None
        add_error = None
        try:
            before_count = acad.Documents.Count
        except Exception:
            before_count = None

        # AutoCAD 偶尔会在 Documents.Add 已创建文档后才返回 COM 异常。
        # 只有确认文档数量增加，才允许通过 ActiveDocument 找回这次新建的文档。
        for attempt in range(3):
            try:
                new = acad.Documents.Add(str(template))
                _ = new.ModelSpace          # 验证返回的文档对象确实可用
                doc = new
                break
            except Exception as e:
                add_error = e
                created_after_error = False
                if before_count is not None:
                    for _ in range(5):
                        try:
                            if acad.Documents.Count > before_count:
                                created_after_error = True
                                self._wait_acad_ready(acad)
                                candidate = acad.ActiveDocument
                                _ = candidate.ModelSpace
                                doc = candidate
                                break
                        except Exception:
                            pass
                        time.sleep(1)
                # 已确认文档数量增加但无法重新获取对象时，不再重复 Add，避免多建空白文档。
                if created_after_error and doc is None:
                    break
                if doc is not None or attempt == 2:
                    break
                self._wait_acad_ready(acad)

        if doc is None:
            raise RuntimeError(
                f"AutoCAD 新建文档失败（文件名: {path.name}，模板: {template}）："
                f"{add_error}") from add_error
        self._own_document = True
        # 新建文档尚未 SaveAs 到目标路径，不能用 filename 校验 FullName。
        self._use_doc(doc)
        self._ensure_chinese_textstyle()
        self.current_path = path
        return {
            "message": "已在 AutoCAD 使用模板新建文档（DWG 模式）",
            "path": str(self.current_path),
            "mode": "acad",
            "template_path": str(template),
            "template_source": template_source,
        }

    def open_drawing(self, filename: str) -> str:
        """在 AutoCAD 中打开已有图纸文件（dwg 或 dxf）。"""
        path = resolve_open_drawing_path(
            filename,
            allowed_suffixes=(".dwg", ".dxf"),
            resolve_filename=self._safe_path,
        )
        acad = self._connect()
        doc = self._find_open_document(acad, path)
        opened_here = False
        if doc is None:
            self._assert_no_external_lock(path)
            doc = acad.Documents.Open(str(path))
            opened_here = True
        if bool(_safe_get(doc, "ReadOnly", False)):
            if opened_here:
                try:
                    doc.Close(False)
                except Exception:
                    pass
            raise PermissionError(
                f"AutoCAD 以只读方式打开了 {path.name}；未绑定为可写当前图纸")
        self._use_doc(doc, expected_path=path)
        self.current_path = path
        count = self.msp.Count
        return f"已在 AutoCAD 打开 {path.name}，模型空间共 {count} 个图元"

    def save(self) -> str:
        """保存当前文档为 DWG。

        新建文档（未关联路径）用 SaveAs 指定文件名；从文件打开的文档用 Save 覆盖
        （AutoCAD 对已打开的文档执行 SaveAs 到同一路径会报"保存文档时出错"）。
        """
        self._check_doc()
        original_path = self.current_path
        path = (original_path.with_suffix(".dwg")
                if original_path.suffix.lower() == ".dxf" else original_path)
        converting = path != original_path
        if converting and path.exists():
            raise FileExistsError(f"DWG 目标已存在，未覆盖: {path}")
        if converting:
            self._assert_no_external_lock(path)
        try:
            if self._own_document or converting:
                self.doc.SaveAs(str(path), SAVE_FORMAT_DWG)
            else:
                self.doc.Save()
        except Exception as exc:
            raise RuntimeError(f"保存失败: {path}: {exc}") from exc
        try:
            actual_path = Path(str(self.doc.FullName)).resolve()
        except Exception as exc:
            raise RuntimeError(f"保存后无法核实实际文档路径: {path}: {exc}") from exc
        if str(actual_path).casefold() != str(path.resolve()).casefold():
            raise RuntimeError(
                f"保存后文档路径不一致，预期 {path.resolve()}，实际 {actual_path}")
        self.current_path = path
        return f"已保存: {path}"

    def save_as(self, filename: str, overwrite: bool = False) -> Dict[str, Any]:
        """把当前文档另存到受控图纸目录，不允许静默覆盖。"""
        self._check_doc()
        path = self._safe_path(filename, allowed_suffixes=(".dwg",))
        if self.current_path and path.resolve() == self.current_path.resolve():
            raise ValueError("另存目标与当前图纸相同；请使用 cad_save_drawing")
        if path.exists() and not overwrite:
            raise FileExistsError(f"目标文件已存在，未覆盖: {path}")
        if self.acad is not None and self._find_open_document(self.acad, path) is not None:
            raise PermissionError(f"另存目标已在 AutoCAD 中打开，未覆盖: {path}")
        self._assert_no_external_lock(path)
        self.doc.SaveAs(str(path), SAVE_FORMAT_DWG)
        self.current_path = path
        return {"message": f"已另存为: {path}", "path": str(path), "mode": "acad"}

    def health(self, reconnect: bool = False) -> Dict[str, Any]:
        """检查当前 COM 连接；仅在 reconnect=True 时尝试建立或恢复连接。"""
        if reconnect:
            self._ensure_connected()
        if self.acad is None:
            return {
                "mode": "acad",
                "connected": False,
                "document_open": False,
                "document_state": "closed",
                "is_quiescent": None,
                **health_metadata("acad"),
            }
        try:
            count = int(self.acad.Documents.Count)
            quiet = bool(self.acad.GetAcadState().IsQuiescent)
            return {
                "mode": "acad",
                "connected": True,
                "document_open": self.doc is not None,
                "document_state": "open" if self.doc is not None else "closed",
                "document_count": count,
                "is_quiescent": quiet,
                "file": self.current_path.name if self.current_path else None,
                **health_metadata("acad"),
            }
        except Exception as exc:
            detail = record_error(exc, "cad_health_probe")
            return {
                "mode": "acad",
                "connected": False,
                "document_open": False,
                "document_state": "unavailable",
                "is_quiescent": None,
                "error": str(exc),
                "error_id": detail["request_id"],
                **health_metadata("acad"),
            }

    def _maybe_release_acad(self) -> None:
        """关闭文档后保留仍可用的精确应用引用，仅在 COM 已失效时清空。"""
        if self.acad is None:
            return
        try:
            _ = int(self.acad.Documents.Count)
        except Exception:
            self.acad = None

    def close_document(self, save: bool = False) -> str:
        """关闭本实例新建的文档（用于测试清理）。只关自己新建的，绝不关用户文档。"""
        if self._own_document and self.doc is not None:
            try:
                name = self.doc.Name
                if save:
                    self.save()
                self.doc.Close(False)
                self.doc = None
                self.msp = None
                self._own_document = False
                self._maybe_release_acad()
                return f"已关闭测试文档 {name}"
            except Exception as exc:
                raise RuntimeError(f"关闭文档失败: {exc}") from exc
        return "没有需要关闭的本实例文档"

    def close_drawing(self, save: bool = False) -> str:
        """关闭当前 AutoCAD 文档（用户主动关闭）。save=True 保存后关，False 不保存。"""
        self._ensure_connected()
        if self.doc is None:
            return "当前没有打开的 AutoCAD 文档"
        name = self.doc.Name
        try:
            if save:
                self.save()
            self.doc.Close(False)
        except Exception as exc:
            raise RuntimeError(f"关闭文档失败: {exc}") from exc
        self.doc = None
        self.msp = None
        self._own_document = False
        self._maybe_release_acad()
        return f"已关闭文档 {name}" + ("（已保存）" if save else "")

    def quit(self) -> str:
        """只退出当前已连接的精确 AutoCAD 实例，绝不为退出操作新建或接管实例。"""
        if self.acad is None:
            self._release_autocad_lock()
            return "未连接 AutoCAD；未启动或接管任何实例"
        try:
            self.acad.Quit()
        except Exception as exc:
            raise RuntimeError(f"退出失败（可能 CAD 正忙）: {exc}") from exc
        self.acad = None
        self.doc = None
        self.msp = None
        self.current_path = None
        self._own_document = False
        self._undo_mark_open = False
        self._release_autocad_lock()   # 释放操作锁，其他客户端可接上
        return "已退出 AutoCAD，文件锁已释放"
