"""灵魂同步率独立设置窗：3D 心脏模型替换 + 配色（固定颜色/渐变）+ 动态轨迹卡片 + 发光特效卡片。

原监测面板 19~22 项（3D 图标加载、心跳缩放、状态配色、粒子特效）移入此窗；
复用 ModuleSettingsDialog 的赛博边框与全局单窗管理，选中的 GLB 直接替换
主悬浮窗里的 3D 心脏（cfg.heart = "preset:3d"）。
布局：740×700，顶部预览/操作/配色，中部 10 张动态轨迹卡 + 5 张发光特效卡，底部参数与关闭。
"""

from __future__ import annotations

import math
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QPolygonF, QRegion
from PySide6.QtWidgets import QDialog, QFileDialog

from ... import paths
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.glb_heart import (
    HEART3D_COLOR_PRESETS,
    HEART3D_FX,
    HEART3D_MOTIONS,
    HEART3D_SPEEDS,
    GlbHeartRenderer,
    argb_hex,
    color_from_argb,
    heart3d_gradient,
    heart3d_tint,
    load_heart_model,
)
from ..painters.heart import preset_label
from ..painters.primitives import chamfer_path, draw_text, rgb, rounded_path
from .color_picker import ColorPickerDialog
from .cyber_frame import paint_neon_button
from .hud_paint import (
    draw_chip, draw_close_button, draw_holo_title, draw_section_title,
)
from .hud_shell import begin_hud_dialog, end_hud_dialog
from .module_settings_dialog import ModuleSettingsDialog

MW = 740
MH = 700
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]

# 顶部：左预览 / 中操作 / 右配色
_PREVIEW = QRectF(26.0, 52.0, 206.0, 190.0)
_BTN_X, _BTN_W = 244.0, 178.0
_BTN_TOGGLE = QRectF(_BTN_X, 52.0, _BTN_W, 30.0)
_BTN_PICK = QRectF(_BTN_X, 88.0, _BTN_W, 30.0)
_BTN_RESET = QRectF(_BTN_X, 124.0, _BTN_W, 30.0)

_COLOR_X, _COLOR_W = 434.0, 280.0
_COLOR_CHIP_SOLID = QRectF(_COLOR_X, 52.0, 136.0, 28.0)
_COLOR_CHIP_GRAD = QRectF(_COLOR_X + 144.0, 52.0, 136.0, 28.0)

# 固定颜色：6 列 × 2 行（自动 / 9 个固定色 / 自选）
_COLOR_KEYS = ("cyan", "violet", "rose", "crimson", "ember", "gold", "emerald", "ice", "rainbow")
_PALETTE_SLOTS: tuple[tuple[str, int], ...] = (
    ("zone", 30), ("cyan", 31), ("violet", 32), ("rose", 33), ("crimson", 34), ("rainbow", 39),
    ("ember", 35), ("gold", 36), ("emerald", 37), ("ice", 38), ("custom", 40),
)
_CELL_W, _CELL_H, _CELL_GAP = 41.0, 34.0, 5.6
_PALETTE_X0 = _COLOR_X + (_COLOR_W - (6 * _CELL_W + 5 * _CELL_GAP)) / 2.0
_PALETTE_Y0 = 90.0
_PALETTE_RECTS: dict[str, QRectF] = {}
for _i, (_key, _hid) in enumerate(_PALETTE_SLOTS):
    _col, _row = _i % 6, _i // 6
    _PALETTE_RECTS[_key] = QRectF(
        _PALETTE_X0 + _col * (_CELL_W + _CELL_GAP),
        _PALETTE_Y0 + _row * (_CELL_H + 7.0),
        _CELL_W, _CELL_H,
    )
_AUTO_CHIP = _PALETTE_RECTS["zone"]
_CUSTOM_CHIP = _PALETTE_RECTS["custom"]
_COLOR_CHIPS: list[tuple[str, QRectF]] = [
    (key, _PALETTE_RECTS[key]) for key, _hid in _PALETTE_SLOTS
    if key not in ("zone", "custom")
]

# 渐变：三色色卡 + 角度滑块
_G_CARD_W, _G_CARD_H, _G_CARD_GAP = 88.0, 52.0, 8.0
_GRAD_CARDS: list[tuple[str, str, QRectF]] = [
    ("heart3d_g1", "起始色", QRectF(_COLOR_X + i * (_G_CARD_W + _G_CARD_GAP), 90.0, _G_CARD_W, _G_CARD_H))
    for i in range(3)
]
_GRAD_CARD_ATTRS = ("heart3d_g1", "heart3d_g2", "heart3d_g3")
_GRAD_CARD_LABELS = ("起始色", "中间色", "结束色")
_GRAD_ANGLE_HIT = QRectF(_COLOR_X, 148.0, _COLOR_W, 26.0)
_GRAD_TRACK = QRectF(_COLOR_X + 74.0, 160.0, 168.0, 5.0)

# 动态轨迹卡片：5 列 × 2 行（10 种）
_MOTION_AREA = QRectF(22.0, 248.0, 696.0, 184.0)
_CARD_W, _CARD_H, _CARD_GX, _CARD_GY = 131.0, 72.0, 8.0, 8.0
_CARD_X0, _MOTION_Y0 = 26.0, 274.0
_MOTION_CARD_ITEMS: list[tuple[str, str, QRectF]] = []
for _i, (_k, _l) in enumerate(HEART3D_MOTIONS[:10]):
    _col, _row = _i % 5, _i // 5
    _r = QRectF(_CARD_X0 + _col * (_CARD_W + _CARD_GX),
                _MOTION_Y0 + _row * (_CARD_H + _CARD_GY), _CARD_W, _CARD_H)
    _MOTION_CARD_ITEMS.append((_k, _l, _r))

