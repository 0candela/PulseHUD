"""独立「教主降世」窗口：DesktopDance 桌面图标舞蹈的本项目全息风格控制台。

功能移植自 jiafufang63-cpu/DesktopDance（© 2026 Jennifer Fang，
PolyForm Noncommercial License 1.0.0，仅限非商业用途）。
控制界面完全重写为 PulseHUD 项目的赛博全息风格：
  · 顶部右上角依次为齿轮设置（右侧弹独立设置窗）、书本说明、关闭；
  · 默认关闭，点击「开始降世」才启动桌面舞台，关闭窗口自动恢复桌面；
  · 模式 / 自动切换 / 跟随节拍 / 图标名称 / 篮球图标 / 速度 / 幅度 / 数量均可在窗口内调整。
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QPainter, QPen
from PySide6.QtWidgets import QDialog

from ...features.catalog import FEATURES_BY_ID
from ...features.desktop_dance import (
    MODE_LABELS, MODES, DanceConfig, normalize_config,
)
from ..desktop_dance_stage import DesktopDanceStage, collect_dancer_items
from ..painters.primitives import chamfer_path, draw_text, lin_grad, rgb
from .cyber_frame import build_cyber_backdrop, clip_cyber_surface, paint_cyber_frame, paint_neon_button
from .feature_aux import FeatureAuxWindows
from .holo_paint import (
    draw_book_button, draw_holo_title, draw_round_close_button, draw_section_title,
    draw_settings_button,
)

MW, MH = 620.0, 692.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_CLOSE_RECT = QRectF(MW - 112.0, 634.0, 86.0, 34.0)
_TOP_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_BOOK_RECT = QRectF(MW - 86.0, 16.0, 28.0, 28.0)
_SETTINGS_RECT = QRectF(MW - 122.0, 16.0, 28.0, 28.0)
_START_RECT = QRectF(26.0, 634.0, 172.0, 34.0)
_RESET_RECT = QRectF(208.0, 634.0, 110.0, 34.0)
_HERO_RECT = QRectF(26.0, 54.0, MW - 52.0, 96.0)

_MODE_Y, _MODE_H = 172.0, 50.0
_MODE_GAP = 8.0
_MODE_W = (MW - 52.0 - _MODE_GAP * 3) / 4.0
_TOGGLE_Y, _TOGGLE_H = 234.0, 36.0
_TOGGLE_W = (MW - 52.0 - 16.0) / 3.0
_BALL_ROW = QRectF(26.0, 282.0, MW - 52.0, 38.0)
_BALL_PREV = QRectF(MW - 206.0, 287.0, 30.0, 28.0)
_BALL_TEXT = QRectF(MW - 172.0, 287.0, 112.0, 28.0)
_BALL_NEXT = QRectF(MW - 60.0, 287.0, 30.0, 28.0)
_PARAM_Y0, _PARAM_STEP, _PARAM_H = 332.0, 44.0, 36.0
_INFO_RECT = QRectF(26.0, 470.0, MW - 52.0, 108.0)

_CYAN = rgb(125, 249, 255)
_GREEN = rgb(86, 255, 190)
_YELLOW = rgb(255, 206, 112)
_GRAY = rgb(142, 168, 200)
_TEXT = rgb(228, 240, 254)
_DIM = rgb(126, 152, 188)


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def start_rect() -> QRectF:
    return QRectF(_START_RECT)


def reset_rect() -> QRectF:
    return QRectF(_RESET_RECT)


def settings_rect() -> QRectF:
    return QRectF(_SETTINGS_RECT)


def book_rect() -> QRectF:
    return QRectF(_BOOK_RECT)


def top_close_rect() -> QRectF:
    return QRectF(_TOP_CLOSE_RECT)


def hero_rect() -> QRectF:
    return QRectF(_HERO_RECT)


def mode_rect(i: int) -> QRectF:
    return QRectF(26.0 + i * (_MODE_W + _MODE_GAP), _MODE_Y, _MODE_W, _MODE_H)


def toggle_rect(i: int) -> QRectF:
    return QRectF(26.0 + i * (_TOGGLE_W + 8.0), _TOGGLE_Y, _TOGGLE_W, _TOGGLE_H)


def ball_prev_rect() -> QRectF:
    return QRectF(_BALL_PREV)


def ball_next_rect() -> QRectF:
    return QRectF(_BALL_NEXT)


def param_row_rect(i: int) -> QRectF:
    return QRectF(26.0, _PARAM_Y0 + i * _PARAM_STEP, MW - 52.0, _PARAM_H)


def param_minus_rect(i: int) -> QRectF:
    y = _PARAM_Y0 + i * _PARAM_STEP
    return QRectF(MW - 206.0, y + 4.0, 30.0, 28.0)


def param_plus_rect(i: int) -> QRectF:
    y = _PARAM_Y0 + i * _PARAM_STEP
    return QRectF(MW - 60.0, y + 4.0, 30.0, 28.0)


def _fmt_clock(seconds: float) -> str:
    s = max(0, int(seconds or 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


class JiaoZhuDialog(QDialog):
    """「教主降世」独立控制窗口（DesktopDance 功能 + 本项目全息布局）。"""

    def __init__(self, parent=None, *, runtime=None, store=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.store = store
        self._hover = ""
        self._drag = False
        self._drag_off = QPointF()
        self._status = ""
        self._status_until = 0.0
        self._items = []
        self._stage: DesktopDanceStage | None = None
        self._started_at = 0.0
        self._aux = FeatureAuxWindows(self)
        self._param_specs = {p.key: p for p in FEATURES_BY_ID[38].params}

        self.setWindowTitle("教主降世")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_cyber_backdrop(MW, MH)
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)

    # ------------------------------------------------------------------
    # 配置读写
    # ------------------------------------------------------------------
    def _get(self, key: str, default=None):
        if self.store is None:
            return default
        try:
            return self.store.param(38, key, default)
        except Exception:
            return default

    def _set(self, key: str, value) -> None:
        if self.store is None:
            return
        try:
            self.store.set_param(38, key, value)
        except Exception:
            pass

    def _cfg(self) -> DanceConfig:
        raw = {
            "mode": self._get("mode", "basketball"),
            "auto_switch": bool(self._get("auto_switch", False)),
            "ball_index": int(self._get("ball_index", 0) or 0),
            "follow_beat": bool(self._get("follow_beat", True)),
            "show_names": bool(self._get("show_names", True)),
            "speed_pct": int(self._get("speed_pct", 100) or 100),
            "size_pct": int(self._get("size_pct", 100) or 100),
            "count": int(self._get("count", 28) or 28),
        }
        return normalize_config(raw)

    def _feature_enabled(self) -> bool:
        if self.store is None:
            return False
        try:
            return bool(self.store.enabled(38))
        except Exception:
            return False

    def _parents_notify(self) -> None:
        parent = self.parent()
        if parent is not None:
            try:
                if hasattr(parent, "_on_feature_saved"):
                    parent._on_feature_saved(38)
            except RuntimeError:
                pass

    def _set_runtime_state(self, active: bool, mode: str = "") -> None:
        if self.runtime is not None and hasattr(self.runtime, "set_jiao_zhu_state"):
            try:
                self.runtime.set_jiao_zhu_state(active, MODE_LABELS.get(mode, mode))
            except Exception:
                pass

    def _ensure_items(self, count: int) -> None:
        need = max(40, int(count))
        if len(self._items) < need:
            try:
                self._items = collect_dancer_items(need)
            except Exception:
                from ..desktop_dance_stage import DancerItem, _placeholder_pixmap
                self._items = [DancerItem("图标", _placeholder_pixmap("图"), "builtin")]

    # ------------------------------------------------------------------
    def _set_status(self, text: str) -> None:
        self._status = text
        self._status_until = time.monotonic() + 4.0
        self.update()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        if self._stage is not None and not self._feature_enabled():
            self._stop_stage("功能开关已关闭")
            self._set_status("功能已关闭，桌面已恢复")
        self.update()

    # ------------------------------------------------------------------
    def _open_settings_window(self) -> None:
        if self.store is None:
            self._set_status("运行时未接入")
            return
        self._aux.open_settings(38, self.store, self.runtime,
                                on_saved=self._on_settings_saved, show_action=False)

    def _open_info_window(self) -> None:
        self._aux.open_info(38)

    def _on_settings_saved(self, fid: int) -> None:
        if self._stage is not None:
            if not self._feature_enabled():
                self._stop_stage("功能开关已关闭")
            else:
                cfg = self._cfg()
                if len(self._items) and cfg.count != len(self._stage._items):
                    self._restart_stage()
                else:
                    self._ensure_items(cfg.count)
                    self._stage.apply_config(cfg)
                    self._set_runtime_state(True, cfg.mode)
        self._parents_notify()
        self.update()

    # ------------------------------------------------------------------
    def _apply_live(self) -> None:
        if self._stage is None:
            return
        cfg = self._cfg()
        self._ensure_items(cfg.count)
        if len(self._items) < cfg.count:
            self._restart_stage()
            return
        self._stage.apply_config(cfg)
        self._set_runtime_state(True, cfg.mode)

    def _start_stage(self) -> None:
        if self.store is None:
            self._set_status("运行时未接入")
            return
        cfg = self._cfg()
        self._ensure_items(cfg.count)
        try:
            if not self._feature_enabled():
                self.store.set_enabled(38, True)
        except Exception:
            pass
        items = list(self._items[:cfg.count])
        cfg.ball_index = cfg.ball_index % max(1, len(items))
        stage = DesktopDanceStage(items, cfg, on_stop=self._on_stage_stopped, parent=None)
        stage.modeChanged.connect(self._on_stage_mode_changed)
        self._stage = stage
        self._started_at = time.monotonic()
        stage.start()
        self._set_runtime_state(True, cfg.mode)
        self._parents_notify()
        self._set_status("教主降世已开始 · 按 Esc 或点击桌面即可恢复")

    def _stop_stage(self, reason: str = "") -> None:
        stage = self._stage
        self._stage = None
        if stage is not None:
            try:
                stage.stop_silent()
            except Exception:
                pass
        self._set_runtime_state(False)
        self._parents_notify()
        if reason:
            self._set_status(f"桌面已恢复（{reason}）")
        self.update()

    def _restart_stage(self) -> None:
        self._stop_stage()
        self._start_stage()
        self._set_status("图标数量已调整 · 重新开始降世")

    def _on_stage_stopped(self, reason: str) -> None:
        self._stage = None
        self._set_runtime_state(False)
        self._parents_notify()
        self._set_status(f"桌面已恢复（{reason}）" if reason else "桌面已恢复")
        self.update()

    def _on_stage_mode_changed(self, mode: str) -> None:
        self._set("mode", mode)
        self._set_runtime_state(True, mode)
        self._parents_notify()
        self.update()

    def _cycle_ball(self, delta: int) -> None:
        cfg = self._cfg()
        self._ensure_items(cfg.count)
        n = max(1, min(cfg.count, len(self._items)))
        idx = (cfg.ball_index + delta) % n
        self._set("ball_index", idx)
        self._apply_live()
        name = self._items[idx].name if idx < len(self._items) else f"图标 {idx + 1}"
        self._set_status(f"篮球图标：{name}")

    def _change_param(self, key: str, delta: int) -> None:
        spec = self._param_specs.get(key)
        if spec is None:
            return
        cur = int(self._get(key, spec.default) or spec.default)
        step = max(1, int(getattr(spec, "step", 1) or 1))
        lo = int(spec.minimum if spec.minimum is not None else cur)
        hi = int(spec.maximum if spec.maximum is not None else cur)
        new_val = max(lo, min(hi, cur + delta * step))
        if new_val == cur:
            return
        self._set(key, new_val)
        if key == "count" and self._stage is not None:
            self._restart_stage()
        else:
            self._apply_live()
        self.update()

    def _toggle(self, key: str) -> None:
        cur = bool(self._get(key, False))
        self._set(key, not cur)
        self._apply_live()
        self.update()

    def _set_mode(self, mode: str) -> None:
        if mode not in MODES:
            return
        self._set("mode", mode)
        self._apply_live()
        self._set_status(f"已切换模式：{MODE_LABELS.get(mode, mode)}")
        self.update()

    def _reset_defaults(self) -> None:
        for key, spec in self._param_specs.items():
            self._set(key, spec.default)
        self._set("auto_switch", False)
        self._set("follow_beat", True)
        self._set("show_names", True)
        self._set("ball_index", 0)
        if self._stage is not None:
            self._restart_stage()
        self._set_status("参数已恢复默认")
        self.update()

    # ------------------------------------------------------------------
    def _do_action(self, action: str) -> None:
        if action in ("close", "top_close"):
            self.close()
            return
        if action == "settings":
            self._open_settings_window()
            return
        if action == "book":
            self._open_info_window()
            return
        if action == "start":
            if self._stage is not None:
                self._stop_stage("用户点击恢复桌面")
            else:
                self._start_stage()
            return
        if action == "reset":
            self._reset_defaults()
            return
        if action.startswith("mode:"):
            self._set_mode(action.split(":", 1)[1])
            return
        if action == "toggle:auto_switch":
            self._toggle("auto_switch")
            return
        if action == "toggle:follow_beat":
            self._toggle("follow_beat")
            return
        if action == "toggle:show_names":
            self._toggle("show_names")
            return
        if action == "ball:prev":
            self._cycle_ball(-1)
            return
        if action == "ball:next":
            self._cycle_ball(1)
            return
        if action.startswith("param:"):
            parts = action.split(":")
            if len(parts) == 3:
                self._change_param(parts[1], 1 if parts[2] == "+" else -1)

    # ------------------------------------------------------------------
    def _hit_at(self, pos: QPointF) -> str:
        if _TOP_CLOSE_RECT.contains(pos):
            return "top_close"
        if _SETTINGS_RECT.contains(pos):
            return "settings"
        if _BOOK_RECT.contains(pos):
            return "book"
        if _CLOSE_RECT.contains(pos):
            return "close"
        if _START_RECT.contains(pos):
            return "start"
        if _RESET_RECT.contains(pos):
            return "reset"
        for i, mode in enumerate(MODES):
            if mode_rect(i).contains(pos):
                return f"mode:{mode}"
        for i, key in enumerate(("auto_switch", "follow_beat", "show_names")):
            if toggle_rect(i).contains(pos):
                return f"toggle:{key}"
        if _BALL_PREV.contains(pos):
            return "ball:prev"
        if _BALL_NEXT.contains(pos):
            return "ball:next"
        for i, key in enumerate(("speed_pct", "size_pct", "count")):
            if param_minus_rect(i).contains(pos):
                return f"param:{key}:-"
            if param_plus_rect(i).contains(pos):
                return f"param:{key}:+"
        return ""

    def _in_top_controls(self, pos: QPointF) -> bool:
        return (_TOP_CLOSE_RECT.contains(pos) or _SETTINGS_RECT.contains(pos)
                or _BOOK_RECT.contains(pos))

    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        self._ensure_items(self._cfg().count)
        if not self._timer.isActive():
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        if self._stage is not None:
            self._stop_stage()
        self._aux.close_all()
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover:
            self._hover = ""
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        if pos.y() < 44.0 and not self._in_top_controls(pos):
            self._drag = True
            self._drag_off = event.globalPosition() - self.frameGeometry().topLeft()
            return
        hit = self._hit_at(pos)
        if hit:
            self._do_action(hit)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag:
            self.move((event.globalPosition() - self._drag_off).toPoint())
            return
        pos = event.position()
        hit = self._hit_at(pos)
        if pos.y() < 44.0 and not hit:
            if self._hover:
                self._hover = ""
                self.update()
            self.setCursor(Qt.SizeAllCursor)
            return
        if hit != self._hover:
            self._hover = hit
            self.update()
        self.setCursor(Qt.PointingHandCursor if hit else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = False

    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        clip_cyber_surface(p, MW, MH)
        p.drawPixmap(0, 0, self._bg)
        paint_cyber_frame(p, MW, MH)

        draw_holo_title(p, "教主降世", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(292, 19, _SETTINGS_RECT.left() - 8.0 - 292.0, 16),
                  "JIAO ZHU // DESKTOP DANCE", 9.2,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hover == "settings",
                             active=self._aux.settings_open)
        draw_book_button(p, _BOOK_RECT, hot=self._hover == "book",
                         active=self._aux.info_open)
        draw_round_close_button(p, _TOP_CLOSE_RECT, hot=self._hover == "top_close")

        self._paint_hero(p)
        draw_section_title(p, "舞蹈模式", 26.0, 150.0, 0.0, 0)
        self._paint_modes(p)
        self._paint_toggles(p)
        self._paint_ball(p)
        for i in range(3):
            self._paint_param(p, i)
        self._paint_info(p)
        self._paint_footer(p)
        p.end()

    # ------------------------------------------------------------------
    def _paint_hero(self, p: QPainter) -> None:
        r = _HERO_RECT
        cfg = self._cfg()
        active = self._stage is not None
        col = _CYAN if active else _GRAY
        path = chamfer_path(r, 10.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(8, 14, 34, 178))
        p.drawPath(path)
        pen = QPen(QBrush(lin_grad(r, [(0.0, rgb(col.red(), col.green(), col.blue(), 230)),
                                        (1.0, rgb(120, 70, 170, 130))], 0.0)), 1.5)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setBrush(Qt.NoBrush)
        p.setPen(pen)
        p.drawPath(path)
        p.restore()

        bar = QRectF(r.x() + 18.0, r.y() + 18.0, 4.0, 42.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(lin_grad(bar, [(0.0, rgb(col.red(), col.green(), col.blue(), 240)),
                                         (1.0, rgb(col.red(), col.green(), col.blue(), 70))], 90.0)))
        p.drawRoundedRect(bar, 2.0, 2.0)
        p.restore()

        draw_text(p, QRectF(r.x() + 34.0, r.y() + 7.0, r.width() - 170.0, 28.0),
                  "教主降世", 19.0, _TEXT, bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        mode_label = "降世中" if active else "待命"
        draw_text(p, QRectF(r.right() - 142.0, r.y() + 6.0, 122.0, 38.0),
                  mode_label, 24.0, col, bold=True, families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.right() - 142.0, r.y() + 42.0, 122.0, 15.0),
                  MODE_LABELS.get(cfg.mode, cfg.mode) if active else "等待开始",
                  9.4, rgb(170, 198, 230), families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter)

        if active:
            status = "· 正在降世 · 桌面图标起舞中"
            s_col = _GREEN
        else:
            status = "· 未开启 · 默认关闭，点击下方按钮手动开始"
            s_col = _GRAY
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 36.0, r.width() - 180.0, 16.0),
                  status, 9.4, s_col, bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 55.0, r.width() - 180.0, 16.0),
                  f"{MODE_LABELS.get(cfg.mode, cfg.mode)} · 图标 {cfg.count} 个 · "
                  f"速度 {cfg.speed_pct}% · 幅度 {cfg.size_pct}% · 120 BPM",
                  9.2, rgb(226, 238, 252), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        tail = ("按 Esc、点击桌面任意位置或点「恢复桌面」立即还原"
                if active else "只绘制图标副本，从不移动、改名或删除任何真实桌面文件")
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 74.0, r.width() - 180.0, 15.0),
                  tail, 8.6, _DIM, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_modes(self, p: QPainter) -> None:
        cfg = self._cfg()
        for i, mode in enumerate(MODES):
            r = mode_rect(i)
            selected = cfg.mode == mode
            hot = self._hover == f"mode:{mode}"
            path = chamfer_path(r, 8.0)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(24, 56, 96, 195) if selected else
                       (rgb(20, 42, 78, 168) if hot else rgb(10, 18, 40, 144)))
            p.drawPath(path)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(rgb(125, 249, 255, 220 if selected else (140 if hot else 80)),
                          1.4 if selected else 1.0))
            p.drawPath(path)
            p.restore()
            draw_text(p, QRectF(r.x(), r.y() + 6.0, r.width(), 24.0),
                      MODE_LABELS[mode], 12.4,
                      _TEXT if selected else rgb(196, 216, 240), bold=selected,
                      families=_FAM, align=Qt.AlignCenter)
            sub = {"basketball": "拼成小人运球", "snake": "长队 S/Y 波浪",
                   "groove": "站位律动弹跳", "free": "四散飞舞旋转"}[mode]
            draw_text(p, QRectF(r.x(), r.y() + 28.0, r.width(), 15.0),
                      sub, 8.0, _CYAN if selected else rgb(128, 154, 190), families=_FAM,
                      align=Qt.AlignCenter, elide=True)

    def _paint_toggles(self, p: QPainter) -> None:
        keys = ("auto_switch", "follow_beat", "show_names")
        labels = ("自动切换", "跟随节拍", "图标名称")
        for i, (key, label) in enumerate(zip(keys, labels)):
            r = toggle_rect(i)
            on = bool(self._get(key, key != "auto_switch"))
            hot = self._hover == f"toggle:{key}"
            path = chamfer_path(r, 7.0)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(14, 26, 52, 165) if not hot else rgb(20, 40, 74, 180))
            p.drawPath(path)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(rgb(96, 160, 224, 110 if hot else 78), 1.0))
            p.drawPath(path)
            p.restore()
            dot_x = r.x() + 18.0
            cy = r.center().y()
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(_GREEN if on else rgb(92, 108, 134))
            p.drawEllipse(QPointF(dot_x, cy), 4.0, 4.0)
            p.restore()
            draw_text(p, QRectF(r.x() + 30.0, r.y(), r.width() - 38.0, r.height()),
                      f"{label} · {'开' if on else '关'}", 9.6,
                      _TEXT if on else rgb(150, 172, 202), bold=on,
                      families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _ball_name(self, idx: int) -> str:
        if not self._items:
            return f"图标 {idx + 1}"
        total = max(1, min(self._cfg().count, len(self._items)))
        return self._items[idx % total].name

    def _paint_ball(self, p: QPainter) -> None:
        r = _BALL_ROW
        cfg = self._cfg()
        path = chamfer_path(r, 7.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(10, 18, 40, 142))
        p.drawPath(path)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(96, 150, 214, 82), 1.0))
        p.drawPath(path)
        p.restore()
        draw_text(p, QRectF(r.x() + 12.0, r.y(), 150.0, r.height()),
                  "篮球图标（打篮球用）", 9.5, rgb(180, 206, 236), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        name = self._ball_name(cfg.ball_index)
        draw_text(p, _BALL_TEXT, name, 9.7, _CYAN, bold=True, families=_FAM,
                  align=Qt.AlignCenter, elide=True)
        paint_neon_button(p, _BALL_PREV, "<", hot=self._hover == "ball:prev", px=11.0)
        paint_neon_button(p, _BALL_NEXT, ">", hot=self._hover == "ball:next", px=11.0)

    def _paint_param(self, p: QPainter, i: int) -> None:
        keys = ("speed_pct", "size_pct", "count")
        labels = ("舞步速度", "动作幅度", "参与图标数量")
        key = keys[i]
        spec = self._param_specs.get(key)
        unit = spec.unit if spec is not None else ""
        val = int(self._get(key, spec.default if spec is not None else 100) or 0)
        r = param_row_rect(i)
        path = chamfer_path(r, 7.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(10, 18, 40, 142))
        p.drawPath(path)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(96, 150, 214, 82), 1.0))
        p.drawPath(path)
        p.restore()
        draw_text(p, QRectF(r.x() + 12.0, r.y(), 160.0, r.height()),
                  labels[i], 9.7, rgb(190, 214, 242), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        minus = param_minus_rect(i)
        plus = param_plus_rect(i)
        paint_neon_button(p, minus, "−", hot=self._hover == f"param:{key}:-", px=13.0)
        paint_neon_button(p, plus, "＋", hot=self._hover == f"param:{key}:+", px=13.0)
        mid = QRectF(minus.right() + 4.0, r.y(), plus.x() - minus.right() - 8.0, r.height())
        draw_text(p, mid, f"{val} {unit}".strip(), 10.6, _TEXT, bold=True, families=_FAM,
                  align=Qt.AlignCenter, elide=True)

    def _paint_info(self, p: QPainter) -> None:
        r = _INFO_RECT
        path = chamfer_path(r, 9.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(rgb(8, 14, 34, 126))
        p.drawPath(path)
        p.setPen(QPen(rgb(96, 150, 214, 80), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.restore()
        draw_text(p, QRectF(r.x() + 16.0, r.y() + 9.0, r.width() - 32.0, 18.0),
                  "教主降世 · 使用说明", 10.2, _CYAN, bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        lines = (
            "① 开始后桌面图标临时拼成舞者，只在舞台窗口里画副本，不移动、改名或删除真实文件。",
            "② 按 Esc、点击桌面任意位置、点「恢复桌面」或关闭本窗口，桌面立即恢复原样。",
            "③ 离线内置 120 BPM 节拍，速度滑块可整体加快/放慢舞步；不采集系统音频、不联网。",
            "④ 功能思路移植自 DesktopDance（© 2026 Jennifer Fang，PolyForm Noncommercial 1.0.0）。",
        )
        for i, line in enumerate(lines):
            draw_text(p, QRectF(r.x() + 16.0, r.y() + 30.0 + i * 18.0, r.width() - 32.0, 16.0),
                      line, 8.6, rgb(162, 188, 220) if i < 3 else rgb(112, 136, 170),
                      families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_footer(self, p: QPainter) -> None:
        active = self._stage is not None
        if self._status and time.monotonic() < self._status_until:
            msg, col = self._status, rgb(255, 198, 150)
        elif active:
            msg = f"· 降世中 · 已运行 {_fmt_clock(time.monotonic() - self._started_at)} · 按 Esc 或点击桌面恢复"
            col = _CYAN
        else:
            msg = "就绪 · 默认关闭，点击「开始降世」后桌面图标才会临时起舞"
            col = rgb(132, 156, 190)
        draw_text(p, QRectF(26.0, 586.0, MW - 52.0, 20.0), msg, 9.1, col,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(26.0, 604.0, MW - 52.0, 18.0),
                  "Esc / 点击桌面立即恢复 · 不修改任何真实桌面图标 · 离线运行不联网",
                  8.5, rgb(112, 136, 170), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        paint_neon_button(p, _START_RECT, "恢复桌面" if active else "开始降世",
                          primary=True, hot=self._hover == "start", px=10.8)
        paint_neon_button(p, _RESET_RECT, "重置参数", hot=self._hover == "reset", px=10.2)
        paint_neon_button(p, _CLOSE_RECT, "关闭", hot=self._hover == "close", px=11.5)