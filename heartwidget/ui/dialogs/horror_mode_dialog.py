"""独立「恐怖片模式」窗口：惊吓刺激计数、承受能力评估、最近惊吓记录与开始/结束控制。

入口：
  · 监测面板中点击「恐怖片模式」卡片或世界树特色模式里的条目（独立功能窗口）。
  · 世界树核心圆球连点 5 次已改为打开独立的「世界树核心」窗口，与本窗口无关。
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog

from ...features.horror_mode import HorrorEvent, HorrorSnapshot, tolerance_for_count
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import draw_text, lin_grad, rgb
from .cyber_frame import clip_cyber_surface
from .cyber_frame import (
    build_cyber_backdrop, paint_cyber_frame, paint_neon_button,
)
from .feature_aux import FeatureAuxWindows
from .holo_paint import (
    draw_book_button, draw_holo_title, draw_round_close_button, draw_section_title,
    draw_settings_button,
)

MW, MH = 620.0, 650.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_CLOSE_RECT = QRectF(MW - 112.0, 594.0, 86.0, 34.0)
# 顶栏右上角：齿轮设置 + 书本说明 + 关闭窗口
_TOP_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_BOOK_RECT = QRectF(MW - 86.0, 16.0, 28.0, 28.0)
_SETTINGS_RECT = QRectF(MW - 122.0, 16.0, 28.0, 28.0)
_START_RECT = QRectF(26.0, 594.0, 156.0, 34.0)
_RESET_RECT = QRectF(192.0, 594.0, 96.0, 34.0)
_HERO_RECT = QRectF(26.0, 56.0, MW - 52.0, 152.0)
_METRIC_Y, _METRIC_H = 218.0, 88.0
_TIMELINE_CARD = QRectF(26.0, 320.0, MW - 52.0, 212.0)
_ROW_H = 36.0
_MAX_ROWS = 5


def _line_color(tk, base_alpha: int) -> QColor:
    """内部分隔线：取统一边框色相，Alpha 随背景不透明度联动。"""
    col = QColor(tk.border_strong)
    col.setAlpha(max(1, min(255, int(tk.alpha_for(base_alpha)))))
    return col


def _soft_color(color, tk, base_alpha: int) -> QColor:
    """保留功能语义色相，仅把 Alpha 映射到当前背景不透明度（默认玻璃 90% 时与旧值一致）。"""
    col = QColor(color)
    col.setAlpha(max(1, min(255, int(tk.alpha_for(base_alpha)))))
    return col

_LEVEL_COLOR = {
    5: rgb(125, 249, 255),
    4: rgb(128, 236, 255),
    3: rgb(255, 214, 120),
    2: rgb(255, 156, 112),
    1: rgb(255, 86, 108),
    0: rgb(166, 186, 214),
}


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


def metric_rect(i: int) -> QRectF:
    gap = 8.0
    w = (MW - 52.0 - gap * 3) / 4.0
    return QRectF(26.0 + i * (w + gap), _METRIC_Y, w, _METRIC_H)


def timeline_rect() -> QRectF:
    return QRectF(_TIMELINE_CARD)


def _fmt_clock(seconds: float) -> str:
    s = max(0, int(seconds or 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def _fmt_time(ts: float) -> str:
    try:
        return time.strftime("%H:%M:%S", time.localtime(float(ts)))
    except Exception:
        return "--:--:--"


class HorrorModeDialog(QDialog):
    """独立恐怖片模式窗口：展示惊吓统计与承受能力评级，支持开始/结束、清空统计。"""

    def __init__(self, parent=None, *, runtime=None, store=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.store = store
        self._hover = ""
        self._drag = False
        self._drag_off = QPointF()
        self._status = ""
        self._status_until = 0.0
        self._snap = HorrorSnapshot()
        self._last_snap_at = time.monotonic()
        self._aux = FeatureAuxWindows(self)

        self.setWindowTitle("恐怖片模式")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_cyber_backdrop(MW, MH)
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)
        self._refresh()

    # ------------------------------------------------------------------
    def _set_status(self, text: str) -> None:
        self._status = text
        self._status_until = time.monotonic() + 4.0
        self.update()

    def _tick(self) -> None:
        if self.isVisible():
            self._refresh()

    def _refresh(self) -> None:
        if self.runtime is not None:
            try:
                snap = self.runtime.horror_snapshot()
                if isinstance(snap, HorrorSnapshot):
                    self._snap = snap
                    self._last_snap_at = time.monotonic()
            except Exception:
                pass
        self.update()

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
        return ""

    def _in_top_controls(self, pos: QPointF) -> bool:
        return (_TOP_CLOSE_RECT.contains(pos) or _SETTINGS_RECT.contains(pos)
                or _BOOK_RECT.contains(pos))

    def _open_settings_window(self) -> None:
        if self.store is None:
            self._set_status("运行时未接入")
            return
        self._aux.open_settings(34, self.store, self.runtime,
                                on_saved=self._on_settings_saved, show_action=False)

    def _open_info_window(self) -> None:
        self._aux.open_info(34)

    def _on_settings_saved(self, fid: int) -> None:
        if self.runtime is not None:
            try:
                enabled = bool(self.store.enabled(34)) if self.store is not None else True
                if hasattr(self.runtime, "set_horror_enabled"):
                    self.runtime.set_horror_enabled(enabled)
            except Exception:
                pass
        self._refresh()
        parent = self.parent()
        if parent is not None:
            try:
                if hasattr(parent, "_on_feature_saved"):
                    parent._on_feature_saved(int(fid))
            except RuntimeError:
                pass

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
            if self.runtime is None:
                self._set_status("运行时未接入")
                return
            if self._snap.active:
                snap = self.runtime.stop_horror_mode()
                self._snap = snap
                self._set_status(f"本场已结束：{snap.count} 次惊吓 · 承受力{snap.tolerance_label}")
            else:
                snap = self.runtime.start_horror_mode()
                self._snap = snap
                self._set_status("恐怖片模式已开始 · 正在统计惊吓刺激")
            self._refresh()
            return
        if action == "reset":
            if self.runtime is None:
                self._set_status("运行时未接入")
                return
            self._snap = self.runtime.reset_horror_mode()
            self._set_status("统计已清空")
            self._refresh()

    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        self._refresh()
        if not self._timer.isActive():
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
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

        draw_holo_title(p, "恐怖片模式", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(286, 19, _SETTINGS_RECT.left() - 8.0 - 286.0, 16),
                  "HORROR // SCARE DETECTOR", 9.5,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        # 右上角：齿轮设置（右侧弹独立设置窗）+ 书本说明 + 关闭窗口
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hover == "settings",
                             active=self._aux.settings_open)
        draw_book_button(p, _BOOK_RECT, hot=self._hover == "book",
                         active=self._aux.info_open)
        draw_round_close_button(p, _TOP_CLOSE_RECT, hot=self._hover == "top_close")

        self._paint_hero(p)
        for i in range(4):
            self._paint_metric(p, i)
        draw_section_title(p, "最近惊吓记录", 26.0, 298.0, 0.0, 0)
        self._paint_timeline(p)
        self._paint_footer(p)
        p.end()

    def _level_color(self, level: int):
        return _LEVEL_COLOR.get(int(level), _LEVEL_COLOR[0])

    def _paint_hero(self, p: QPainter) -> None:
        r = _HERO_RECT
        snap = self._snap
        hero_lit = bool(snap.active or snap.count > 0)
        col = self._level_color(snap.tolerance_level) if hero_lit else rgb(150, 176, 212)
        tk = current_tokens()
        # 主状态面板：统一 panel 底板（移除深蓝高不透明度切角底板与状态色→紫渐变霓虹边框）
        draw_aux_panel(p, r, role="panel", accent=QColor(col),
                       glow=hero_lit, tokens=tk)

        # 左侧状态光条（保留危险/警告/状态功能语义色，Alpha 随背景不透明度联动）
        bar = QRectF(r.x() + 18.0, r.y() + 20.0, 4.0, 46.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(lin_grad(bar, [(0.0, _soft_color(col, tk, 240)),
                                         (1.0, _soft_color(col, tk, 70))], 90.0)))
        p.drawRoundedRect(bar, 2.0, 2.0)
        p.restore()

        if snap.count > 0 or snap.active:
            headline = f"承受能力 · {snap.tolerance_label}"
        else:
            headline = "等待开始统计"
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 14.0, r.width() - 220.0, 38.0),
                  headline, 23.0,
                  col if (snap.active or snap.count > 0) else rgb(206, 224, 246),
                  bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        # 右侧大号惊吓次数
        draw_text(p, QRectF(r.right() - 166.0, r.y() + 10.0, 148.0, 52.0),
                  f"{snap.count}", 38.0, col if snap.count > 0 else rgb(186, 206, 232),
                  bold=True, families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_text(p, QRectF(r.right() - 166.0, r.y() + 62.0, 148.0, 16.0),
                  "次惊吓刺激", 9.6, rgb(168, 194, 226), families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter)
        # 状态点
        if snap.active:
            status, dot_col = "● 正在统计", rgb(255, 96, 118)
        elif snap.count > 0:
            status, dot_col = "■ 本场已结束", rgb(176, 198, 224)
        else:
            status, dot_col = "○ 未开始", rgb(150, 174, 206)
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 56.0, 240.0, 18.0), status, 9.6,
                  dot_col, bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)

        draw_text(p, QRectF(r.x() + 34.0, r.y() + 82.0, r.width() - 56.0, 20.0),
                  snap.tolerance_hint, 11.0, rgb(226, 238, 252), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        cur = f"{snap.current_bpm} BPM" if snap.current_bpm > 0 else "—"
        base = f"{snap.baseline_bpm} BPM" if snap.baseline_bpm > 0 else "—"
        peak = f"{snap.peak_bpm} BPM" if snap.peak_bpm > 0 else "—"
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 108.0, r.width() - 56.0, 18.0),
                  f"已监测 {_fmt_clock(snap.elapsed_s)}　·　当前 {cur}　·　近期基线 {base}　·　峰值 {peak}",
                  9.6, rgb(156, 190, 226), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        tail = ("观看恐怖片时自动识别猛然心率提升并计数" if snap.active else
                ("本场已结束，可再次开始或清空统计" if snap.count > 0 else
                 "点击下方「开始恐怖片模式」，自动统计本场惊吓次数"))
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 128.0, r.width() - 56.0, 16.0),
                  tail, 8.8, rgb(126, 152, 188), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_metric(self, p: QPainter, i: int) -> None:
        r = metric_rect(i)
        tk = current_tokens()
        # 指标卡：统一 card 底板（移除深蓝高不透明度切角底板与独立蓝边框）
        draw_aux_panel(p, r, role="card", tokens=tk)
        snap = self._snap
        titles = ("惊吓次数", "承受能力", "峰值心率", "当前心率")
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 7.0, r.width() - 20.0, 16.0), titles[i], 9.4,
                  rgb(142, 174, 210), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        accent = rgb(238, 250, 255)
        if i == 0:
            val, sub = f"{snap.count} 次", "猛然心率提升次数"
            accent = self._level_color(snap.tolerance_level) if snap.count > 0 else accent
        elif i == 1:
            val = snap.tolerance_label if (snap.active or snap.count > 0) else "—"
            sub = f"{snap.tolerance_level}/5 档 · 次数越少越强" if snap.tolerance_level > 0 else "等待统计"
            accent = self._level_color(snap.tolerance_level)
        elif i == 2:
            val = f"{snap.peak_bpm} BPM" if snap.peak_bpm > 0 else "—"
            sub = f"骤升窗口 {snap.rise_s:g} 秒"
        else:
            val = f"{snap.current_bpm} BPM" if snap.current_bpm > 0 else "—"
            sub = f"提升阈值 +{snap.delta_bpm} BPM"
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 26.0, r.width() - 20.0, 30.0), val, 17.0,
                  accent, bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 60.0, r.width() - 20.0, 16.0), sub, 8.4,
                  rgb(126, 152, 188), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_timeline(self, p: QPainter) -> None:
        r = _TIMELINE_CARD
        tk = current_tokens()
        # 最近惊吓记录分区：统一 panel 底板（移除深蓝高不透明度切角底板与独立边框）
        draw_aux_panel(p, r, role="panel", tokens=tk)
        events: list[HorrorEvent] = list(reversed(self._snap.events))[:_MAX_ROWS]
        if not events:
            draw_text(p, QRectF(r.x() + 18.0, r.y() + 16.0, r.width() - 36.0, 24.0),
                      "暂无惊吓记录 · 开始后出现猛然心率提升会按时间记录在这里",
                      9.8, rgb(132, 156, 190), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            return
        for i, ev in enumerate(events):
            y = r.y() + 9.0 + i * _ROW_H
            if i > 0:
                p.setPen(QPen(_line_color(tk, 44), 0.8))
                p.drawLine(QPointF(r.x() + 12.0, y), QPointF(r.right() - 12.0, y))
            cy = y + _ROW_H / 2.0
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(255, 96, 118))
            p.drawEllipse(QPointF(r.x() + 17.0, cy), 3.0, 3.0)
            p.restore()
            draw_text(p, QRectF(r.x() + 27.0, y, 78.0, _ROW_H), _fmt_time(ev.ts), 8.8,
                      rgb(148, 178, 214), families=["Segoe UI", "Microsoft YaHei UI"],
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            draw_text(p, QRectF(r.x() + 104.0, y, 68.0, _ROW_H), f"惊吓 #{ev.index}", 9.0,
                      rgb(255, 132, 146), bold=True, families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            detail = (f"心率 {ev.from_bpm} → {ev.peak_bpm} BPM（+{ev.delta_bpm}）"
                      f" · 猛然提升 · 用时 {ev.rise_s:.1f} 秒")
            draw_text(p, QRectF(r.x() + 178.0, y, r.width() - 190.0, _ROW_H), detail, 9.3,
                      rgb(224, 238, 252), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_footer(self, p: QPainter) -> None:
        snap = self._snap
        if self._status and time.monotonic() < self._status_until:
            msg, col = self._status, rgb(255, 176, 190)
        else:
            msg = (f"判定：{snap.rise_s:g} 秒内较近期低点骤升 ≥ {snap.delta_bpm} BPM"
                   f" · 同次惊吓冷却合并 {snap.cooldown_s:g} 秒")
            col = rgb(132, 156, 190)
        draw_text(p, QRectF(26.0, 538.0, MW - 52.0, 22.0), msg, 9.2, col,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(26.0, 557.0, MW - 52.0, 18.0),
                  "次数越多 → 承受能力越弱　·　次数越少 → 承受能力越强　·　数据仅保存在本次运行内存中",
                  8.6, rgb(112, 136, 170), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        paint_neon_button(p, _START_RECT, "结束本场" if snap.active else "开始恐怖片模式",
                          primary=True, hot=self._hover == "start", px=10.8)
        paint_neon_button(p, _RESET_RECT, "清空统计", hot=self._hover == "reset", px=10.0)
        paint_neon_button(p, _CLOSE_RECT, "关闭", hot=self._hover == "close", px=11.5)