# 发光特效卡片：5 列 × 1 行
_FX_AREA = QRectF(22.0, 434.0, 696.0, 106.0)
_FX_Y0 = 460.0
_FX_CARD_H = 78.0
_FX_CARD_ITEMS: list[tuple[str, str, QRectF]] = []
for _i, (_k, _l) in enumerate(HEART3D_FX[:5]):
    _r = QRectF(_CARD_X0 + _i * (_CARD_W + _CARD_GX), _FX_Y0, _CARD_W, _FX_CARD_H)
    _FX_CARD_ITEMS.append((_k, _l, _r))

# 参数行：动态速度 / 跳动幅度 / 粒子
_ROW_Y = (548.0, 578.0, 608.0)
_ROW_RECTS = tuple(QRectF(26.0, y, 688.0, 26.0) for y in _ROW_Y)
_ROW_BTNS = tuple(
    (QRectF(260.0, y + 1.0, 26.0, 24.0), QRectF(452.0, y + 1.0, 26.0, 24.0))
    for y in _ROW_Y
)
_VALUE_RECTS = tuple(QRectF(290.0, y + 2.0, 158.0, 22.0) for y in _ROW_Y)

_FOOTER_Y = 640.0


def soul_close_rect() -> QRectF:
    return QRectF(MW - 50.0, 16.0, 28.0, 28.0)


def _hit_rects() -> list[tuple[QRectF, int]]:
    rows: list[tuple[QRectF, int]] = [
        (soul_close_rect(), 99),
        (_BTN_TOGGLE, 1),
        (_BTN_PICK, 2),
        (_BTN_RESET, 3),
        (_COLOR_CHIP_SOLID, 41),
        (_COLOR_CHIP_GRAD, 42),
        (_ROW_BTNS[0][0], 23), (_ROW_BTNS[0][1], 24),   # 动态速度
        (_ROW_BTNS[1][0], 10), (_ROW_BTNS[1][1], 11),   # 跳动幅度
        (_ROW_BTNS[2][0], 14), (_ROW_BTNS[2][1], 15),   # 粒子数量
    ]
    return rows


def _palette_hit_rects() -> list[tuple[QRectF, int]]:
    return [(_PALETTE_RECTS[key], hid) for key, hid in _PALETTE_SLOTS]


def _gradient_hit_rects() -> list[tuple[QRectF, int]]:
    return [(_GRAD_CARDS[i][2], 51 + i) for i in range(3)] + [(_GRAD_ANGLE_HIT, 54)]


def _motion_hit_rects() -> list[tuple[QRectF, int]]:
    return [(r, 200 + i) for i, (_k, _l, r) in enumerate(_MOTION_CARD_ITEMS)]


def _fx_hit_rects() -> list[tuple[QRectF, int]]:
    return [(r, 300 + i) for i, (_k, _l, r) in enumerate(_FX_CARD_ITEMS)]


def _option_label(options: tuple[tuple[str, str], ...], key: str) -> str:
    for k, label in options:
        if k == key:
            return label
    return options[0][1]


def _inset(rect: QRectF, d: float) -> QRectF:
    return QRectF(rect.x() + d, rect.y() + d, rect.width() - 2 * d, rect.height() - 2 * d)


