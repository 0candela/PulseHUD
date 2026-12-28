"""整体预设窗口（620×620）：0 档自动保存 + 1~5 档手动整体预设。

- 0 档：自动保存，每次设置窗「保存并应用」/右上角关闭自动保存时更新，只能恢复不能覆盖/清空。
- 1~5 档：把当前设置草稿的全部参数保存为独立整体预设；应用时恢复全部设置到设置草稿并即时预览。
- 存储完全独立于 background.ini 的 bgp* / lnkp* / fntp* 模块预设。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QPainter, QPen
from PySide6.QtWidgets import QDialog

from ...config.global_presets import (
    AUTO_SLOT,
    MANUAL_SLOT_COUNT,
    GlobalPresetStore,
)
from ...config.settings import BgCfg
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import chamfer_path, draw_text, lin_grad, rgb, rounded_path
from .hud_paint import draw_close_button, draw_holo_title
from .hud_shell import begin_hud_dialog, end_hud_dialog

MW, MH = 620.0, 620.0
_ROW_X, _ROW_Y0, _ROW_W, _ROW_H, _ROW_GAP = 28.0, 86.0, 564.0, 68.0, 8.0
_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_ACCENT_A = rgb(56, 232, 255)
_ACCENT_B = rgb(244, 114, 182)
_BTN_W, _BTN_H = 54.0, 26.0
_BTN_GAP = 6.0


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def slot_rect(idx: int) -> QRectF:
    i = max(0, min(MANUAL_SLOT_COUNT, int(idx)))
    return QRectF(_ROW_X, _ROW_Y0 + i * (_ROW_H + _ROW_GAP), _ROW_W, _ROW_H)


def restore_rect() -> QRectF:
    r = slot_rect(AUTO_SLOT)
    return QRectF(r.right() - 14.0 - 72.0, r.y() + 21.0, 72.0, _BTN_H)


def _manual_btn_rect(idx: int, pos: int) -> QRectF:
    """pos: 0=保存 1=应用 2=清空。"""
    r = slot_rect(idx)
    total = _BTN_W * 3 + _BTN_GAP * 2
    x0 = r.right() - 14.0 - total
    return QRectF(x0 + pos * (_BTN_W + _BTN_GAP), r.y() + 21.0, _BTN_W, _BTN_H)


def save_rect(idx: int) -> QRectF:
    return _manual_btn_rect(idx, 0)


def apply_rect(idx: int) -> QRectF:
    return _manual_btn_rect(idx, 1)


def clear_rect(idx: int) -> QRectF:
    return _manual_btn_rect(idx, 2)


class GlobalPresetsDialog(QDialog):
    def __init__(self, parent=None, *, cfg: BgCfg, cfg_path, on_changed=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._on_changed = on_changed
        self._cfg_path = cfg_path
        self.store = GlobalPresetStore.for_cfg_path(cfg_path)
        # 首次使用时用当前已保存配置初始化 0 档（自动保存）
        try:
            fallback = BgCfg.load_or_recover(cfg_path)
            self.store.ensure_auto(fallback)
        except Exception:
            pass
        self._hover = None
        self._drag = False
        self._drag_off = QPointF()
        self._status = ""
        self._last_applied = -1
        self._infos: dict[int, dict] = {}

        self.setWindowTitle("整体预设")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self.setMouseTracking(True)
        self._refresh()

    # ------------------------------------------------------------------
    def _refresh(self) -> None:
        if hasattr(self.store, "slot_infos"):
            self._infos = self.store.slot_infos(MANUAL_SLOT_COUNT)
        else:
            self._infos = {i: self.store.slot_info(i) for i in range(0, MANUAL_SLOT_COUNT + 1)}
        self.update()

    def slot_data(self, idx: int) -> dict:
        """供测试/调用方读取档位缓存信息。"""
        return dict(self._infos.get(int(idx)) or {"exists": False, "summary": "", "saved_at": "", "cfg": None})

    def _hit_test(self, pos: QPointF):
        if _CLOSE_RECT.contains(pos):
            return ("close", None)
        if restore_rect().contains(pos):
            return ("restore_auto", AUTO_SLOT)
        for i in range(1, MANUAL_SLOT_COUNT + 1):
            if save_rect(i).contains(pos):
                return ("save", i)
            if apply_rect(i).contains(pos):
                return ("apply", i)
            if clear_rect(i).contains(pos):
                return ("clear", i)
        return None

    def _apply_cfg(self, snapshot: BgCfg) -> None:
        # 设置窗持有同一个 cfg 引用，必须原地覆盖所有字段
        self.cfg.copy_from(snapshot.clone())
        if callable(self._on_changed):
            try:
                self._on_changed()
            except Exception:
                pass

    def _do_action(self, action: str, arg) -> None:
        if action == "close":
            self.close()
            return
        if action == "restore_auto":
            snap = self.store.slot_cfg(AUTO_SLOT)
            if snap is None:
                self._status = "0 档自动保存为空"
                self.update()
                return
            self._apply_cfg(snap)
            self._last_applied = AUTO_SLOT
            self._status = "已恢复 0 档自动保存 · 关闭本窗后点「保存并应用」（直接关设置窗也会自动保存）"
            self._refresh()
            return
        if action == "save":
            i = max(1, min(MANUAL_SLOT_COUNT, int(arg)))
            try:
                self.store.save_slot(i, self.cfg)
                self._last_applied = -1
                self._status = f"已把当前全部设置保存到 {i} 档"
            except Exception as exc:
                self._status = f"保存 {i} 档失败：{exc}"
            self._refresh()
            return
        if action == "apply":
            i = max(1, min(MANUAL_SLOT_COUNT, int(arg)))
            snap = self.store.slot_cfg(i)
            if snap is None:
                self._status = f"{i} 档是空预设，请先保存"
                self.update()
                return
            self._apply_cfg(snap)
            self._last_applied = i
            self._status = f"已应用 {i} 档 · 设置窗与主界面预览已同步，关闭本窗后保存并应用"
            self._refresh()
            return
        if action == "clear":
            i = max(1, min(MANUAL_SLOT_COUNT, int(arg)))
            existed = self.store.clear_slot(i)
            if self._last_applied == i:
                self._last_applied = -1
            self._status = f"已清空 {i} 档" if existed else f"{i} 档本来就是空的"
            self._refresh()

    # ------------------------------------------------------------------
    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover is not None:
            self._hover = None
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        hit = self._hit_test(pos)
        if hit is not None and hit[0] == "close":
            self._do_action("close", None)
            return
        if pos.y() < 44.0:
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        if hit is not None:
            action, arg = hit
            # 空槽的应用/清空不做动作，只提示
            if action == "apply" and not (self._infos.get(int(arg)) or {}).get("exists"):
                self._status = f"{int(arg)} 档是空预设，请先保存"
                self.update()
                return
            if action == "clear" and not (self._infos.get(int(arg)) or {}).get("exists"):
                self._status = f"{int(arg)} 档本来就是空的"
                self.update()
                return
            self._do_action(action, arg)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        hit = self._hit_test(pos)
        if pos.y() < 44.0 and hit is None:
            if self._hover is not None:
                self._hover = None
                self.update()
            self.setCursor(Qt.SizeAllCursor)
            return
        if hit != self._hover:
            self._hover = hit
            self.update()
        self.setCursor(Qt.PointingHandCursor if hit else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, MW, MH, scope="settings")

        draw_holo_title(p, "整体预设 · 设置", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(250, 19, MW - 312, 16), "HOLO // GLOBAL PRESETS", 9.5,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_close_button(p, _CLOSE_RECT, hot=self._hover == ("close", None))
        draw_text(p, QRectF(28, 52, MW - 56, 20),
                  "0 档 = 自动保存（每次保存/关闭设置时更新） · 1–5 档 = 手动整体预设（保存当前全部设置）",
                  9.8, rgb(150, 184, 218), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        for i in range(0, MANUAL_SLOT_COUNT + 1):
            self._paint_row(p, i)

        # 底部状态/提示 + 关闭按钮
        msg = self._status or "整体预设独立保存，不影响幻域投影/霓虹光谱/神经链路的模块预设"
        draw_text(p, QRectF(28, 576, 462, 24), msg, 9.4,
                  rgb(160, 226, 250) if self._status else rgb(126, 150, 184),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(28, 548, MW - 56, 18),
                  "保存到档位后，下次打开设置 → 整体预设 → 应用即可恢复全部样式与参数",
                  8.8, rgb(112, 138, 172), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        end_hud_dialog(p, cfg, synced, MW, MH, scope="settings", dpr=self.devicePixelRatioF())
        p.end()

    def _paint_row(self, p: QPainter, i: int) -> None:
        r = slot_rect(i)
        info = self._infos.get(i) or {"exists": False, "summary": "", "saved_at": ""}
        filled = bool(info["exists"])
        is_auto = i == AUTO_SLOT
        active = is_auto or self._last_applied == i
        tk = current_tokens()
        # 档位卡外框是纯容器底板：接入统一 card 底板（选中档 selected、空档位 disabled）；
        # 自动档青色语义保留在 selected 强调色 / 徽标 / 文字上，清空危险粉色保留在按钮描边上。
        draw_aux_panel(p, r, role="card", radius=11.0, selected=active,
                       accent=(_ACCENT_A if is_auto else None),
                       disabled=(not active and not filled), tokens=tk)

        # 档位编号徽标：次级容器用 muted Token；自动档 selected 保留青色语义
        badge = QRectF(r.x() + 14.0, r.y() + 17.0, 34.0, 34.0)
        draw_aux_panel(p, badge, role="muted", radius=9.0, selected=is_auto,
                       accent=(_ACCENT_A if is_auto else None),
                       disabled=(not is_auto and not filled), tokens=tk)
        draw_text(p, badge, str(i), 16.0,
                  rgb(150, 240, 255) if is_auto else (rgb(232, 248, 255) if filled else rgb(140, 160, 190)),
                  bold=True, families=["Segoe UI"], align=Qt.AlignCenter)

        # 标题
        if is_auto:
            title = "0 档 · 自动保存"
            title_col = rgb(150, 244, 255)
        elif filled:
            title = f"{i} 档 · 整体预设"
            title_col = rgb(238, 250, 255)
        else:
            title = f"{i} 档 · 空预设"
            title_col = rgb(146, 168, 198)
        tx = r.x() + 62.0
        tw = 404.0 - tx - 10.0
        draw_text(p, QRectF(tx, r.y() + 7.0, tw, 20.0), title, 11.6, title_col,
                  bold=filled or is_auto, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        # 摘要
        if filled:
            draw_text(p, QRectF(tx, r.y() + 26.5, tw, 17.0), info.get("summary", ""), 9.2,
                      rgb(168, 204, 238), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            stamp = info.get("saved_at", "")
            line3 = f"自动保存时间：{stamp}" if is_auto else f"保存时间：{stamp}"
        else:
            draw_text(p, QRectF(tx, r.y() + 26.5, tw, 17.0), "尚未保存 · 点击右侧「保存」记录当前全部设置",
                      9.2, rgb(124, 146, 180), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            line3 = "空白档位可保存 / 应用 / 清空"
        draw_text(p, QRectF(tx, r.y() + 44.5, tw, 15.0), line3, 8.4, rgb(118, 142, 176),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        if is_auto:
            self._paint_small_button(p, restore_rect(), "恢复", self._hover == ("restore_auto", i),
                                     enabled=True, accent=True)
        else:
            self._paint_small_button(p, save_rect(i), "保存", self._hover == ("save", i),
                                     enabled=True, accent=True)
            self._paint_small_button(p, apply_rect(i), "应用", self._hover == ("apply", i),
                                     enabled=filled, accent=False)
            self._paint_small_button(p, clear_rect(i), "清空", self._hover == ("clear", i),
                                     enabled=filled, accent=False, danger=True)

    def _paint_small_button(self, p: QPainter, r: QRectF, text: str, hot: bool,
                            *, enabled: bool, accent: bool = False, danger: bool = False) -> None:
        tk = current_tokens()
        # 小按钮底板是纯容器：接入统一 card 底板（悬停 / 禁用走 Token 状态）；
        # 保存、恢复的青色强调与清空的危险粉色语义以原有语义色描边保留，文字颜色不变。
        draw_aux_panel(p, r, role="card", radius=7.0,
                       hover=bool(enabled and hot), disabled=not enabled, tokens=tk)
        if enabled and (accent or danger):
            p.save()
            if accent:
                p.setPen(QPen(rgb(120, 232, 255, 132 if hot else 86), 1.0))
            else:
                p.setPen(QPen(rgb(244, 114, 182, 128 if hot else 72), 1.0))
            p.setBrush(Qt.NoBrush)
            p.drawPath(rounded_path(r, 7.0))
            p.restore()
        draw_text(p, r, text, 10.3,
                  ((rgb(248, 252, 255) if accent else rgb(236, 190, 218)) if danger else
                   (rgb(230, 244, 255) if hot else rgb(206, 222, 242))) if enabled else rgb(104, 122, 150),
                  bold=bool(enabled and hot), families=_FAM, align=Qt.AlignCenter)

    def _paint_close_button(self, p: QPainter) -> None:
        """关闭入口已统一到右上角四段式空心 ×（见 paintEvent）。"""