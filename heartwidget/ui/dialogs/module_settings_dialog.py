"""模块独立设置窗口（480×420）——按 C# V17 ModuleSettingsDialog 全息无边框面板复刻。

每个分区齿轮打开各自独立的顶层窗口，不再共用「音乐播放逻辑」：
  幻域投影 → 背景预设（5 槽：保存当前背景 / 应用）
  灵魂同步率 → 占位页「功能暂未开放」
  霓虹光谱 → 字体预设（5 槽：保存当前字体样式 / 应用）
  神经链路 → 组合预设（5 槽：全息装饰 + 波形线 / 保存 / 应用）
  全息视界 → 不走本窗口，由设置页齿轮打开 MusicLogicDialog
提线木偶分区没有齿轮入口。
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QDialog

from ...config.presets import (
    MODULE_BG,
    MODULE_FONT,
    MODULE_LINK,
    PRESET_COUNT,
    ROMAN_NAMES,
    apply_preset,
    has_preset,
    preset_summary,
    save_preset,
    supports_presets,
)
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import chamfer_path, draw_text, lin_grad, rgb
from .cyber_frame import paint_neon_button
from .hud_paint import draw_close_button, draw_holo_title, draw_section_title
from .hud_shell import begin_hud_dialog, end_hud_dialog

MW, MH = 480.0, 420.0
_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_ROW_X, _ROW_Y0, _ROW_W, _ROW_H, _ROW_STEP = 26.0, 104.0, MW - 52.0, 48.0, 54.0
_LABEL_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_SMALL_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_BTN_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]

MODULE_TITLES: dict[int, str] = {
    0: "幻域投影",
    1: "灵魂同步率",
    2: "霓虹光谱",
    3: "神经链路",
    4: "全息视界",
    5: "提线木偶",
    6: "声波律动",
}

_PRESET_HINTS: dict[int, str] = {
    MODULE_BG: "保存当前已确定的背景颜色与模式；点击「应用」立即还原。",
    MODULE_FONT: "保存当前霓虹光谱的字体样式与渐变色；点击「应用」立即还原。",
    MODULE_LINK: "保存当前全息装饰组合与波形线样式；点击「应用」立即还原。",
}

def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def row_rect(i: int) -> QRectF:
    return QRectF(_ROW_X, _ROW_Y0 + i * _ROW_STEP, _ROW_W, _ROW_H)


def save_rect(i: int) -> QRectF:
    r = row_rect(i)
    return QRectF(r.right() - 144.0, r.y() + 11.0, 60.0, 26.0)


def apply_rect(i: int) -> QRectF:
    r = row_rect(i)
    return QRectF(r.right() - 78.0, r.y() + 11.0, 60.0, 26.0)


def build_module_backdrop() -> QPixmap:
    """模块设置窗不再预渲染不透明底图：由 HUD 壳层按背景不透明度实时绘制。"""
    pix = QPixmap(int(MW), int(MH))
    pix.fill(Qt.transparent)
    return pix


class ModuleSettingsDialog(QDialog):
    """单个分区的独立设置窗口；父窗口为 SettingsDialog（共享其配置草稿）。"""

    def __init__(self, parent, *, module_id: int, title: str, cfg,
                 on_changed=None, on_persist_preset=None) -> None:
        super().__init__(parent)
        self.module_id = int(module_id)
        self.module_title = title or "模块"
        self.cfg = cfg
        self._on_changed = on_changed
        self._on_persist_preset = on_persist_preset
        self.has_presets = supports_presets(self.module_id)
        self._status_msg = ""
        self._last_apply = -1
        self._hot_hit = 0
        self._drag = False
        self._drag_off = QPointF()

        self.setWindowTitle(self.module_title + "设置")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_module_backdrop()
        self.setMouseTracking(True)

    # ------------------------------------------------------------------
    # 预设 / 命中逻辑（与 C# ModuleSettingsDialog 对应）
    # ------------------------------------------------------------------
    def has_preset(self, idx: int) -> bool:
        return self.has_presets and has_preset(self.cfg, self.module_id, idx)

    def summary(self, idx: int) -> str:
        return preset_summary(self.cfg, self.module_id, idx) if self.has_presets else ""

    def save_preset(self, idx: int) -> bool:
        if not self.has_presets or not save_preset(self.cfg, self.module_id, idx):
            return False
        self._status_msg = "已保存到预设" + ROMAN_NAMES[idx]
        if callable(self._on_persist_preset):
            try:
                self._on_persist_preset(self.module_id)
            except Exception:
                pass
        self.update()
        return True

    def apply_preset(self, idx: int) -> bool:
        if not self.has_presets or not apply_preset(self.cfg, self.module_id, idx):
            return False
        self._last_apply = idx
        self._status_msg = "已应用预设" + ROMAN_NAMES[idx]
        if callable(self._on_changed):
            try:
                self._on_changed()
            except Exception:
                pass
        self.update()
        return True

    def _hit_test(self, pos: QPointF) -> int:
        if _CLOSE_RECT.contains(pos):
            return 99
        if not self.has_presets:
            return 0
        for i in range(PRESET_COUNT):
            if save_rect(i).contains(pos):
                return 1 + i
            if apply_rect(i).contains(pos) and self.has_preset(i):
                return 6 + i
        return 0

    # ------------------------------------------------------------------
    # 事件
    # ------------------------------------------------------------------
    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_hit:
            self._hot_hit = 0
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        hh = self._hit_test(pos)
        if hh == 99:
            self.close()
            return
        if pos.y() < 44.0:
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        if 1 <= hh <= 5:
            self.save_preset(hh - 1)
            return
        if 6 <= hh <= 10:
            idx = hh - 6
            if self.has_preset(idx):
                self.apply_preset(idx)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        hh = self._hit_test(pos)
        if pos.y() < 44.0 and hh == 0:
            if self._hot_hit:
                self._hot_hit = 0
                self.update()
            self.setCursor(Qt.SizeAllCursor)
            return
        if hh != self._hot_hit:
            self._hot_hit = hh
            self.update()
        self.setCursor(Qt.PointingHandCursor if hh else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, MW, MH, scope="settings")
        self._paint_content(p)
        end_hud_dialog(p, cfg, synced, MW, MH, scope="settings", dpr=self.devicePixelRatioF())
        p.end()

    def _paint_frame(self, p: QPainter) -> None:
        """兼容旧调用：外框/底板已由 begin_hud_dialog 统一绘制。"""

    def _paint_content(self, p: QPainter) -> None:
        tk = current_tokens()
        draw_holo_title(p, self.module_title + " · 设置", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(220, 19, MW - 282, 16), "HOLO // MODULE SETTINGS", 9.5,
                  rgb(134, 156, 192), families=_SMALL_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_close_button(p, _CLOSE_RECT, hot=self._hot_hit == 99)

        if not self.has_presets:
            draw_section_title(p, "设置页面", 26.0, 57.0, 0.0, 0)
            card = QRectF(26, 86, MW - 52, 88)
            draw_aux_panel(p, card, role="card", radius=9.0, tokens=tk)
            draw_text(p, QRectF(card.x() + 18, card.y() + 16, card.width() - 36, 20),
                      "功能暂未开放", 12.5, rgb(240, 248, 255), families=_LABEL_FAM)
            draw_text(p, QRectF(card.x() + 18, card.y() + 40, card.width() - 36, 16),
                      "此分区设置页面已预留，后续逻辑将在此接入。", 9.5,
                      rgb(146, 172, 204), families=_SMALL_FAM)
            draw_text(p, QRectF(card.x() + 18, card.y() + 58, card.width() - 36, 16),
                      "当前选项可直接在已展开的分区面板内调整。", 9.5,
                      rgb(146, 172, 204), families=_SMALL_FAM)
            return

        draw_section_title(p, "预设管理", 26.0, 57.0, 0.0, 0)
        hint = _PRESET_HINTS.get(self.module_id, "")
        draw_text(p, QRectF(26, 81, MW - 52, 16), hint, 9.5, rgb(146, 172, 204),
                  families=_SMALL_FAM)
        if self._status_msg:
            draw_text(p, QRectF(MW - 220, 60, 194, 16), self._status_msg, 9.5,
                      rgb(162, 244, 255), families=_SMALL_FAM,
                      align=Qt.AlignRight | Qt.AlignVCenter)

        for i in range(PRESET_COUNT):
            self._paint_preset_row(p, i)

    def _paint_preset_row(self, p: QPainter, i: int) -> None:
        row = row_rect(i)
        filled = self.has_preset(i)
        row_hot = self._hot_hit in (1 + i, 6 + i)
        applied = self._last_apply == i
        tk = current_tokens()
        # 预设行是纯容器底板：接入统一 card / selected / hover Token，文字与按钮语义色保持不变。
        draw_aux_panel(p, row, role="card", radius=9.0,
                       selected=applied, hover=row_hot, tokens=tk)

        draw_text(p, QRectF(row.x() + 14, row.y() + 6, 58, 20),
                  "预设" + ROMAN_NAMES[i], 12.5,
                  rgb(236, 246, 255) if filled else rgb(150, 172, 200), families=_LABEL_FAM)
        draw_text(p, QRectF(row.x() + 14, row.y() + 26, 58, 14),
                  "已保存" if filled else "空位", 9.5,
                  rgb(126, 224, 244) if filled else rgb(112, 134, 162), families=_SMALL_FAM)
        text_rect = QRectF(row.x() + 78, row.y() + 10, row.width() - 236, 28)
        draw_text(p, text_rect, self.summary(i), 9.5,
                  rgb(200, 222, 246) if filled else rgb(118, 138, 166),
                  families=_SMALL_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        self._paint_preset_button(p, save_rect(i), "保存", False, self._hot_hit == 1 + i, True)
        self._paint_preset_button(p, apply_rect(i), "应用", True, self._hot_hit == 6 + i, filled)

    def _paint_preset_button(self, p: QPainter, r: QRectF, text: str,
                             primary: bool, is_hot: bool, enabled: bool) -> None:
        paint_neon_button(p, r, text, primary=primary, hot=is_hot, enabled=enabled, px=11.0)

    def _paint_close_button(self, p: QPainter) -> None:
        """关闭入口已统一到右上角四段式空心 ×（见 _paint_content）。"""