class SoulSyncSettingsDialog(ModuleSettingsDialog):
    """740×700 灵魂同步率设置窗（同时保留 ModuleSettingsDialog 的单窗契约）。"""

    def __init__(self, parent, *, cfg, on_changed=None, root=None, **kwargs) -> None:
        super().__init__(parent, module_id=1, title="灵魂同步率", cfg=cfg,
                         on_changed=on_changed, on_persist_preset=None)
        self._root = root if root is not None else getattr(getattr(parent, "window", None), "app_root", None)
        self._hot_hit = 0
        self._status_msg = ""
        self._model_error = ""
        self._model_key = (str(self._root or ""), str(cfg.heart3d or ""))
        self._model, self._model_error = load_heart_model(cfg.heart3d or "", self._root, max_tris=1200)
        self._renderer = GlbHeartRenderer(self._model, source_key=str(cfg.heart3d or ""))
        self._prev_2d_heart = "" if cfg.heart == "preset:3d" else str(cfg.heart or "")
        self._drag = False
        self._drag_off = QPointF()
        self._drag_angle = False
        self._time = 0.0
        self._last_ts = None
        self._timer = QTimer(self)
        self._timer.setInterval(60)  # ~16fps：仅刷新预览与卡片区域，低占用
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(MW, MH)

    # ------------------------------------------------------------------
    def _active(self) -> bool:
        return self.cfg.heart == "preset:3d"

    def _changed(self) -> None:
        if callable(self._on_changed):
            try:
                self._on_changed()
            except Exception:
                pass
        self.update()

    def _reload_model(self) -> None:
        self._model_key = (str(self._root or ""), str(self.cfg.heart3d or ""))
        self._model, self._model_error = load_heart_model(self.cfg.heart3d or "", self._root, max_tris=1200)
        self._renderer = GlbHeartRenderer(self._model, source_key=str(self.cfg.heart3d or ""))
        self.update()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        now = time.monotonic()
        dt = 0.06 if self._last_ts is None else max(0.001, min(0.14, now - self._last_ts))
        self._last_ts = now
        self._time += dt
        # 局部刷新：预览卡 + 动态轨迹卡区 + 发光特效卡区
        self.update(_PREVIEW.toRect().adjusted(-3, -3, 3, 3))
        self.update(_MOTION_AREA.toRect())
        self.update(_FX_AREA.toRect())

    def showEvent(self, event) -> None:  # noqa: N802
        self._last_ts = None
        if not self._timer.isActive():
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._last_ts = None
        self._timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    def _relative_to_data(self, path: str) -> str:
        try:
            data = paths.data_dir(self._root).resolve()
            return str(Path(path).resolve().relative_to(data)).replace("/", "\\")
        except Exception:
            return path

    def _pick_model(self) -> None:
        start = paths.data_dir(self._root) / "心脏"
        if not start.is_dir():
            start = paths.data_dir(self._root)
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 3D 心脏模型（GLB）", str(start),
            "GLB 模型 (*.glb *.GLB);;所有文件 (*.*)",
        )
        if not path:
            return
        if not self._active():
            self._prev_2d_heart = str(self.cfg.heart or "")
        self.cfg.heart3d = self._relative_to_data(path)
        self.cfg.heart = "preset:3d"
        self._status_msg = "已选择 3D 模型"
        self._reload_model()
        self._changed()

    def _toggle_3d(self) -> None:
        if self._active():
            self.cfg.heart = self._prev_2d_heart or ""
            self._status_msg = "已切回 2D 心脏"
        else:
            self._prev_2d_heart = str(self.cfg.heart or "")
            self.cfg.heart = "preset:3d"
            self._status_msg = "已启用 3D 心脏"
        self._changed()

    def _reset_builtin(self) -> None:
        self.cfg.heart3d = ""
        if not self._active():
            self._prev_2d_heart = str(self.cfg.heart or "")
            self.cfg.heart = "preset:3d"
        self._status_msg = "已恢复内置 3D 心脏"
        self._reload_model()
        self._changed()

    def _change_scale(self, delta: int) -> None:
        self.cfg.heart3d_scale = max(2, min(40, int(self.cfg.heart3d_scale) + int(delta)))
        self._status_msg = f"心跳跳动幅度：{int(self.cfg.heart3d_scale)} %"
        self._changed()

    def _change_particles(self, delta: int) -> None:
        self.cfg.heart3d_particles = max(0, min(400, int(self.cfg.heart3d_particles) + int(delta)))
        p = int(self.cfg.heart3d_particles)
        self._status_msg = f"心率驱动粒子：{'关闭' if p <= 0 else str(p) + ' 个'}"
        self._changed()

    def _set_theme(self, theme: str) -> None:
        if theme == "custom":
            self._pick_custom_color()
            return
        valid = {k for k, _l, _c in HEART3D_COLOR_PRESETS}
        if theme not in valid:
            return
        self.cfg.heart3d_theme = theme
        self.cfg.heart3d_color_mode = "solid"
        self._status_msg = f"已切换配色：{self._theme_label()}"
        self._changed()

    def _pick_custom_color(self) -> None:
        cur = color_from_argb(self.cfg.heart3d_color)
        picker = ColorPickerDialog(self, cur, title="3D 心脏自选颜色")
        if picker.exec() == QDialog.Accepted:
            c = picker.selected_color()
            self.cfg.heart3d_color = argb_hex(c)
            self.cfg.heart3d_theme = "custom"
            self.cfg.heart3d_color_mode = "solid"
            self._status_msg = f"已设置自选颜色 #{self.cfg.heart3d_color[2:]}"
            self._changed()

    def _set_color_mode(self, mode: str) -> None:
        if mode not in ("solid", "gradient"):
            return
        self.cfg.heart3d_color_mode = mode
        self._status_msg = "配色模式：固定颜色" if mode == "solid" else "配色模式：渐变"
        self._changed()

    def _pick_gradient_color(self, attr: str, title: str) -> None:
        cur = color_from_argb(getattr(self.cfg, attr, "FF38E8FF"))
        picker = ColorPickerDialog(self, cur, title=title)
        if picker.exec() == QDialog.Accepted:
            c = picker.selected_color()
            setattr(self.cfg, attr, argb_hex(c))
            self._status_msg = f"{title}：#{getattr(self.cfg, attr)[2:]}"
            self._changed()

    def _set_motion(self, key: str) -> None:
        valid = {k for k, _l in HEART3D_MOTIONS}
        if key not in valid:
            return
        self.cfg.heart3d_motion = key
        self._status_msg = f"动态轨迹：{_option_label(HEART3D_MOTIONS, key)}"
        self._changed()

    def _set_fx(self, key: str) -> None:
        valid = {k for k, _l in HEART3D_FX}
        if key not in valid:
            return
        self.cfg.heart3d_fx = key
        self._status_msg = f"发光特效：{_option_label(HEART3D_FX, key)}"
        self._changed()

    def _cycle_option(self, attr: str, options: tuple[tuple[str, str], ...], delta: int,
                      prefix: str) -> None:
        keys = [k for k, _ in options]
        cur = str(getattr(self.cfg, attr) or keys[0])
        nxt = keys[(keys.index(cur) + int(delta)) % len(keys)] if cur in keys else keys[0]
        setattr(self.cfg, attr, nxt)
        self._status_msg = f"{prefix}：{_option_label(options, nxt)}"
        self._changed()

    def _cycle_theme(self, delta: int) -> None:
        order = [k for k, _l, _c in HEART3D_COLOR_PRESETS if k != "custom"]
        cur = self.cfg.heart3d_theme if self.cfg.heart3d_theme in order else "zone"
        self._set_theme(order[(order.index(cur) + int(delta)) % len(order)])

    def _theme_label(self) -> str:
        if str(self.cfg.heart3d_color_mode) == "gradient":
            return "渐变"
        theme = self.cfg.heart3d_theme
        if theme == "custom":
            return f"自选 #{self.cfg.heart3d_color[2:]}"
        for key, label, _c in HEART3D_COLOR_PRESETS:
            if key == theme:
                return label
        return "自动"

    def _set_angle_from_x(self, x: float) -> None:
        frac = (float(x) - _GRAD_TRACK.x()) / max(1.0, _GRAD_TRACK.width())
        angle = int(round(max(0.0, min(1.0, frac)) * 360.0))
        if int(self.cfg.heart3d_gangle) != angle:
            self.cfg.heart3d_gangle = angle
            self._status_msg = f"渐变角度：{angle}°"
            self._changed()

    # ------------------------------------------------------------------
    def _hit_test(self, pos: QPointF) -> int:
        for rect, hid in _hit_rects():
            if rect.contains(pos):
                return hid
        if str(self.cfg.heart3d_color_mode) == "gradient":
            for rect, hid in _gradient_hit_rects():
                if rect.contains(pos):
                    return hid
        else:
            for rect, hid in _palette_hit_rects():
                if rect.contains(pos):
                    return hid
        for rect, hid in _motion_hit_rects():
            if rect.contains(pos):
                return hid
        for rect, hid in _fx_hit_rects():
            if rect.contains(pos):
                return hid
        return 0

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        if pos.y() < 44.0 and self._hit_test(pos) != 99:
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        hid = self._hit_test(pos)
        if hid == 54 and _GRAD_ANGLE_HIT.contains(pos):
            self._drag_angle = True
            self._set_angle_from_x(pos.x())
            return
        self._activate_hit(hid)

    def _activate_hit(self, hid: int) -> None:
        if hid == 99:
            self.close()
        elif hid == 1:
            self._toggle_3d()
        elif hid == 2:
            self._pick_model()
        elif hid == 3:
            self._reset_builtin()
        elif hid == 10:
            self._change_scale(-2)
        elif hid == 11:
            self._change_scale(2)
        elif hid == 14:
            self._change_particles(-30)
        elif hid == 15:
            self._change_particles(30)
        elif hid == 23:
            self._cycle_option("heart3d_speed", HEART3D_SPEEDS, -1, "动态速度")
        elif hid == 24:
            self._cycle_option("heart3d_speed", HEART3D_SPEEDS, 1, "动态速度")
        elif hid == 41:
            self._set_color_mode("solid")
        elif hid == 42:
            self._set_color_mode("gradient")
        elif hid == 30:
            self._set_theme("zone")
        elif hid == 40:
            self._set_theme("custom")
        elif 31 <= hid <= 39:
            self._set_theme(_COLOR_KEYS[hid - 31])
        elif hid in (51, 52, 53):
            idx = hid - 51
            self._pick_gradient_color(_GRAD_CARD_ATTRS[idx], f"3D 心脏{_GRAD_CARD_LABELS[idx]}")
        elif 200 <= hid <= 209:
            idx = hid - 200
            if idx < len(_MOTION_CARD_ITEMS):
                self._set_motion(_MOTION_CARD_ITEMS[idx][0])
        elif 300 <= hid <= 304:
            idx = hid - 300
            if idx < len(_FX_CARD_ITEMS):
                self._set_fx(_FX_CARD_ITEMS[idx][0])

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        if self._drag_angle:
            self._set_angle_from_x(event.position().x())
            return
        hid = self._hit_test(event.position())
        if hid != self._hot_hit:
            self._hot_hit = hid
            self.update()
        if event.position().y() < 44.0 and hid == 0:
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.PointingHandCursor if hid and hid != 99 else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False
        self._drag_angle = False
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hot_hit:
            self._hot_hit = 0
            self.update()
        super().leaveEvent(event)

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        cfg, synced, _radius = begin_hud_dialog(p, self, MW, MH, scope="settings")
        reg: QRegion = event.region()
        if reg.isEmpty():
            reg = QRegion(QRect(0, 0, MW, MH))

        def dirty(rect: QRectF) -> bool:
            return reg.intersects(rect.toRect().adjusted(-2, -2, 2, 2))

        if dirty(QRectF(0, 0, MW, 46)):
            draw_holo_title(p, "灵魂同步率 · 设置", 24.0, 14.0, 18.0, 100)
            draw_text(p, QRectF(260, 19, MW - 322, 16), "HOLO // SOUL SYNC · 3D HEART", 9.5,
                      rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
            draw_close_button(p, soul_close_rect(), hot=self._hot_hit == 99)
        if dirty(_PREVIEW):
            self._paint_preview(p)
        if dirty(QRectF(_BTN_X, 50, _BTN_W, 196)):
            self._paint_actions(p)
        if dirty(QRectF(_COLOR_X, 48, _COLOR_W, 198)):
            self._paint_color_panel(p)
        if dirty(_MOTION_AREA):
            self._paint_motion_cards(p)
        if dirty(_FX_AREA):
            self._paint_fx_cards(p)
        if dirty(QRectF(22, 542, 696, 96)):
            self._paint_params(p)
        if dirty(QRectF(22, _FOOTER_Y - 2, 696, 56)):
            draw_text(p, QRectF(26, _FOOTER_Y, 580, 14), "保存设置后生效 · 主悬浮窗实时预览 · 设置窗仅保留一个",
                      9.2, rgb(132, 156, 190), families=_FAM, elide=True)
            if self._status_msg:
                draw_text(p, QRectF(26, _FOOTER_Y + 17, 580, 16), self._status_msg, 9.5,
                          rgb(162, 244, 255), families=_FAM, elide=True)
        end_hud_dialog(p, cfg, synced, MW, MH, scope="settings", dpr=self.devicePixelRatioF())
        p.end()

    def _preview_bpm(self) -> int:
        cycle = (72, 102, 128)
        return cycle[int(self._time / 2.5) % len(cycle)]

    def _paint_preview(self, p: QPainter) -> None:
        r = _PREVIEW
        path = rounded_path(r, 12.0)
        p.save()
        p.setPen(Qt.NoPen)
        card_g = QLinearGradient(r.topLeft(), r.bottomLeft())
        card_g.setColorAt(0.0, rgb(8, 14, 28, 86))
        card_g.setColorAt(1.0, rgb(14, 12, 30, 86))
        p.setBrush(card_g)
        p.drawPath(path)
        p.setPen(QPen(rgb(255, 255, 255, 28), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setClipPath(path, Qt.IntersectClip)
        bpm = self._preview_bpm()
        tint = heart3d_tint(self.cfg, bpm, self._time)
        grad = heart3d_gradient(self.cfg)
        fx_label = _option_label(HEART3D_FX, self.cfg.heart3d_fx)
        draw_text(p, QRectF(r.x() + 10, r.y() + 8, 112, 14), f"预览 · {bpm} BPM", 8.8,
                  rgb(150, 236, 255), families=_FAM)
        draw_text(p, QRectF(r.right() - 106, r.y() + 8, 96, 14), fx_label, 8.8,
                  rgb(140, 168, 206), families=_FAM, align=Qt.AlignRight)
        cx, cy = r.center().x(), r.y() + 82.0
        rect = QRectF(cx - 46.0, cy - 44.0, 92.0, 88.0)
        env = (0.5 + 0.5 * math.sin(self._time * 1.15 * 2.0 * math.pi)) ** 2
        speed = float(self.cfg.heart3d_speed or 1.0)
        pulse = 1.0 + (float(self.cfg.heart3d_scale) / 100.0) * env * 0.75
        self._renderer.paint(
            p, rect, tint, self._time * 36.0, pulse_scale=pulse,
            particles=int(self.cfg.heart3d_particles), t=self._time,
            motion=self.cfg.heart3d_motion, speed=speed, fx=self.cfg.heart3d_fx,
            gradient=grad, grad_angle=float(self.cfg.heart3d_gangle),
        )
        p.restore()
        info = self._model_error if self._model_error else f"{self._model.source} · {self._model.triangles} 面"
        draw_text(p, QRectF(r.x() + 8, r.bottom() - 24, r.width() - 16, 16), info, 8.8,
                  rgb(152, 178, 214), families=_FAM, align=Qt.AlignCenter, elide=True)
        mode_txt = f"3D 心脏 · {self._theme_label()}"
        draw_text(p, QRectF(r.x() + 8, r.bottom() - 40, r.width() - 16, 14), mode_txt, 8.6,
                  rgb(112, 226, 250), families=_FAM, align=Qt.AlignCenter, elide=True)

    def _paint_actions(self, p: QPainter) -> None:
        active = self._active()
        paint_neon_button(p, _BTN_TOGGLE, "切回 2D 心脏" if active else "启用 3D 心脏",
                          primary=not active, hot=self._hot_hit == 1)
        paint_neon_button(p, _BTN_PICK, "选择 GLB 模型…", primary=False, hot=self._hot_hit == 2)
        paint_neon_button(p, _BTN_RESET, "恢复内置 3D 心脏", primary=False, hot=self._hot_hit == 3)
        cur_key = str(self.cfg.heart or "")
        if cur_key == "preset:3d":
            cur_label = "3D 心脏"
        elif cur_key and not cur_key.startswith("preset:"):
            cur_label = "自定义图片"
        else:
            cur_label = preset_label(cur_key)
        draw_text(p, QRectF(_BTN_X, 160, _BTN_W, 15), f"当前心脏：{cur_label}", 9.2,
                  rgb(190, 222, 248) if active else rgb(150, 172, 204), families=_FAM, elide=True)
        model_txt = self._model.source if not self.cfg.heart3d else str(self.cfg.heart3d)
        draw_text(p, QRectF(_BTN_X, 176, _BTN_W, 15), f"模型：{model_txt}", 9.2,
                  rgb(162, 244, 255), families=_FAM, elide=True)
        draw_text(p, QRectF(_BTN_X, 196, _BTN_W, 14),
                  "选择 GLB 后自动启用 3D 心脏", 8.6, rgb(126, 148, 180), families=_FAM, elide=True)
        draw_text(p, QRectF(_BTN_X, 212, _BTN_W, 14),
                  "切回 2D：主设置左侧心脏卡片", 8.6, rgb(126, 148, 180), families=_FAM, elide=True)
        draw_text(p, QRectF(_BTN_X, 228, _BTN_W, 14),
                  "或点击上方「切回 2D 心脏」", 8.6, rgb(126, 148, 180), families=_FAM, elide=True)

    # ------------------------------------------------------------------
    def _paint_color_panel(self, p: QPainter) -> None:
        mode = str(self.cfg.heart3d_color_mode or "solid")
        solid = mode != "gradient"
        draw_chip(p, _COLOR_CHIP_SOLID, "固定颜色", solid, self._hot_hit == 41)
        draw_chip(p, _COLOR_CHIP_GRAD, "渐变", not solid, self._hot_hit == 42)
        if solid:
            self._paint_solid_palette(p)
        else:
            self._paint_gradient_panel(p)

    def _paint_solid_palette(self, p: QPainter) -> None:
        valid_themes = {k for k, _l, _c in HEART3D_COLOR_PRESETS} | {"custom"}
        theme = self.cfg.heart3d_theme if self.cfg.heart3d_theme in valid_themes else "zone"
        for key, hid in _PALETTE_SLOTS:
            rect = _PALETTE_RECTS[key]
            self._paint_palette_cell(p, key, rect, selected=(theme == key), hot=(self._hot_hit == hid))
        y = _PALETTE_Y0 + 2 * _CELL_H + 7.0 + 7.0
        draw_text(p, QRectF(_COLOR_X, y, _COLOR_W, 16), f"当前：{self._theme_label()}", 9.6,
                  rgb(190, 230, 250), families=_FAM, elide=True)
        if theme == "zone":
            sub = "自动跟随心率区间：绿 → 黄 → 红"
        elif theme == "custom":
            sub = f"固定自选色 #{self.cfg.heart3d_color[2:]}"
        else:
            c = next((cc for k, _l, cc in HEART3D_COLOR_PRESETS if k == theme and cc is not None), None)
            sub = f"固定颜色 #{c[0]:02X}{c[1]:02X}{c[2]:02X}" if c else "固定颜色"
        draw_text(p, QRectF(_COLOR_X, y + 18, _COLOR_W, 15), sub, 8.8,
                  rgb(128, 150, 184), families=_FAM, elide=True)

    def _paint_palette_cell(self, p: QPainter, key: str, rect: QRectF, *,
                            selected: bool, hot: bool) -> None:
        cp = chamfer_path(rect, 6.0)
        p.save()
        p.setPen(Qt.NoPen)
        text = None
        text_col = QColor(8, 16, 32)
        if key == "zone":
            g = QLinearGradient(rect.left(), 0, rect.right(), 0)
            g.setColorAt(0.0, QColor(56, 232, 160))
            g.setColorAt(0.5, QColor(255, 214, 64))
            g.setColorAt(1.0, QColor(255, 96, 118))
            p.setBrush(g)
            text = "自动"
        elif key == "rainbow":
            g = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.bottom())
            for i in range(7):
                g.setColorAt(i / 6.0, QColor.fromHsv(int(i * 300 / 6.0), 210, 255))
            p.setBrush(g)
            text = "幻彩"
            text_col = QColor(8, 14, 28)
        elif key == "custom":
            cur = color_from_argb(self.cfg.heart3d_color)
            p.setBrush(cur.lighter(118) if hot else cur)
            text = "自选"
            lum = 0.299 * cur.red() + 0.587 * cur.green() + 0.114 * cur.blue()
            text_col = QColor(8, 14, 28) if lum > 150 else QColor(238, 248, 255)
        else:
            col = None
            for k, _l, c in HEART3D_COLOR_PRESETS:
                if k == key and c is not None:
                    col = QColor(*c)
                    break
            base_col = col or QColor(120, 180, 240)
            p.setBrush(base_col.lighter(122) if hot else base_col)
        p.drawPath(cp)
        if selected:
            p.setPen(QPen(QColor(244, 252, 255), 2.2))
        elif hot:
            p.setPen(QPen(QColor(210, 248, 255), 1.5))
        else:
            p.setPen(QPen(rgb(120, 160, 220, 95), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(cp)
        if selected:
            # 选中角标
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(244, 252, 255, 230))
            p.drawEllipse(QPointF(rect.right() - 6.0, rect.y() + 6.0), 2.2, 2.2)
        p.restore()
        if text:
            draw_text(p, _inset(rect, 1.0), text, 8.2, text_col, bold=True,
                      families=_FAM, align=Qt.AlignCenter)

    def _paint_gradient_panel(self, p: QPainter) -> None:
        for i in range(3):
            self._paint_grad_card(p, _GRAD_CARDS[i][2], _GRAD_CARD_ATTRS[i], _GRAD_CARD_LABELS[i],
                                  hot=self._hot_hit == 51 + i)
        draw_text(p, QRectF(_COLOR_X, _GRAD_ANGLE_HIT.y(), 72, 26), "渐变角度", 10.2,
                  rgb(214, 232, 250), families=_FAM)
        tr = _GRAD_TRACK
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(10, 16, 30, 90))
        p.drawPath(rounded_path(tr, 2.5))
        p.setPen(QPen(rgb(255, 255, 255, 26), 0.8))
        p.setBrush(Qt.NoBrush)
        p.drawPath(rounded_path(tr, 2.5))
        frac = max(0.0, min(1.0, float(self.cfg.heart3d_gangle) / 360.0))
        hx = tr.x() + tr.width() * frac
        fill_r = QRectF(tr.x(), tr.y(), max(1.0, hx - tr.x()), tr.height())
        g = QLinearGradient(tr.x(), 0, tr.right(), 0)
        g.setColorAt(0.0, QColor(56, 232, 255))
        g.setColorAt(1.0, QColor(244, 114, 182))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPath(rounded_path(fill_r, 2.4))
        p.setPen(QPen(QColor(240, 250, 255, 230), 1.1))
        p.setBrush(QColor(56, 232, 255, 150) if not self._drag_angle else QColor(255, 255, 255, 225))
        cy = tr.center().y() + 0.5
        p.drawPolygon(QPolygonF([
            QPointF(hx, cy - 6.2), QPointF(hx + 5.6, cy),
            QPointF(hx, cy + 6.2), QPointF(hx - 5.6, cy),
        ]))
        p.restore()
        draw_text(p, QRectF(_GRAD_TRACK.right() + 8.0, _GRAD_ANGLE_HIT.y(), 30, 26),
                  f"{int(self.cfg.heart3d_gangle)}°", 10.2, rgb(190, 244, 255), bold=True,
                  families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_text(p, QRectF(_COLOR_X, 178, _COLOR_W, 15), "单击色卡换色 · 拖动滑块调整渐变方向",
                  8.6, rgb(128, 150, 184), families=_FAM, elide=True)
        draw_text(p, QRectF(_COLOR_X, 198, _COLOR_W, 15), "渐变：起始色 → 中间色 → 结束色",
                  8.8, rgb(190, 230, 250), families=_FAM, elide=True)

    def _paint_grad_card(self, p: QPainter, r: QRectF, attr: str, label: str, *, hot: bool) -> None:
        col = color_from_argb(getattr(self.cfg, attr, "FF38E8FF"))
        path = rounded_path(r, 11.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(12, 20, 38, 48 if hot else 36))
        p.drawPath(path)
        p.setPen(QPen(rgb(120, 232, 255, 120) if hot else rgb(255, 255, 255, 26), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.restore()
        draw_text(p, QRectF(r.x() + 8, r.y() + 5, r.width() - 14, 14), label, 8.8,
                  rgb(214, 234, 250), families=_FAM)
        hexs = f"#{col.red():02X}{col.green():02X}{col.blue():02X}"
        draw_text(p, QRectF(r.x() + 8, r.y() + 22, r.width() - 10, 13), hexs, 7.8,
                  rgb(132, 156, 190), families=_FAM)
        chip = QRectF(r.right() - 38.0, r.bottom() - 17.0, 30.0, 11.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawPath(rounded_path(chip, 3.6))
        p.setPen(QPen(QColor(210, 236, 248, 255), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(rounded_path(chip, 3.6))
        p.restore()

    # ------------------------------------------------------------------
    def _card_frame(self, p: QPainter, r: QRectF, *, selected: bool, hot: bool, t: float, idx: int) -> None:
        # 动态轨迹 / 发光特效卡外框是纯容器底板：接入统一 card / selected / hover Token。
        # 卡内轨迹、3D 模型预览、粒子与各特效光效保持原样。
        tk = current_tokens()
        draw_aux_panel(p, r, role="card", radius=11.0,
                       selected=selected, hover=hot, tokens=tk)

    def _paint_motion_trail(self, p: QPainter, r: QRectF, key: str) -> None:
        cx, cy = r.center().x(), r.center().y()
        pen = QPen(QColor(120, 224, 255, 52), 0.9)
        pen.setStyle(Qt.DashLine)
        p.save()
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if key == "orbit":
            p.drawEllipse(QPointF(cx, cy + 2.0), r.width() * 0.28, r.height() * 0.17)
        elif key == "bounce":
            p.drawLine(QPointF(r.x() + 20.0, r.bottom() - 5.0), QPointF(r.right() - 20.0, r.bottom() - 5.0))
        elif key == "wave":
            pts = []
            steps = 18
            for i in range(steps + 1):
                u = i / steps
                pts.append(QPointF(r.x() + 16.0 + u * (r.width() - 32.0),
                                   cy + 2.0 + math.sin(u * math.pi * 2.0) * r.height() * 0.20))
            p.drawPolyline(QPolygonF(pts))
        elif key == "spiral":
            pts = []
            for i in range(26):
                u = i / 25.0
                a = u * math.pi * 3.2
                rad = 2.0 + u * r.width() * 0.25
                pts.append(QPointF(cx + math.cos(a) * rad, cy + 2.0 + math.sin(a) * rad * 0.62))
            p.drawPolyline(QPolygonF(pts))
        elif key == "tilt":
            p.drawArc(QRectF(cx - 18.0, cy - 15.0, 36.0, 30.0), 30 * 16, 120 * 16)
        p.restore()

    def _paint_motion_cards(self, p: QPainter) -> None:
        draw_section_title(p, "动态轨迹", 26.0, 250.0, self._time, 1)
        draw_text(p, QRectF(430, 252, 286, 15), "单击卡片选择 · 10 种 3D 运动轨迹", 8.8,
                  rgb(124, 150, 186), families=_FAM, align=Qt.AlignRight, elide=True)
        cur = self.cfg.heart3d_motion if self.cfg.heart3d_motion in dict(HEART3D_MOTIONS) else "spin"
        bpm = self._preview_bpm()
        tint = heart3d_tint(self.cfg, bpm, self._time)
        grad = heart3d_gradient(self.cfg)
        gangle = float(self.cfg.heart3d_gangle)
        speed = float(self.cfg.heart3d_speed or 1.0)
        for idx, (key, label, r) in enumerate(_MOTION_CARD_ITEMS):
            selected = key == cur
            hot = self._hot_hit == 200 + idx
            self._card_frame(p, r, selected=selected, hot=hot, t=self._time, idx=idx)
            p.save()
            p.setClipPath(rounded_path(r, 11.0), Qt.IntersectClip)
            prev = QRectF(r.x() + 4, r.y() + 3, r.width() - 8, 50)
            self._paint_motion_trail(p, prev, key)
            heart_r = QRectF(r.center().x() - 28.0, r.y() + 2.0, 56.0, 50.0)
            self._renderer.paint(
                p, heart_r, tint, self._time * 36.0 + idx * 11.0, pulse_scale=1.0,
                particles=0, t=self._time + idx * 0.43, motion=key, speed=speed,
                fx="glow", gradient=grad, grad_angle=gangle,
            )
            p.restore()
            draw_text(p, QRectF(r.x(), r.bottom() - 21.0, r.width(), 17.0), label, 9.8,
                      rgb(162, 244, 255) if selected else (rgb(232, 242, 255) if hot else rgb(170, 192, 222)),
                      bold=selected, families=_FAM, align=Qt.AlignCenter)

    def _paint_fx_cards(self, p: QPainter) -> None:
        draw_section_title(p, "发光特效", 26.0, 436.0, self._time, 2)
        draw_text(p, QRectF(430, 438, 286, 15), "每个特效独立预览 · 单击卡片选择", 8.8,
                  rgb(124, 150, 186), families=_FAM, align=Qt.AlignRight, elide=True)
        cur = self.cfg.heart3d_fx if self.cfg.heart3d_fx in dict(HEART3D_FX) else "glow"
        bpm = self._preview_bpm()
        tint = heart3d_tint(self.cfg, bpm, self._time)
        grad = heart3d_gradient(self.cfg)
        gangle = float(self.cfg.heart3d_gangle)
        for idx, (key, label, r) in enumerate(_FX_CARD_ITEMS):
            selected = key == cur
            hot = self._hot_hit == 300 + idx
            self._card_frame(p, r, selected=selected, hot=hot, t=self._time, idx=idx + 5)
            p.save()
            p.setClipPath(rounded_path(r, 11.0), Qt.IntersectClip)
            heart_r = QRectF(r.center().x() - 29.0, r.y() + 2.0, 58.0, 54.0)
            self._renderer.paint(
                p, heart_r, tint, self._time * 20.0 + idx * 13.0, pulse_scale=1.0,
                particles=40 if key in ("glow", "neon", "holo") else 0,
                t=self._time + idx * 0.37, motion="sway", speed=1.0, fx=key,
                gradient=grad, grad_angle=gangle,
            )
            p.restore()
            draw_text(p, QRectF(r.x(), r.bottom() - 20.0, r.width(), 16.0), label, 9.4,
                      rgb(162, 244, 255) if selected else (rgb(232, 242, 255) if hot else rgb(170, 192, 222)),
                      bold=selected, families=_FAM, align=Qt.AlignCenter)

    # ------------------------------------------------------------------
    def _paint_params(self, p: QPainter) -> None:
        part = int(self.cfg.heart3d_particles)
        part_txt = "关闭" if part <= 0 else f"{part} 个"
        speed = str(self.cfg.heart3d_speed) if str(self.cfg.heart3d_speed) in dict(HEART3D_SPEEDS) else "1.0"
        rows = [
            ("动态速度", _option_label(HEART3D_SPEEDS, speed), _ROW_RECTS[0],
             _ROW_BTNS[0][0], _ROW_BTNS[0][1], self._hot_hit == 23, self._hot_hit == 24),
            ("心跳跳动幅度", f"{int(self.cfg.heart3d_scale)} %", _ROW_RECTS[1],
             _ROW_BTNS[1][0], _ROW_BTNS[1][1], self._hot_hit == 10, self._hot_hit == 11),
            ("心率驱动粒子", part_txt, _ROW_RECTS[2],
             _ROW_BTNS[2][0], _ROW_BTNS[2][1], self._hot_hit == 14, self._hot_hit == 15),
        ]
        tk = current_tokens()
        for i, (label, val, row, bm, bp, hm, hp) in enumerate(rows):
            # 参数行外框是次级信息容器：接入统一 muted Token，行内文字与 −/+ 控件保持原样。
            draw_aux_panel(p, row, role="muted", radius=8.0, tokens=tk)
            draw_text(p, QRectF(row.x() + 14, row.y(), 200, row.height()), label, 10.6,
                      rgb(214, 232, 250), families=_FAM)
            paint_neon_button(p, bm, "−", primary=False, hot=hm, px=12.0)
            paint_neon_button(p, bp, "+", primary=False, hot=hp, px=12.0)
            vr = _VALUE_RECTS[i]
            draw_text(p, vr, val, 10.2, rgb(162, 244, 255), bold=True, families=_FAM,
                      align=Qt.AlignCenter, elide=True)