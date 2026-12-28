"""独立「智能久坐提醒」窗口（功能 32）：今日累计久坐 + 当前连续 + 今日久坐段 + 近 7 天趋势。

口径：与键盘 / 鼠标实际操作挂钩 —— 键鼠持续有操作就算坐在电脑前，
连续无任何键鼠操作达到「起身判定」（默认 5 分钟）才算起身。
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog

from ...features.sedentary import SedentarySnapshot
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import draw_text, lin_grad, rgb, rounded_path
from .cyber_frame import clip_cyber_surface
from .cyber_frame import (
    build_cyber_backdrop, paint_cyber_frame, paint_neon_button, paint_toggle_switch,
)
from .feature_aux import FeatureAuxWindows
from .holo_paint import (
    draw_book_button, draw_holo_title, draw_round_close_button, draw_section_title,
    draw_settings_button,
)

MW, MH = 620.0, 812.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_FAM_EN = ["Bahnschrift", "Segoe UI", "Microsoft YaHei UI"]

# 顶栏右上角：齿轮设置 + 书本说明 + 关闭窗口
_TOP_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_BOOK_RECT = QRectF(MW - 86.0, 16.0, 28.0, 28.0)
_SETTINGS_RECT = QRectF(MW - 122.0, 16.0, 28.0, 28.0)

_HERO_RECT = QRectF(26.0, 56.0, MW - 52.0, 150.0)
_METRIC_Y, _METRIC_H = 216.0, 88.0
_SESSIONS_CARD = QRectF(26.0, 332.0, MW - 52.0, 160.0)
_SESSION_HEADER_H = 30.0
_SESSION_ROW_H = 40.0
_SESSION_MAX_ROWS = 3
_SESSION_SECTION_Y = 310.0
_TREND_SECTION_Y = 496.0
_TREND_CARD = QRectF(26.0, 518.0, MW - 52.0, 152.0)

_ENABLE_RECT = QRectF(28.0, 693.0, 42.0, 22.0)
_THRESH_LABEL = QRectF(152.0, 693.0, 76.0, 24.0)
_THRESH_MINUS = QRectF(232.0, 692.0, 24.0, 24.0)
_THRESH_VALUE = QRectF(258.0, 692.0, 68.0, 24.0)
_THRESH_PLUS = QRectF(328.0, 692.0, 24.0, 24.0)
_SNOOZE_RECT = QRectF(362.0, 691.0, 94.0, 30.0)
_IGNORE_RECT = QRectF(462.0, 691.0, 80.0, 30.0)
_CLOSE_RECT = QRectF(MW - 114.0, MH - 48.0, 86.0, 32.0)

_CYAN = rgb(56, 232, 255)
_WARM = rgb(255, 186, 96)
_ALERT = rgb(255, 96, 118)
_MINT = rgb(56, 232, 160)
_MUTED = rgb(128, 152, 190)
_VIOLET = rgb(168, 120, 255)


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def top_close_rect() -> QRectF:
    return QRectF(_TOP_CLOSE_RECT)


def settings_rect() -> QRectF:
    return QRectF(_SETTINGS_RECT)


def book_rect() -> QRectF:
    return QRectF(_BOOK_RECT)


def enable_rect() -> QRectF:
    return QRectF(_ENABLE_RECT)


def thresh_minus_rect() -> QRectF:
    return QRectF(_THRESH_MINUS)


def thresh_plus_rect() -> QRectF:
    return QRectF(_THRESH_PLUS)


def snooze_rect() -> QRectF:
    return QRectF(_SNOOZE_RECT)


def ignore_rect() -> QRectF:
    return QRectF(_IGNORE_RECT)


def metric_rect(i: int) -> QRectF:
    gap = 10.0
    w = (MW - 52.0 - gap * 3) / 4.0
    return QRectF(26.0 + i * (w + gap), _METRIC_Y, w, _METRIC_H)


def sessions_card_rect() -> QRectF:
    return QRectF(_SESSIONS_CARD)


def trend_card_rect() -> QRectF:
    return QRectF(_TREND_CARD)


def _line_color(tk, base_alpha: int) -> QColor:
    """内部分隔线 / 环形轨道 / 细条轨道：取统一边框色相，Alpha 随背景不透明度联动。"""
    col = QColor(tk.border_strong)
    col.setAlpha(max(1, min(255, int(tk.alpha_for(base_alpha)))))
    return col


def _soft_color(color, tk, base_alpha: int) -> QColor:
    """保留功能语义色相，仅把 Alpha 映射到当前背景不透明度（默认玻璃 90% 时与旧值一致）。"""
    col = QColor(color)
    col.setAlpha(max(1, min(255, int(tk.alpha_for(base_alpha)))))
    return col


# ----------------------------------------------------------------------
# 格式化小工具
# ----------------------------------------------------------------------
def _fmt_clock(seconds: float) -> str:
    s = max(0, int(seconds or 0))
    if s >= 3600:
        return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}"
    return f"{s // 60:02d}:{s % 60:02d}"


def _fmt_hm(seconds: float) -> str:
    """中文时长：不足 1 小时按分钟，否则 X 小时 Y 分。"""
    m = int(max(0.0, float(seconds or 0.0)) // 60)
    if m < 60:
        return f"{m} 分钟"
    return f"{m // 60} 小时 {m % 60:02d} 分"


def _fmt_hm_short(seconds: float) -> str:
    """紧凑时长：45m / 1h05 / 2h30。"""
    m = int(max(0.0, float(seconds or 0.0)) // 60)
    if m < 60:
        return f"{m}m"
    return f"{m // 60}h{m % 60:02d}"


def _fmt_time(ts: float) -> str:
    try:
        return time.strftime("%H:%M", time.localtime(float(ts)))
    except Exception:
        return "--:--"


def _weekday_label(day: str, is_today: bool) -> str:
    if is_today:
        return "今天"
    try:
        d = time.strptime(day, "%Y-%m-%d")
        return "周" + "一二三四五六日"[d.tm_wday]
    except Exception:
        return ""


class SedentaryDialog(QDialog):
    """智能久坐提醒专属窗口（单实例由 SparkWindow 持有）。"""

    def __init__(self, parent=None, *, runtime=None, store=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.store = store
        self._snap = SedentarySnapshot()
        self._enabled = self._read_enabled()
        self._aux = FeatureAuxWindows(self)
        self._hover = ""
        self._drag = False
        self._drag_off = QPointF()
        self._scroll_offset = 0
        self._scroll_pinned = True      # 默认贴底显示最近几段（含进行中那段）
        self._status = ""
        self._status_until = 0.0

        self.setWindowTitle("智能久坐提醒")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_cyber_backdrop(MW, MH)
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(800)
        self._timer.timeout.connect(self._tick)
        self._refresh()

    # ------------------------------------------------------------------
    # 数据
    # ------------------------------------------------------------------
    def _read_enabled(self) -> bool:
        try:
            if self.store is not None:
                return bool(self.store.enabled(32))
        except Exception:
            pass
        return bool(self._snap.enabled)

    def _threshold_min(self) -> int:
        if self.store is not None:
            try:
                return int(self.store.param(32, "minutes") or 45)
            except Exception:
                pass
        return int(round(float(self._snap.threshold_min or 45)))

    def _snooze_min(self) -> int:
        if self.store is not None:
            try:
                return int(self.store.param(32, "snooze_min") or 10)
            except Exception:
                pass
        return int(self._snap.snooze_min or 10)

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
                getter = getattr(self.runtime, "sedentary_snapshot", None)
                if callable(getter):
                    snap = getter()
                    if isinstance(snap, SedentarySnapshot):
                        self._snap = snap
            except Exception:
                pass
        self._enabled = self._read_enabled()
        total = len(self._snap.sessions)
        max_off = max(0, total - _SESSION_MAX_ROWS)
        self._scroll_offset = max(0, min(self._scroll_offset, max_off))
        self.update()

    # ------------------------------------------------------------------
    # 命中 / 动作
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
        if _ENABLE_RECT.adjusted(-3, -4, 3, 4).contains(pos):
            return "enable"
        if _THRESH_MINUS.adjusted(-3, -4, 3, 4).contains(pos):
            return "thresh-"
        if _THRESH_PLUS.adjusted(-3, -4, 3, 4).contains(pos):
            return "thresh+"
        if _SNOOZE_RECT.contains(pos):
            return "snooze"
        if _IGNORE_RECT.contains(pos):
            return "ignore"
        return ""

    def _in_top_controls(self, pos: QPointF) -> bool:
        return (_TOP_CLOSE_RECT.contains(pos) or _SETTINGS_RECT.contains(pos)
                or _BOOK_RECT.contains(pos))

    def _open_settings_window(self) -> None:
        if self.store is None:
            self._set_status("运行时未接入")
            return
        self._aux.open_settings(32, self.store, self.runtime,
                                on_saved=self._on_settings_saved, show_action=False)

    def _open_info_window(self) -> None:
        self._aux.open_info(32)

    def _on_settings_saved(self, fid: int) -> None:
        self._enabled = self._read_enabled()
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
        if action == "enable":
            new_val = not self._enabled
            if self.runtime is not None and hasattr(self.runtime, "set_sedentary_enabled"):
                self.runtime.set_sedentary_enabled(new_val)
            elif self.store is not None:
                self.store.set_enabled(32, new_val)
            self._enabled = new_val
            self._set_status("久坐提醒已启用" if new_val else "久坐提醒已关闭")
            self._refresh()
            return
        if action in ("thresh-", "thresh+"):
            cur = self._threshold_min()
            new_val = max(15, min(180, cur + (5 if action == "thresh+" else -5)))
            if new_val != cur:
                if self.store is not None:
                    try:
                        self.store.set_param(32, "minutes", new_val)
                    except Exception:
                        pass
                self._set_status(f"连续提醒阈值：{new_val} 分钟")
                if self.runtime is not None:
                    try:
                        refresh = getattr(self.runtime, "set_sedentary_enabled", None)
                        if callable(refresh):
                            refresh(self._enabled)
                    except Exception:
                        pass
                self._refresh()
            return
        if action == "snooze":
            if self.runtime is not None:
                self.runtime.snooze_sedentary()
                self._set_status(f"已延迟 {self._snooze_min()} 分钟提醒")
            self._refresh()
            return
        if action == "ignore":
            if self.runtime is not None:
                self.runtime.ignore_sedentary_today()
                self._set_status("今日不再提醒久坐")
            self._refresh()

    # ------------------------------------------------------------------
    # 事件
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

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta and _SESSIONS_CARD.contains(event.position()):
            items = self._visible_sessions_total()
            max_off = max(0, items - _SESSION_MAX_ROWS)
            if max_off > 0:
                steps = -1 if delta > 0 else 1
                if self._scroll_pinned:
                    self._scroll_offset = max_off
                self._scroll_pinned = False
                self._scroll_offset = max(0, min(max_off, self._scroll_offset + steps))
                if self._scroll_offset >= max_off:
                    self._scroll_pinned = True
                self.update()
                event.accept()
                return
        super().wheelEvent(event)

    def _visible_sessions_total(self) -> int:
        return len(self._snap.sessions)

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
    # 绘制
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        clip_cyber_surface(p, MW, MH)
        p.drawPixmap(0, 0, self._bg)
        paint_cyber_frame(p, MW, MH)

        draw_holo_title(p, "智能久坐提醒", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(286, 19, _SETTINGS_RECT.left() - 8.0 - 286.0, 16),
                  "SEDENTARY // SMART REMIND", 9.5,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hover == "settings",
                             active=self._aux.settings_open)
        draw_book_button(p, _BOOK_RECT, hot=self._hover == "book",
                         active=self._aux.info_open)
        draw_round_close_button(p, _TOP_CLOSE_RECT, hot=self._hover == "top_close")

        self._paint_hero(p)
        for i in range(4):
            self._paint_metric(p, i)
        draw_section_title(p, "今日久坐段", 26.0, _SESSION_SECTION_Y, 0.0, 0)
        self._paint_sessions(p)
        draw_section_title(p, "近 7 天久坐趋势", 26.0, _TREND_SECTION_Y, 0.0, 0)
        self._paint_trend(p)
        self._paint_footer(p)
        p.end()

    # ---- 颜色 / 状态 -------------------------------------------------
    def _accent(self):
        snap = self._snap
        if not self._enabled:
            return rgb(120, 140, 165)
        if not snap.sitting:
            return _MINT
        if snap.current_seconds >= max(60.0, float(self._threshold_min()) * 60.0):
            return _ALERT
        return _WARM

    def _state_label(self) -> str:
        snap = self._snap
        if not self._enabled:
            return "已关闭"
        if snap.ignored:
            return "今日已忽略"
        if snap.sitting:
            return "久坐中"
        return "已起身活动" if snap.total_seconds > 0 else "等待键鼠操作"

    # ---- Hero --------------------------------------------------------
    def _paint_hero(self, p: QPainter) -> None:
        r = _HERO_RECT
        snap = self._snap
        acc = self._accent()
        tk = current_tokens()
        # 主状态面板：统一 panel 底板（移除深蓝高不透明度填充与状态色→紫渐变霓虹切角外框）
        draw_aux_panel(p, r, role="panel", tokens=tk)

        # 左侧状态光条（保留状态语义色，Alpha 随背景不透明度联动）
        bar = QRectF(r.x() + 18.0, r.y() + 22.0, 4.0, 58.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(lin_grad(bar, [(0.0, _soft_color(acc, tk, 240)),
                                         (1.0, _soft_color(acc, tk, 70))], 90.0)))
        p.drawRoundedRect(bar, 2.0, 2.0)
        p.restore()

        # 顶部小标
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 10.0, 300.0, 16.0),
                  "TODAY // 今日累计久坐（按键鼠实际操作估算）", 8.8, rgb(140, 176, 214),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)

        # 今日已坐大数字
        if not self._enabled:
            big = "未在统计"
        elif snap.total_seconds < 60.0 and snap.sitting:
            big = "< 1 分钟"
        else:
            big = _fmt_hm(snap.total_seconds)
        draw_text(p, QRectF(r.x() + 32.0, r.y() + 27.0, 300.0, 46.0), big, 30.0,
                  rgb(242, 252, 255) if self._enabled else rgb(170, 186, 208),
                  bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # 状态徽标
        badge = QRectF(r.x() + 34.0, r.y() + 82.0, 86.0, 22.0)
        bp = rounded_path(badge, 11.0)
        p.save()
        p.setPen(QPen(_soft_color(acc, tk, 170), 1.0))
        p.setBrush(_soft_color(acc, tk, 36))
        p.drawPath(bp)
        p.restore()
        draw_text(p, badge, self._state_label(), 9.0, acc, bold=True, families=_FAM,
                  align=Qt.AlignCenter)

        snap_line = self._hero_detail_line()
        draw_text(p, QRectF(r.x() + 128.0, r.y() + 82.0, 230.0, 22.0), snap_line, 9.0,
                  rgb(196, 222, 246), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # 口径说明 / 最近操作
        if not self._enabled:
            tip = "打开下方开关后开始统计；键鼠持续有操作即计为久坐，连续 5 分钟无操作算起身"
        elif snap.available:
            idle = max(0.0, float(snap.idle_seconds or 0.0))
            if idle < 60.0:
                last_txt = f"最后一次键鼠操作：{int(idle)} 秒前"
            else:
                last_txt = f"最后一次键鼠操作：{int(idle // 60)} 分钟前"
            tip = f"{last_txt} · 连续 {int(snap.break_seconds // 60)} 分钟无键鼠操作判定起身"
        else:
            tip = "未读取到键鼠空闲数据 · 仅 Windows 桌面会统计"
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 114.0, r.width() - 56.0, 20.0), tip, 8.8,
                  rgb(126, 156, 194), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # 右侧环形：当前连续 / 阈值
        cx, cy = r.right() - 82.0, r.y() + 70.0
        radius = 44.0
        threshold_s = max(60.0, float(self._threshold_min()) * 60.0)
        cur = float(snap.current_seconds or 0.0)
        frac = min(1.0, cur / threshold_s) if self._enabled else 0.0
        if self._enabled and snap.sitting:
            ring_col = acc
        elif self._enabled and snap.total_seconds > 0:
            ring_col = _MINT
        else:
            ring_col = rgb(90, 118, 156)
        self._draw_ring(p, cx, cy, radius, frac, ring_col, thickness=7.0,
                        track=_line_color(tk, 96))
        draw_text(p, QRectF(cx - 42.0, cy - 34.0, 84.0, 13.0), "当前连续", 7.8,
                  rgb(150, 190, 226), families=_FAM, align=Qt.AlignCenter)
        draw_text(p, QRectF(cx - 42.0, cy - 21.0, 84.0, 23.0),
                  _fmt_clock(cur) if self._enabled else "--:--", 15.0,
                  rgb(242, 252, 255) if self._enabled else rgb(150, 168, 192),
                  bold=True, families=_FAM_EN, align=Qt.AlignCenter)
        if not self._enabled:
            sub = "已关闭"
        elif cur >= threshold_s:
            over = cur - threshold_s
            sub = f"已超 {_fmt_clock(over)}" if over >= 1.0 else "到点该起身了"
        else:
            sub = f"还差 {_fmt_clock(threshold_s - cur)}"
        draw_text(p, QRectF(cx - 44.0, cy + 5.0, 88.0, 14.0), sub, 7.8,
                  ring_col if self._enabled else rgb(126, 148, 178), families=_FAM,
                  align=Qt.AlignCenter)
        draw_text(p, QRectF(cx - 44.0, cy + 20.0, 88.0, 13.0),
                  f"目标 {self._threshold_min()} 分钟", 7.4, rgb(120, 148, 186),
                  families=_FAM, align=Qt.AlignCenter)

    def _hero_detail_line(self) -> str:
        snap = self._snap
        if not self._enabled:
            return "久坐提醒已关闭"
        if snap.ignored:
            return "今日不再提醒 · 明天恢复"
        if snap.sitting:
            return f"连续使用中 · 已坐 {_fmt_clock(snap.current_seconds)}"
        if snap.total_seconds > 0:
            return f"距上次起身 {self._since_break_text()}"
        return "键鼠一有操作就开始计时"

    def _since_break_text(self) -> str:
        """上次久坐段结束（最后一次键鼠操作）距现在多久。"""
        snap = self._snap
        if not snap.sessions:
            return "—"
        last = snap.sessions[-1]
        end = float(last.get("end") or 0.0)
        if end <= 0.0:
            return "—"
        idle = max(0.0, float(snap.idle_seconds or 0.0))
        return f"{int(idle // 60)} 分钟" if idle >= 60.0 else f"{int(idle)} 秒"

    @staticmethod
    def _draw_ring(p: QPainter, cx: float, cy: float, radius: float, frac: float,
                   color, thickness: float = 7.0, *, track=None) -> None:
        rect = QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0)
        p.save()
        p.setBrush(Qt.NoBrush)
        # 环形轨道默认沿用旧中性色；调用方传入 Token 轨道色时随主题联动
        p.setPen(QPen(track if track is not None else rgb(66, 96, 146, 96), thickness))
        p.drawEllipse(rect)
        if frac > 0.0:
            pen = QPen(color, thickness)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, int(-360 * 16 * min(1.0, frac)))
        p.restore()

    # ---- 指标卡 ------------------------------------------------------
    def _paint_metric(self, p: QPainter, i: int) -> None:
        r = metric_rect(i)
        tk = current_tokens()
        # 指标卡：统一 card 底板；关闭时走统一 disabled 态（与 ActivityDetectDialog 指标卡一致）
        draw_aux_panel(p, r, role="card", disabled=not self._enabled, tokens=tk)
        snap = self._snap
        titles = ("当前连续", "今日最长", "起身次数", "提醒次数")
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 8.0, r.width() - 20.0, 16.0), titles[i], 9.0,
                  rgb(142, 174, 210), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        if not self._enabled:
            val, sub = "—", "已关闭"
        elif i == 0:
            val = _fmt_clock(snap.current_seconds)
            sub = "正在久坐" if snap.sitting else "当前未在使用"
        elif i == 1:
            val = _fmt_hm_short(snap.longest_seconds)
            sub = "今日单段最长"
        elif i == 2:
            val = f"{int(snap.breaks_count)} 次"
            sub = "今天已起身"
        else:
            val = f"{int(snap.alerts)} 次"
            sub = f"延迟 {self._snooze_min()} 分钟"
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 27.0, r.width() - 20.0, 30.0), val, 16.0,
                  rgb(238, 250, 255) if self._enabled else rgb(140, 160, 190), bold=True,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 61.0, r.width() - 20.0, 16.0), sub, 8.2,
                  rgb(126, 152, 188), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter,
                  elide=True)

    # ---- 今日久坐段 --------------------------------------------------
    def _paint_sessions(self, p: QPainter) -> None:
        r = _SESSIONS_CARD
        tk = current_tokens()
        # 今日久坐段：统一 panel 分区底板（移除深蓝高不透明度填充与独立霓虹边框）
        draw_aux_panel(p, r, role="panel", tokens=tk)

        snap = self._snap
        sessions = list(snap.sessions)
        draw_text(p, QRectF(r.x() + 16.0, r.y() + 6.0, 200.0, 18.0),
                  f"今日共 {len(sessions)} 段", 10.2, rgb(166, 232, 255), bold=True,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        summary = f"累计 {_fmt_hm(snap.total_seconds)} · 最长 {_fmt_hm(snap.longest_seconds)}"
        if len(sessions) > _SESSION_MAX_ROWS:
            summary += " · 滚轮翻看"
        draw_text(p, QRectF(r.x() + 176.0, r.y() + 6.0, r.width() - 192.0, 18.0), summary, 8.8,
                  rgb(140, 172, 208), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter,
                  elide=True)
        p.save()
        p.setPen(QPen(_line_color(tk, 46), 0.8))
        p.drawLine(QPointF(r.x() + 12.0, r.y() + _SESSION_HEADER_H - 2.0),
                   QPointF(r.right() - 12.0, r.y() + _SESSION_HEADER_H - 2.0))
        p.restore()

        if not sessions:
            tip = ("今天还没有久坐记录" if self._enabled
                   else "久坐提醒已关闭 · 打开开关后开始统计")
            draw_text(p, QRectF(r.x() + 16.0, r.y() + _SESSION_HEADER_H + 30.0,
                                r.width() - 32.0, 30.0),
                      tip + " · 键鼠持续有操作即开始计时，连续 5 分钟无操作算起身",
                      9.2, rgb(128, 152, 186), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            return
        # 按时间顺序展示最近 3 段（默认贴底显示含进行中的那段；滚轮可回看更早的段）
        max_off = max(0, len(sessions) - _SESSION_MAX_ROWS)
        start = max_off if self._scroll_pinned else max(0, min(self._scroll_offset, max_off))
        visible = sessions[start:start + _SESSION_MAX_ROWS]
        longest = max(float(s.get("seconds") or 0.0) for s in sessions) or 1.0
        y0 = r.y() + _SESSION_HEADER_H + 2.0
        for i, s in enumerate(visible):
            row = QRectF(r.x() + 10.0, y0 + i * _SESSION_ROW_H, r.width() - 20.0, _SESSION_ROW_H - 4.0)
            current = bool(s.get("current"))
            col = _WARM if current else rgb(120, 190, 236)
            # 行底：普通行为 muted 次级底板；进行中行使用统一 selected 态（warning 暖色语义强调）
            if current:
                draw_aux_panel(p, row, role="muted", selected=True, accent="warning", tokens=tk)
            else:
                draw_aux_panel(p, row, role="muted", tokens=tk)
            # 左侧色条
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(_soft_color(col, tk, 220))
            p.drawRoundedRect(QRectF(row.x() + 1.0, row.y() + 6.0, 3.0, row.height() - 12.0), 1.5, 1.5)
            p.restore()
            start_ts = float(s.get("start") or 0.0)
            end_ts = float(s.get("end") or 0.0)
            span_txt = f"{_fmt_time(start_ts)} → {'进行中' if current else _fmt_time(end_ts)}"
            draw_text(p, QRectF(row.x() + 14.0, row.y() + 2.0, 150.0, 18.0), span_txt, 10.6,
                      rgb(236, 248, 255), bold=True, families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            draw_text(p, QRectF(row.x() + 14.0, row.y() + 19.0, 200.0, 14.0),
                      f"开始于 {_fmt_time(start_ts)}", 8.0, rgb(126, 152, 188),
                      families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
            dur = float(s.get("seconds") or 0.0)
            draw_text(p, QRectF(row.right() - 190.0, row.y(), 120.0, row.height()),
                      _fmt_hm(dur), 11.2, rgb(242, 252, 255), bold=True, families=_FAM,
                      align=Qt.AlignRight | Qt.AlignVCenter)
            # 状态徽标
            tag = QRectF(row.right() - 62.0, row.y() + (row.height() - 18.0) / 2.0, 54.0, 18.0)
            p.save()
            p.setPen(QPen(_soft_color(col, tk, 160), 0.9))
            p.setBrush(_soft_color(col, tk, 36))
            p.drawPath(rounded_path(tag, 9.0))
            p.restore()
            draw_text(p, tag, "进行中" if current else "已起身", 8.2, col, bold=True,
                      families=_FAM, align=Qt.AlignCenter)
            # 相对最长段的比例细条
            frac = max(0.04, min(1.0, dur / longest))
            bar = QRectF(row.x() + 14.0, row.bottom() - 6.0, row.width() - 28.0, 2.0)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(_line_color(tk, 70))
            p.drawRoundedRect(bar, 1.0, 1.0)
            p.setBrush(_soft_color(col, tk, 200))
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(2.0, bar.width() * frac), 2.0), 1.0, 1.0)
            p.restore()

    # ---- 近 7 天趋势 --------------------------------------------------
    def _paint_trend(self, p: QPainter) -> None:
        r = _TREND_CARD
        tk = current_tokens()
        # 近 7 天趋势分区：统一 panel 外框 + 内部绘图 plot 使用 canvas 画布角色
        draw_aux_panel(p, r, role="panel", tokens=tk)

        hist = list(self._snap.history) or []
        total = sum(float(h.get("total_seconds") or 0.0) for h in hist)
        days_with = sum(1 for h in hist if float(h.get("total_seconds") or 0.0) >= 60.0)
        draw_text(p, QRectF(r.x() + 16.0, r.y() + 6.0, 200.0, 18.0), "每日久坐时长", 10.2,
                  rgb(166, 232, 255), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        if hist:
            avg = total / max(1, len(hist))
            draw_text(p, QRectF(r.x() + 150.0, r.y() + 6.0, r.width() - 166.0, 18.0),
                      f"7 天合计 {_fmt_hm_short(total)} · 日均 {_fmt_hm_short(avg)} · 有记录 {days_with} 天",
                      8.8, rgb(140, 172, 208), families=_FAM,
                      align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

        plot = QRectF(r.x() + 18.0, r.y() + 32.0, r.width() - 36.0, r.height() - 56.0)
        draw_aux_panel(p, plot, role="canvas", tokens=tk)

        if not hist:
            draw_text(p, QRectF(r.x() + 16.0, r.y() + 50.0, r.width() - 32.0, 40.0),
                      "完成一天久坐统计后，这里会显示近 7 天趋势", 9.4, rgb(128, 152, 186),
                      families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
            return

        # 基线
        p.save()
        p.setPen(QPen(_line_color(tk, 60), 0.9))
        p.drawLine(QPointF(plot.x(), plot.bottom()), QPointF(plot.right(), plot.bottom()))
        p.restore()
        max_val = max([float(h.get("total_seconds") or 0.0) for h in hist] + [1.0])
        scale_max = max(max_val * 1.15, 30.0 * 60.0)
        n = len(hist)
        col_w = plot.width() / n
        bar_w = min(44.0, col_w * 0.52)
        for i, h in enumerate(hist):
            cx = plot.x() + (i + 0.5) * col_w
            val = max(0.0, float(h.get("total_seconds") or 0.0))
            bh = 0.0 if val <= 0.0 else max(4.0, plot.height() * val / scale_max)
            is_today = bool(h.get("is_today"))
            bar = QRectF(cx - bar_w / 2.0, plot.bottom() - bh, bar_w, bh)
            if bh > 0.0:
                p.save()
                p.setPen(Qt.NoPen)
                if is_today:
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(_soft_color(rgb(56, 232, 255), tk, 40), 4.0))
                    p.drawPath(rounded_path(bar.adjusted(-1, -1, 1, 0), 5.0))
                    p.setPen(Qt.NoPen)
                stops = ([(0.0, rgb(56, 232, 255)), (1.0, rgb(120, 160, 255))] if is_today
                         else [(0.0, _soft_color(rgb(120, 170, 235), tk, 220)),
                               (1.0, _soft_color(rgb(96, 120, 210), tk, 170))])
                p.setBrush(QBrush(lin_grad(bar, stops, 90.0)))
                p.drawPath(rounded_path(bar, 4.0))
                p.restore()
                # 顶部数值
                draw_text(p, QRectF(cx - 40.0, bar.y() - 17.0, 80.0, 14.0), _fmt_hm_short(val),
                          8.0, rgb(226, 246, 255) if is_today else rgb(168, 196, 228),
                          bold=is_today, families=_FAM_EN, align=Qt.AlignCenter)
            # x 轴标签
            label = _weekday_label(str(h.get("day") or ""), is_today)
            draw_text(p, QRectF(cx - 30.0, plot.bottom() + 6.0, 60.0, 14.0), label, 8.4,
                      _CYAN if is_today else rgb(126, 152, 186), bold=is_today, families=_FAM,
                      align=Qt.AlignCenter)

    # ---- 底部控件 ----------------------------------------------------
    def _paint_footer(self, p: QPainter) -> None:
        # 启用开关
        draw_text(p, QRectF(76.0, 693.0, 80.0, 24.0), "启用久坐提醒", 9.6, rgb(205, 226, 252),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        paint_toggle_switch(p, _ENABLE_RECT, self._enabled, hot=self._hover == "enable")

        # 连续提醒阈值 − / +  (只显示一行，单位分钟)
        draw_text(p, _THRESH_LABEL, "连续提醒", 9.6, rgb(176, 204, 236), families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter)
        paint_neon_button(p, _THRESH_MINUS, "−", hot=self._hover == "thresh-", px=12.0)
        draw_text(p, _THRESH_VALUE, f"{self._threshold_min()} 分钟", 9.6, rgb(236, 246, 255),
                  bold=True, families=_FAM, align=Qt.AlignCenter)
        paint_neon_button(p, _THRESH_PLUS, "＋", hot=self._hover == "thresh+", px=12.0)

        # 延迟 / 忽略
        paint_neon_button(p, _SNOOZE_RECT, "延迟10分钟", hot=self._hover == "snooze", px=9.4)
        paint_neon_button(p, _IGNORE_RECT, "今日忽略", hot=self._hover == "ignore", px=9.4)

        # 状态提示
        if self._status and time.monotonic() < self._status_until:
            draw_text(p, QRectF(28.0, 730.0, 520.0, 20.0), self._status, 9.4,
                      rgb(162, 244, 255), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter,
                      elide=True)
        elif self._snap.snooze_until > 0.0:
            left = max(0.0, self._snap.snooze_until - time.time())
            if left > 0:
                draw_text(p, QRectF(28.0, 730.0, 520.0, 20.0),
                          f"已延迟提醒 · 约 {int(left // 60)} 分钟后恢复", 9.0,
                          rgb(150, 184, 220), families=_FAM,
                          align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # 关闭按钮
        paint_neon_button(p, _CLOSE_RECT, "关闭", hot=self._hover == "close", px=10.5)