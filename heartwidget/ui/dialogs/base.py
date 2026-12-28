"""弹窗公共基类：统一深色玻璃 QSS、统一的选色 / 选文件 / 相对路径工具。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QDialog, QFileDialog

from ... import paths
from ..styles import DIALOG_QSS
from ..theme import to_argb


class GlassDialog(QDialog):
    """所有设置/工具弹窗的基类：自动应用统一 QSS。"""

    def __init__(self, parent=None, title: str = "") -> None:
        super().__init__(parent)
        if title:
            self.setWindowTitle(title)
        self.setStyleSheet(DIALOG_QSS)

    # ------------------------------------------------------------------
    def pick_color(self, initial_argb: str, on_preview=None, title: str = "高级调色器") -> str | None:
        """弹出高级调色器；返回新的 AARRGGBB（取消返回 None）。选色过程中实时回调 on_preview(QColor)。"""
        from .color_picker import ColorPickerDialog
        from ..theme import color as qcolor
        from .placement import place_beside

        dlg = ColorPickerDialog(self, qcolor(initial_argb), on_preview=on_preview, title=title)
        place_beside(self, dlg)
        if dlg.exec():
            return to_argb(dlg.selected_color())
        return None

    @staticmethod
    def relative_to_data(path: str) -> str:
        """尽量转成相对 用户数据 目录的路径（与 C# V17 的存储习惯一致），失败则原样返回。"""
        try:
            return str(Path(path).resolve().relative_to(paths.data_dir().resolve())).replace("/", "\\")
        except Exception:
            return path

    @staticmethod
    def pick_file(parent, title: str, start_dir, file_filter: str) -> str | None:
        path, _ = QFileDialog.getOpenFileName(parent, title, str(start_dir), file_filter)
        return path or None