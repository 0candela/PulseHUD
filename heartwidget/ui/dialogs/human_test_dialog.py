"""独立「人类测试」窗口：四路心率特征并行比对与综合判定。

入口：监测面板「人类测试」卡片 / 世界树「特色模式」条目（独立功能窗口）。
右上角依次为齿轮设置（右侧弹独立设置窗）、书本说明、关闭窗口；
与恐怖片模式、动态识别等独立功能窗保持同一套全息风格与互斥规则。
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog

from ...features.human_test import HumanEvent, HumanSnapshot
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import draw_text, lin_grad, rgb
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
_RESET_RECT = QRectF(208.0, 634.0, 96.0, 34.0)
_HERO_RECT = QRectF(26.0, 54.0, MW - 52.0, 116.0)
_GRID_X, _GRID_Y = 26.0, 180.0
_GRID_GAP_X, _GRID_GAP_Y = 10.0, 10.0
_CARD_W = (MW - 52.0 - _GRID_GAP_X) / 2.0
_CARD_H = 94.0
_TIMELINE_CARD = QRectF(26.0, 410.0, MW - 52.0, 170.0)
_ROW_H = 34.0
_MAX_ROWS = 4

_CYAN = rgb(125, 249, 255)
_GREEN = rgb(86, 255, 190)
_RED = rgb(255, 86, 108)
_YELLOW = rgb(255, 206, 112)
_GRAY = rgb(142, 168, 200)
_TEXT = rgb(228, 240, 254)
_DIM = rgb(126, 152, 188)

_VERDICT_COLOR = {
    "human": _CYAN,
    "fake": _RED,
    "waiting": _YELLOW,
    "idle": _GRAY,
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


def scheme_rect(i: int) -> QRectF:
    col, row = i % 2, i // 2
    return QRectF(_GRID_X + col * (_CARD_W + _GRID_GAP_X),
                  _GRID_Y + row * (_CARD_H + _GRID_GAP_Y), _CARD_W, _CARD_H)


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


class HumanTestDialog(QDialog):
    """独立「人类测试」窗口：四张对比框 + 综合判定 + 最近变化记录。"""

    def __init__(self, parent=None, *, runtime=None, store=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.store = store
        self._hover = ""
        self._drag = False
        self._drag_off = QPointF()
        self._status = ""
        self._status_until = 0.0
        self._snap = HumanSnapshot()
        self._aux = FeatureAuxWindows(self)

        self.setWindowTitle("人类测试")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_cyber_backdrop(MW, MH)
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(400)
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
                snap = self.runtime.human_snapshot()
                if isinstance(snap, HumanSnapshot):
                    self._snap = snap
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
        self._aux.open_settings(37, self.store, self.runtime,
                                on_saved=self._on_settings_saved, show_action=False)

    def _open_info_window(self) -> None:
        self._aux.open_info(37)

    def _on_settings_saved(self, fid: int) -> None:
        if self.runtime is not None:
            try:
                enabled = bool(self.store.enabled(37)) if self.store is not None else True
                if hasattr(self.runtime, "set_human_enabled"):
                    self.runtime.set_human_enabled(enabled)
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
                snap = self.runtime.stop_human_test()
                self._snap = snap
                self._set_status(f"本场已结束：综合判定 {snap.verdict} · 迟缓 {snap.slow_count} 次")
            else:
                snap = self.runtime.start_human_test()
                self._snap = snap
                self._set_status("人类测试已开始 · 正在并行比对四路心率特征")
            self._refresh()
            return
        if action == "reset":
            if self.runtime is None:
                self._set_status("运行时未接入")
                return
            self._snap = self.runtime.reset_human_test()
            self._set_status("记录已清空")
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

        draw_holo_title(p, "人类测试", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(292, 19, _SETTINGS_RECT.left() - 8.0 - 292.0, 16),
                  "HUMAN TEST // REAL-TIME COMPARE", 9.2,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hover == "settings",
                             active=self._aux.settings_open)
        draw_book_button(p, _BOOK_RECT, hot=self._hover == "book",
                         active=self._aux.info_open)
        draw_round_close_button(p, _TOP_CLOSE_RECT, hot=self._hover == "top_close")

        self._paint_hero(p)
        for i in range(4):
            self._paint_scheme(p, i)
        draw_section_title(p, "最近变化记录", 26.0, 388.0, 0.0, 0)
        self._paint_timeline(p)
        self._paint_footer(p)
        p.end()

    # ------------------------------------------------------------------
    def _paint_hero(self, p: QPainter) -> None:
        r = _HERO_RECT
        snap = self._snap
        col = _VERDICT_COLOR.get(snap.verdict_key, _GRAY)
        tk = current_tokens()
        # 综合判定面板：统一 panel 底板（移除深蓝高不透明度填充与判定色→紫渐变霓虹切角外框）
        draw_aux_panel(p, r, role="panel", tokens=tk)

        # 左侧判定光条（保留人类/伪人/待测状态语义色，透明度随背景不透明度联动）
        bar = QRectF(r.x() + 18.0, r.y() + 18.0, 4.0, 44.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(lin_grad(bar, [(0.0, _soft_color(col, tk, 240)),
                                         (1.0, _soft_color(col, tk, 70))], 90.0)))
        p.drawRoundedRect(bar, 2.0, 2.0)
        p.restore()

        draw_text(p, QRectF(r.x() + 34.0, r.y() + 8.0, r.width() - 188.0, 32.0),
                  "人类测试 · 综合判定", 20.0, _TEXT, bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        # 右侧大号综合判定
        draw_text(p, QRectF(r.right() - 150.0, r.y() + 5.0, 130.0, 48.0),
                  snap.verdict, 34.0 if len(snap.verdict) <= 2 else 26.0,
                  col, bold=True, families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_text(p, QRectF(r.right() - 150.0, r.y() + 53.0, 130.0, 15.0),
                  "综合判定", 9.2, rgb(166, 192, 224), families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter)

        if snap.active:
            status, dot_col = "● 正在检测", rgb(86, 255, 190)
        elif snap.has_session:
            status, dot_col = "■ 本场已结束", rgb(176, 198, 224)
        else:
            status, dot_col = "○ 未开始", rgb(150, 174, 206)
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 40.0, 220.0, 16.0), status, 9.5,
                  dot_col, bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 58.0, r.width() - 56.0, 18.0),
                  snap.verdict_hint, 10.2, _TEXT, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        cur = f"{snap.current_bpm} BPM" if snap.current_bpm > 0 else "—"
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 78.0, r.width() - 56.0, 16.0),
                  f"已监测 {_fmt_clock(snap.elapsed_s)}　·　当前 {cur}　·　正常变化 {snap.normal_count} 次　·　迟缓 {snap.slow_count} 次",
                  9.3, rgb(156, 190, 226), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        tail = ("任一路出现远低于正常或过于机械即判定为伪人；本功能仅供娱乐参考"
                if snap.active else
                ("本场已结束，可清空记录后重新开始" if snap.has_session else
                 "点击下方「开始人类测试」，实时比对正常人类的心率变化特征"))
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 96.0, r.width() - 56.0, 14.0),
                  tail, 8.6, _DIM, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _scheme_info(self, i: int):
        """返回 (标题, 主值, 标准行, 补充说明, 状态标签, 标签颜色)。"""
        s = self._snap
        if i == 0:
            slow = s.slow_count > 0
            if slow:
                tag, col = "迟缓", _RED
            elif s.normal_count > 0:
                tag, col = "正常", _GREEN
            else:
                tag, col = "观察中", _GRAY
            if s.last_rise_speed is not None or s.last_fall_speed is not None:
                up = f"{s.last_rise_speed:.1f}" if s.last_rise_speed is not None else "—"
                dn = f"{s.last_fall_speed:.1f}" if s.last_fall_speed is not None else "—"
                main = f"升 {up} · 降 {dn}"
            elif s.live_speed_bpm_per_min is not None and s.live_delta_bpm >= s.min_change_bpm:
                arrow = "↑" if s.live_direction == "rise" else "↓"
                main = f"{arrow} {s.live_delta_bpm} · {s.live_speed_bpm_per_min:.1f}"
            else:
                main = "—"
            std = f"BPM/分 · 正常≥{s.normal_speed_bpm_per_min} · 远低<{s.slow_bpm_per_min}"
            detail = f"迟缓 {s.slow_count} 次 · 正常 {s.normal_count} 次 · 幅度≥{s.min_change_bpm} BPM"
            return "① 升降速度", main, std, detail, tag, col
        if i == 1:
            if s.hrr_status == "normal":
                tag, col = "正常", _GREEN
            elif s.hrr_status == "slow":
                tag, col = "迟缓", _RED
            elif s.hrr_status == "borderline":
                tag, col = "偏慢", _YELLOW
            elif s.hrr_status == "pending":
                tag, col = "计时中", _YELLOW
            else:
                tag, col = "观察中", _GRAY
            if s.hrr_status == "pending":
                main = f"等待 {s.hrr_pending_s:.0f} 秒"
                detail = f"峰值 {s.hrr_peak_bpm} BPM · 60 秒后自动比对"
            elif s.hrr_status in ("normal", "borderline", "slow") and s.hrr_drop_bpm is not None:
                main = f"下降 {s.hrr_drop_bpm} BPM"
                detail = f"峰值 {s.hrr_peak_bpm} → 恢复 {s.hrr_recovery_bpm} BPM · {s.hrr_elapsed_s:.0f} 秒"
            else:
                main = "—"
                detail = f"需先完成一次 ≥{s.min_change_bpm} BPM 的上升"
            std = f"峰值后 60 秒 · 正常≥{s.normal_speed_bpm_per_min} · 远低<{s.slow_bpm_per_min}"
            return "② 一分钟恢复 HRR1", main, std, detail, tag, col
        if i == 2:
            if s.resting_state == "normal":
                tag, col = "范围内", _GREEN
            elif s.resting_state in ("low", "high"):
                tag, col = ("偏低" if s.resting_state == "low" else "偏高"), _YELLOW
            else:
                tag, col = "观察中", _GRAY
            main = f"{s.resting_bpm} BPM" if s.resting_bpm > 0 else "—"
            std = f"正常成人静息 {s.resting_low_bpm}–{s.resting_high_bpm} BPM"
            detail = "仅作对照 · 单看高低不直接判定伪人"
            return "③ 静息心率范围", main, std, detail, tag, col
        # i == 3
        if s.rhythm_flat:
            tag, col = "过于机械", _RED
        elif s.rhythm_ready:
            tag, col = "自然", _GREEN
        else:
            tag, col = "采样中", _GRAY
        if s.rhythm_ready:
            main = f"波动 {s.rhythm_range_bpm} BPM"
            detail = f"最近 {s.flat_s} 秒峰谷差 ≤{s.flat_range_bpm} BPM 判机械"
        else:
            span = min(float(s.flat_s), max(0.0, float(s.elapsed_s)))
            main = f"采样中 {span:.0f}/{s.flat_s}s"
            detail = f"连续采样满 {s.flat_s} 秒后开始比对"
        std = "正常随呼吸有波动 · 过平疑似机械"
        return "④ 节律自然度", main, std, detail, tag, col

    def _paint_tag(self, p: QPainter, r: QRectF, text: str, col) -> None:
        w = max(42.0, 12.0 + len(text) * 11.5)
        pill = QRectF(r.right() - 10.0 - w, r.y() + 7.0, w, 18.0)
        tk = current_tokens()
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(_soft_color(col, tk, 42))
        p.drawRoundedRect(pill, 5.0, 5.0)
        p.setPen(QPen(_soft_color(col, tk, 160), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(pill, 5.0, 5.0)
        p.restore()
        draw_text(p, pill, text, 8.2, col, bold=True, families=_FAM,
                  align=Qt.AlignCenter)

    def _paint_scheme(self, p: QPainter, i: int) -> None:
        r = scheme_rect(i)
        tk = current_tokens()
        snap = self._snap
        # 四路对比卡：统一 card 底板；未开始且无会话时使用统一 disabled 态
        draw_aux_panel(p, r, role="card",
                       disabled=not snap.active and not snap.has_session, tokens=tk)
        title, main, std, detail, tag, col = self._scheme_info(i)
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 5.0, r.width() - 92.0, 20.0),
                  title, 9.8, rgb(186, 212, 240), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        self._paint_tag(p, r, tag, col)
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 25.0, r.width() - 20.0, 26.0),
                  main, 15.8, _TEXT if tag != "观察中" else rgb(196, 214, 238),
                  bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 52.0, r.width() - 20.0, 15.0),
                  std, 8.3, rgb(140, 170, 206), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 69.0, r.width() - 20.0, 16.0),
                  detail, 8.3, rgb(162, 190, 222), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_timeline(self, p: QPainter) -> None:
        r = _TIMELINE_CARD
        tk = current_tokens()
        # 最近变化记录：统一 panel 底板（移除深蓝高不透明度填充与独立霓虹边框）
        draw_aux_panel(p, r, role="panel", tokens=tk)
        events: list[HumanEvent] = list(reversed(self._snap.events))[:_MAX_ROWS]
        if not events:
            msg = ("暂无变化记录 · 完成一次达到幅度阈值的心率升降后会按时间记录在这里"
                   if not self._snap.has_session else
                   "暂无完整变化记录 · 结束本场时会结算当前已达到幅度阈值的变化")
            if self._snap.live_slow:
                msg = "当前变化速度已判定为迟缓，转向或结束本场后会记入这里"
            draw_text(p, QRectF(r.x() + 18.0, r.y() + 18.0, r.width() - 36.0, 24.0),
                      msg, 9.6, rgb(132, 156, 190), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            return
        for i, ev in enumerate(events):
            y = r.y() + 8.0 + i * _ROW_H
            if i > 0:
                p.setPen(QPen(_line_color(tk, 44), 0.8))
                p.drawLine(QPointF(r.x() + 12.0, y), QPointF(r.right() - 12.0, y))
            cy = y + _ROW_H / 2.0
            dot_col = _RED if ev.slow else _GREEN
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(_soft_color(dot_col, tk, 255))
            p.drawEllipse(QPointF(r.x() + 17.0, cy), 3.0, 3.0)
            p.restore()
            draw_text(p, QRectF(r.x() + 27.0, y, 66.0, _ROW_H), _fmt_time(ev.ts), 8.7,
                      rgb(148, 178, 214), families=["Segoe UI", "Microsoft YaHei UI"],
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            kind = "上升" if ev.kind == "rise" else "下降"
            label = f"{kind} · {'迟缓' if ev.slow else '正常'}"
            draw_text(p, QRectF(r.x() + 94.0, y, 82.0, _ROW_H), label, 9.0, dot_col,
                      bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
            sign = "+" if ev.to_bpm >= ev.from_bpm else ""
            detail = (f"{ev.from_bpm}→{ev.to_bpm} BPM（{sign}{ev.delta_bpm}）"
                      f" · {ev.duration_s:.0f}s · {ev.speed_bpm_per_min:.1f} BPM/分")
            draw_text(p, QRectF(r.x() + 180.0, y, r.width() - 192.0, _ROW_H), detail, 9.0,
                      rgb(224, 238, 252), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_footer(self, p: QPainter) -> None:
        snap = self._snap
        if self._status and time.monotonic() < self._status_until:
            msg, col = self._status, rgb(255, 188, 200)
        else:
            msg = (f"正常参考：升降/恢复 ≥{snap.normal_speed_bpm_per_min} BPM/分 · "
                   f"远低 <{snap.slow_bpm_per_min} → 伪人 · 幅度≥{snap.min_change_bpm} BPM")
            col = rgb(132, 156, 190)
        draw_text(p, QRectF(26.0, 586.0, MW - 52.0, 20.0), msg, 9.1, col,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(26.0, 604.0, MW - 52.0, 18.0),
                  "四路异常任一触发即判伪人 · 娱乐化测试非医学诊断 · 记录仅保存在本次运行内存中",
                  8.5, rgb(112, 136, 170), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        paint_neon_button(p, _START_RECT, "结束测试" if snap.active else "开始人类测试",
                          primary=True, hot=self._hover == "start", px=10.6)
        paint_neon_button(p, _RESET_RECT, "清空记录", hot=self._hover == "reset", px=10.0)
        paint_neon_button(p, _CLOSE_RECT, "关闭", hot=self._hover == "close", px=11.5)