"""独立「动态识别」窗口：实时显示当前在玩游戏 / 工作中 / 未操作，以及游戏名、应用、输入活跃度与时间线。"""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog

from ...features.activity_detect import (
    ROLLOVER_CHOICES,
    STATE_EMPTY,
    STATE_GAME,
    STATE_IDLE,
    STATE_OTHER,
    STATE_PAUSED,
    STATE_WORK,
    ActivitySnapshot,
    fmt_duration_short,
    normalize_rollover_value,
    rollover_label,
)
from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import draw_text, lin_grad, rgb
from .cyber_frame import clip_cyber_surface
from .cyber_frame import (
    build_cyber_backdrop, paint_cyber_frame, paint_neon_button, paint_toggle_switch,
)
from .feature_aux import FeatureAuxWindows
from .holo_paint import (
    draw_book_button, draw_holo_title, draw_round_close_button, draw_section_title,
    draw_settings_button,
)

MW, MH = 620.0, 826.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]
_CLOSE_RECT = QRectF(MW - 114.0, MH - 48.0, 86.0, 32.0)
# 顶栏右上角：齿轮设置 + 书本说明 + 关闭窗口
_TOP_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_BOOK_RECT = QRectF(MW - 86.0, 16.0, 28.0, 28.0)
_SETTINGS_RECT = QRectF(MW - 122.0, 16.0, 28.0, 28.0)
_ENABLE_RECT = QRectF(28.0, 779.0, 42.0, 22.0)
_IDLE_MINUS = QRectF(236.0, 778.0, 24.0, 24.0)
_IDLE_VALUE = QRectF(262.0, 778.0, 58.0, 24.0)
_IDLE_PLUS = QRectF(322.0, 778.0, 24.0, 24.0)
_CLEAR_RECT = QRectF(360.0, 776.0, 86.0, 30.0)
_HERO_RECT = QRectF(26.0, 56.0, MW - 52.0, 146.0)
_METRIC_Y, _METRIC_H = 212.0, 88.0
_TIMELINE_CARD = QRectF(26.0, 330.0, MW - 52.0, 206.0)
_ROW_H = 35.0
_MAX_ROWS = 4
_HEADER_H = 54.0
_ROLLOVER_MINUS = QRectF(_TIMELINE_CARD.right() - 130.0, _TIMELINE_CARD.y() + 27.0, 22.0, 22.0)
_ROLLOVER_VALUE = QRectF(_ROLLOVER_MINUS.right() + 2.0, _TIMELINE_CARD.y() + 27.0, 66.0, 22.0)
_ROLLOVER_PLUS = QRectF(_ROLLOVER_VALUE.right() + 2.0, _TIMELINE_CARD.y() + 27.0, 22.0, 22.0)
_ROLLOVER_LABEL = QRectF(_ROLLOVER_MINUS.left() - 74.0, _TIMELINE_CARD.y() + 27.0, 68.0, 22.0)
# 蓝牙连接会话卡片（时间线下方，窗口整体加高）
_SESSION_SECTION_Y = 544.0
_SESSION_CARD = QRectF(26.0, 562.0, MW - 52.0, 150.0)
_SESSION_HEADER_H = 30.0
_SESSION_ROW_H = 38.0
_SESSION_MAX_ROWS = 3

_STATE_COLOR = {
    STATE_GAME: rgb(244, 114, 182),
    STATE_WORK: rgb(56, 232, 255),
    STATE_IDLE: rgb(148, 163, 184),
    STATE_OTHER: rgb(125, 211, 160),
    STATE_PAUSED: rgb(120, 140, 165),
    STATE_EMPTY: rgb(124, 144, 178),
}


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def settings_rect() -> QRectF:
    return QRectF(_SETTINGS_RECT)


def book_rect() -> QRectF:
    return QRectF(_BOOK_RECT)


def top_close_rect() -> QRectF:
    return QRectF(_TOP_CLOSE_RECT)


def enable_rect() -> QRectF:
    return QRectF(_ENABLE_RECT)


def idle_minus_rect() -> QRectF:
    return QRectF(_IDLE_MINUS)


def idle_plus_rect() -> QRectF:
    return QRectF(_IDLE_PLUS)


def clear_rect() -> QRectF:
    return QRectF(_CLEAR_RECT)


def metric_rect(i: int) -> QRectF:
    gap = 8.0
    w = (MW - 52.0 - gap * 4) / 5.0
    return QRectF(26.0 + i * (w + gap), _METRIC_Y, w, _METRIC_H)


def timeline_rect() -> QRectF:
    return QRectF(_TIMELINE_CARD)


def session_card_rect() -> QRectF:
    return QRectF(_SESSION_CARD)


def rollover_minus_rect() -> QRectF:
    return QRectF(_ROLLOVER_MINUS)


def rollover_plus_rect() -> QRectF:
    return QRectF(_ROLLOVER_PLUS)


def _line_color(tk, base_alpha: int) -> QColor:
    """内部分隔线 / 滚动条轨道颜色：取统一边框色相，Alpha 随背景不透明度联动。"""
    col = QColor(tk.border_strong)
    col.setAlpha(max(1, min(255, int(tk.alpha_for(base_alpha)))))
    return col


def _accent_soft(tk, base_alpha: int) -> QColor:
    """强调色（滚动条滑块）在半透明底板上使用的柔化 Alpha。"""
    col = QColor(tk.accent)
    col.setAlpha(max(1, min(255, int(tk.alpha_for(base_alpha)))))
    return col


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


class ActivityDetectDialog(QDialog):
    """独立窗口：支持拖拽、启用开关、空闲阈值调整、清空记录；关闭后由父面板清理引用。"""

    def __init__(self, parent=None, *, runtime=None, store=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.store = store
        self._hover = ""
        self._drag = False
        self._drag_off = QPointF()
        self._status = ""
        self._status_until = 0.0
        self._snap = ActivitySnapshot()
        self._enabled = self._read_enabled()
        self._scroll_offset = 0
        self._scroll_follow = True
        self._sessions: list[dict] = []
        self._session_offset = 0
        self._session_follow = True
        self._aux = FeatureAuxWindows(self)

        self.setWindowTitle("动态识别")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_cyber_backdrop(MW, MH)
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._tick)
        self._refresh(force=True)

    # ------------------------------------------------------------------
    def _read_enabled(self) -> bool:
        try:
            if self.store is not None:
                return bool(self.store.enabled(36))
        except Exception:
            pass
        return not bool(getattr(self._snap, "paused", False))

    def _idle_threshold(self) -> int:
        if self.store is not None:
            try:
                return int(self.store.param(36, "idle_s"))
            except Exception:
                pass
        return int(self._snap.idle_threshold or 60)

    def _sample_ms(self) -> int:
        if self.store is not None:
            try:
                return int(self.store.param(36, "sample_ms"))
            except Exception:
                pass
        return 400

    def _rollover_value(self) -> str:
        if self.store is not None:
            try:
                val = normalize_rollover_value(self.store.param(36, "rollover_time"))
                if val in ROLLOVER_CHOICES:
                    return val
            except Exception:
                pass
        return rollover_label(getattr(self._snap, "rollover_min", 0))

    def _set_status(self, text: str) -> None:
        self._status = text
        self._status_until = time.monotonic() + 4.0
        self.update()

    def _tick(self) -> None:
        if self.isVisible():
            self._refresh(force=False)

    def _refresh(self, *, force: bool = False) -> None:
        # 只读 runtime 缓存的最近快照：系统探针只在后台采样线程里跑，
        # 界面线程（每 400ms 刷新）绝不直接读前台窗口/键鼠，避免目标游戏
        # 无响应时把整个程序拖成“未响应”。
        if self.runtime is not None:
            try:
                getter = getattr(self.runtime, "activity_view", None)
                if callable(getter):
                    snap = getter()
                elif hasattr(self.runtime, "activity_snapshot"):
                    snap = self.runtime.activity_snapshot()
                else:
                    snap = self.runtime.snapshot().activity
                if isinstance(snap, ActivitySnapshot):
                    self._snap = snap
            except Exception:
                pass
        self._enabled = self._read_enabled() if self.store is not None else not self._snap.paused
        if self.runtime is not None:
            try:
                getter = getattr(self.runtime, "connect_sessions", None)
                if callable(getter):
                    self._sessions = list(getter() or [])
                else:
                    self._sessions = []
            except Exception:
                self._sessions = []
        entries = self._timeline_entries()
        max_off = max(0, len(entries) - _MAX_ROWS)
        if self._scroll_follow:
            self._scroll_offset = max_off
        else:
            self._scroll_offset = max(0, min(self._scroll_offset, max_off))
        self.update()

    def _scroll_timeline(self, steps: int) -> bool:
        entries = self._timeline_entries()
        max_off = max(0, len(entries) - _MAX_ROWS)
        if max_off <= 0:
            return False
        new_off = max(0, min(max_off, int(self._scroll_offset) + int(steps)))
        self._scroll_offset = new_off
        self._scroll_follow = new_off >= max_off
        self.update()
        return True

    def _scroll_sessions(self, steps: int) -> bool:
        max_off = max(0, len(self._sessions) - _SESSION_MAX_ROWS)
        if max_off <= 0:
            return False
        new_off = max(0, min(max_off, int(self._session_offset) + int(steps)))
        self._session_offset = new_off
        self._session_follow = new_off >= max_off
        self.update()
        return True

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta:
            steps = -1 if delta > 0 else 1
            pos = event.position()
            if _SESSION_CARD.contains(pos):
                if self._scroll_sessions(steps):
                    event.accept()
                    return
            elif self._scroll_timeline(steps):
                event.accept()
                return
        super().wheelEvent(event)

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
        if _IDLE_MINUS.adjusted(-3, -4, 3, 4).contains(pos):
            return "idle-"
        if _IDLE_PLUS.adjusted(-3, -4, 3, 4).contains(pos):
            return "idle+"
        if _CLEAR_RECT.contains(pos):
            return "clear"
        if _ROLLOVER_MINUS.adjusted(-2, -3, 2, 3).contains(pos):
            return "rollover-"
        if _ROLLOVER_PLUS.adjusted(-2, -3, 2, 3).contains(pos):
            return "rollover+"
        return ""

    def _in_top_controls(self, pos: QPointF) -> bool:
        return (_TOP_CLOSE_RECT.contains(pos) or _SETTINGS_RECT.contains(pos)
                or _BOOK_RECT.contains(pos))

    def _open_settings_window(self) -> None:
        if self.store is None:
            self._set_status("运行时未接入")
            return
        self._aux.open_settings(36, self.store, self.runtime,
                                on_saved=self._on_settings_saved, show_action=False)

    def _open_info_window(self) -> None:
        self._aux.open_info(36)

    def _on_settings_saved(self, fid: int) -> None:
        enabled = self._read_enabled()
        if self.runtime is not None and hasattr(self.runtime, "set_activity_enabled"):
            try:
                self.runtime.set_activity_enabled(enabled)
            except Exception:
                pass
        self._enabled = enabled
        self._refresh(force=True)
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
            if self.runtime is not None and hasattr(self.runtime, "set_activity_enabled"):
                self.runtime.set_activity_enabled(new_val)
            elif self.store is not None:
                self.store.set_enabled(36, new_val)
            self._enabled = new_val
            self._set_status("动态识别已启用" if new_val else "动态识别已关闭")
            self._refresh(force=True)
            return
        if action in ("idle-", "idle+"):
            cur = self._idle_threshold()
            new_val = max(10, min(600, cur + (10 if action == "idle+" else -10)))
            if self.runtime is not None and hasattr(self.runtime, "set_activity_idle_threshold"):
                self.runtime.set_activity_idle_threshold(new_val)
            elif self.store is not None:
                self.store.set_param(36, "idle_s", new_val)
            self._set_status(f"空闲判定阈值：{new_val} 秒")
            self._refresh(force=True)
            return
        if action in ("rollover-", "rollover+"):
            cur = self._rollover_value()
            try:
                idx = ROLLOVER_CHOICES.index(cur)
            except ValueError:
                idx = 0
            new_idx = max(0, min(len(ROLLOVER_CHOICES) - 1, idx + (1 if action == "rollover+" else -1)))
            new_val = ROLLOVER_CHOICES[new_idx]
            if new_val != cur:
                if self.runtime is not None and hasattr(self.runtime, "set_activity_rollover_time"):
                    self.runtime.set_activity_rollover_time(new_val)
                elif self.store is not None:
                    self.store.set_param(36, "rollover_time", new_val)
                self._set_status(f"每日更新时间：{new_val}")
                self._refresh(force=True)
            return
        if action == "clear":
            if self.runtime is not None and hasattr(self.runtime, "clear_activity_history"):
                self.runtime.clear_activity_history()
            self._set_status("已清空活动记录")
            self.update()

    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        self._refresh(force=True)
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

        draw_holo_title(p, "动态识别", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(286, 19, _SETTINGS_RECT.left() - 8.0 - 286.0, 16),
                  "ACTIVITY // DETECT", 9.5,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        # 右上角：齿轮设置（右侧弹独立设置窗）+ 书本说明 + 关闭窗口
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hover == "settings",
                             active=self._aux.settings_open)
        draw_book_button(p, _BOOK_RECT, hot=self._hover == "book",
                         active=self._aux.info_open)
        draw_round_close_button(p, _TOP_CLOSE_RECT, hot=self._hover == "top_close")

        self._paint_hero(p)
        for i in range(5):
            self._paint_metric(p, i)
        draw_section_title(p, "今日活动时间线", 26.0, 310.0, 0.0, 0)
        self._paint_timeline(p)
        draw_section_title(p, "蓝牙连接会话", 26.0, _SESSION_SECTION_Y, 0.0, 0)
        self._paint_sessions(p)
        self._paint_footer(p)
        p.end()

    def _state_color(self):
        if not self._enabled:
            return _STATE_COLOR[STATE_PAUSED]
        return _STATE_COLOR.get(self._snap.state, _STATE_COLOR[STATE_OTHER])

    def _paint_hero(self, p: QPainter) -> None:
        r = _HERO_RECT
        sc = self._state_color()
        paused = not self._enabled or self._snap.paused
        tk = current_tokens()
        # 主状态面板：统一 panel 底板（移除深蓝高不透明度填充与状态色→紫渐变霓虹外框）
        draw_aux_panel(p, r, role="panel", tokens=tk)

        # 左侧状态光条（保留状态语义色，透明度随背景不透明度联动）
        bar = QRectF(r.x() + 18.0, r.y() + 20.0, 4.0, 46.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(lin_grad(bar, [
            (0.0, rgb(sc.red(), sc.green(), sc.blue(), tk.alpha_for(240))),
            (1.0, rgb(sc.red(), sc.green(), sc.blue(), tk.alpha_for(80))),
        ], 90.0)))
        p.drawRoundedRect(bar, 2.0, 2.0)
        p.restore()

        if paused:
            state_label = "识别已关闭"
            detail = "动态识别已关闭，可在窗口底部重新启用"
        else:
            state_label = self._snap.state_label if self._snap.available else "等待采样"
            detail = self._snap.detail if self._snap.available else "正在等待第一次采样…"
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 16.0, 310.0, 40.0), state_label, 24.0,
                  sc if not paused else rgb(176, 190, 212), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        # 右侧当前持续时长
        if not paused and self._snap.available:
            draw_text(p, QRectF(r.right() - 220.0, r.y() + 22.0, 190.0, 18.0),
                      f"当前持续 {_fmt_clock(self._snap.session_seconds)}", 10.0,
                      rgb(176, 214, 242), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
            # 活跃呼吸点（与右侧时长文字留出间距）
            dot_x, dot_y = r.right() - 15.0, r.y() + 31.0
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(rgb(sc.red(), sc.green(), sc.blue(), tk.alpha_for(70)))
            p.drawEllipse(QPointF(dot_x, dot_y), 6.0, 6.0)
            p.setBrush(QBrush(sc))
            p.drawEllipse(QPointF(dot_x, dot_y), 3.0, 3.0)
            p.restore()
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 58.0, r.width() - 56.0, 22.0),
                  detail, 12.2, rgb(234, 246, 255), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # 当前应用 / 进程
        snap = self._snap
        if snap.game_name:
            prefix = "当前游戏" if snap.state == STATE_GAME else "前台游戏"
            line2 = f"{prefix}：{snap.game_name}　·　进程：{snap.exe or '未知'}"
        elif snap.available and not paused:
            cat = f"　·　{snap.category}" if snap.category else ""
            line2 = f"当前应用：{snap.app_name or '未知'}{cat}　·　进程：{snap.exe or '未知'}"
        else:
            line2 = "当前应用：—"
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 84.0, r.width() - 56.0, 18.0),
                  line2, 9.8, rgb(156, 194, 230), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        title = snap.title or "—"
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 106.0, r.width() - 56.0, 18.0),
                  f"窗口标题：{title}", 9.4, rgb(130, 156, 190), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_metric(self, p: QPainter, i: int) -> None:
        r = metric_rect(i)
        snap = self._snap
        paused = not self._enabled or snap.paused
        tk = current_tokens()
        # 指标卡：统一 card 底板；暂停/关闭时走统一 disabled 态（底板与边框减淡）
        draw_aux_panel(p, r, role="card", disabled=paused, tokens=tk)
        titles = ("键盘操作", "鼠标操作", "已操作时间", "无操作时长", "当前持续")
        draw_text(p, QRectF(r.x() + 8.0, r.y() + 7.0, r.width() - 16.0, 16.0), titles[i], 9.0,
                  rgb(142, 174, 210), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        if paused:
            val, sub = "—", "识别已关闭"
        elif i == 0:
            val, sub = _fmt_clock(snap.key_active_seconds), f"今日有效 · 近10秒 {snap.key_recent} 次"
        elif i == 1:
            val, sub = _fmt_clock(snap.mouse_active_seconds), f"今日有效 · 近10秒 {snap.mouse_recent} 次"
        elif i == 2:
            val, sub = _fmt_clock(snap.active_seconds), "今日累计"
        elif i == 3:
            val, sub = fmt_duration_short(snap.idle_seconds), f"累计 {_fmt_clock(snap.idle_total_seconds)}"
        else:
            val, sub = _fmt_clock(snap.session_seconds), f"采样 {self._sample_ms()} ms"
        draw_text(p, QRectF(r.x() + 8.0, r.y() + 26.0, r.width() - 16.0, 30.0), val, 16.0,
                  rgb(238, 250, 255) if not paused else rgb(140, 160, 190), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 8.0, r.y() + 60.0, r.width() - 16.0, 16.0), sub, 8.2,
                  rgb(126, 152, 188), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _timeline_entries(self) -> list[dict]:
        """当天识别时间线（从早到晚）：活动段 + 「无数据未采样」缺口段。"""
        snap = self._snap
        if snap.day_segments:
            # 过滤不足 1 秒的非当前瞬时段（切换开关/快速切窗抖动），时间线保持干净
            return [dict(s) for s in snap.day_segments
                    if s.get("current") or float(s.get("seconds") or 0.0) >= 1.0]
        entries: list[dict] = []
        for h in reversed(snap.history):
            entries.append(dict(h))
        if snap.available and not snap.paused and self._enabled:
            entries.append({
                "current": True, "state": snap.state, "state_label": snap.state_label,
                "detail": snap.detail, "start": snap.started_at or snap.updated_at,
                "end": snap.updated_at, "seconds": snap.session_seconds,
            })
        return entries

    def _paint_timeline(self, p: QPainter) -> None:
        r = _TIMELINE_CARD
        tk = current_tokens()
        # 今日活动时间线：统一 panel 分区底板（移除深蓝填充 + 切角 + 独立蓝边框）
        draw_aux_panel(p, r, role="panel", tokens=tk)

        snap = self._snap
        entries = self._timeline_entries()
        active_n = sum(1 for e in entries if str(e.get("state") or "") != STATE_EMPTY)
        empty_n = sum(1 for e in entries if str(e.get("state") or "") == STATE_EMPTY)

        # 日单位头：识别日 + 开始识别时间 + 结束本次识别时间 + 每日更新时间 ±
        day_txt = f"识别日 {snap.day_key}" if snap.day_key else "识别日 --"
        draw_text(p, QRectF(r.x() + 16.0, r.y() + 5.0, 220.0, 18.0), day_txt, 10.4,
                  rgb(166, 232, 255), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        summary = f"活动 {active_n} 段 · 无数据未采样 {empty_n} 段"
        if len(entries) > _MAX_ROWS:
            summary += " · 滚轮"
        draw_text(p, QRectF(r.x() + 250.0, r.y() + 5.0, r.width() - 266.0, 18.0), summary,
                  8.8, rgb(140, 172, 208), families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

        started = float(snap.day_started_at or 0.0)
        ended = float(snap.day_ended_at or 0.0)
        start_txt = f"开始识别 {_fmt_time(started)}" if started > 0 else "开始识别 --:--:--"
        end_txt = f"结束本次识别 {_fmt_time(ended)}" if ended > 0 else "结束本次识别 --:--:--"
        draw_text(p, QRectF(r.x() + 16.0, r.y() + 27.0, 130.0, 22.0), start_txt, 8.8,
                  rgb(188, 214, 240), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        draw_text(p, QRectF(r.x() + 150.0, r.y() + 27.0, 208.0, 22.0), end_txt, 8.8,
                  rgb(188, 214, 240), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        draw_text(p, _ROLLOVER_LABEL, "每日更新", 8.8, rgb(156, 186, 220), families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter)
        paint_neon_button(p, _ROLLOVER_MINUS, "−", hot=self._hover == "rollover-", px=10.0)
        draw_text(p, _ROLLOVER_VALUE, self._rollover_value(), 9.2, rgb(235, 246, 255),
                  bold=True, families=_FAM, align=Qt.AlignCenter)
        paint_neon_button(p, _ROLLOVER_PLUS, "＋", hot=self._hover == "rollover+", px=10.0)

        p.save()
        p.setPen(QPen(_line_color(tk, 46), 0.8))
        p.drawLine(QPointF(r.x() + 12.0, r.y() + _HEADER_H - 2.0),
                   QPointF(r.right() - 12.0, r.y() + _HEADER_H - 2.0))
        p.restore()

        rows_rect = QRectF(r.x() + 1.0, r.y() + _HEADER_H, r.width() - 2.0,
                           r.height() - _HEADER_H - 2.0)
        if not entries:
            draw_text(p, QRectF(r.x() + 16.0, rows_rect.y() + 8.0, r.width() - 32.0, 24.0),
                      "暂无活动记录 · 当天开始识别后会连续记录，关闭或未运行的时段标为无数据未采样",
                      9.2, rgb(128, 152, 186), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            return

        max_off = max(0, len(entries) - _MAX_ROWS)
        if self._scroll_follow:
            offset = max_off
        else:
            offset = max(0, min(self._scroll_offset, max_off))
        visible = entries[offset:offset + _MAX_ROWS]

        p.save()
        p.setClipRect(rows_rect)
        for i, ent in enumerate(visible):
            y = rows_rect.y() + i * _ROW_H
            if i > 0:
                p.setPen(QPen(_line_color(tk, 40), 0.8))
                p.drawLine(QPointF(r.x() + 12.0, y), QPointF(r.right() - 12.0, y))
            cy = y + _ROW_H / 2.0
            state = str(ent.get("state") or STATE_OTHER)
            col = _STATE_COLOR.get(state, _STATE_COLOR[STATE_OTHER])
            p.save()
            if state == STATE_EMPTY:
                p.setBrush(Qt.NoBrush)
                pen = QPen(QBrush(col), 1.3)
                pen.setStyle(Qt.DashLine)
                p.setPen(pen)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(r.x() + 17.0, cy), 3.2, 3.2)
            p.restore()
            start = float(ent.get("start") or ent.get("end") or 0.0)
            end = float(ent.get("end") or start)
            if ent.get("current"):
                time_txt = f"{_fmt_time(start)} → 现在"
            else:
                time_txt = f"{_fmt_time(start)}–{_fmt_time(end)}"
            draw_text(p, QRectF(r.x() + 27.0, y, 124.0, _ROW_H), time_txt, 8.7,
                      rgb(148, 178, 214), families=["Segoe UI", "Microsoft YaHei UI"],
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            tag = str(ent.get("state_label") or "")
            draw_text(p, QRectF(r.x() + 151.0, y, 84.0, _ROW_H), tag, 8.9, col,
                      bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
            detail = str(ent.get("detail") or "")
            secs = float(ent.get("seconds") or 0.0)
            if secs >= 1.0 and state != STATE_IDLE:
                detail = f"{detail} · {fmt_duration_short(secs)}"
            draw_text(p, QRectF(r.x() + 238.0, y, r.width() - 250.0, _ROW_H), detail, 9.3,
                      rgb(220, 236, 252) if state != STATE_EMPTY else rgb(160, 184, 214),
                      families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        p.restore()

        if len(entries) > _MAX_ROWS:
            track_x = r.right() - 8.0
            top = rows_rect.y() + 5.0
            bottom = rows_rect.bottom() - 5.0
            p.save()
            p.setPen(QPen(_line_color(tk, 50), 2.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(track_x, top), QPointF(track_x, bottom))
            span = bottom - top
            thumb_h = max(18.0, span * _MAX_ROWS / max(1, len(entries)))
            travel = max(1.0, span - thumb_h)
            ty = top + travel * (offset / max(1, max_off))
            p.setPen(QPen(_accent_soft(tk, 190), 2.4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(track_x, ty), QPointF(track_x, ty + thumb_h))
            p.restore()

    def _paint_sessions(self, p: QPainter) -> None:
        r = _SESSION_CARD
        tk = current_tokens()
        # 蓝牙连接会话：统一 panel 分区底板
        draw_aux_panel(p, r, role="panel", tokens=tk)

        sessions = self._sessions
        total = len(sessions)
        open_n = sum(1 for s in sessions if not s.get("disconnected_at"))
        draw_text(p, QRectF(r.x() + 16.0, r.y() + 5.0, 210.0, 18.0),
                  f"连接 {total} 次", 10.4, rgb(166, 232, 255), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter)
        summary = f"{open_n} 进行中" if open_n else "无进行中"
        if total > _SESSION_MAX_ROWS:
            summary += " · 滚轮"
        draw_text(p, QRectF(r.x() + 250.0, r.y() + 5.0, r.width() - 266.0, 18.0), summary,
                  8.8, rgb(140, 172, 208), families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter, elide=True)

        p.save()
        p.setPen(QPen(_line_color(tk, 46), 0.8))
        p.drawLine(QPointF(r.x() + 12.0, r.y() + _SESSION_HEADER_H - 2.0),
                   QPointF(r.right() - 12.0, r.y() + _SESSION_HEADER_H - 2.0))
        p.restore()

        rows_rect = QRectF(r.x() + 1.0, r.y() + _SESSION_HEADER_H, r.width() - 2.0,
                           r.height() - _SESSION_HEADER_H - 2.0)
        if not sessions:
            draw_text(p, QRectF(r.x() + 16.0, rows_rect.y() + 8.0, r.width() - 32.0, 24.0),
                      "暂无连接记录 · 手环蓝牙连接 / 断开时自动记录，多次连接累积不覆盖",
                      9.2, rgb(128, 152, 186), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            return

        max_off = max(0, total - _SESSION_MAX_ROWS)
        if self._session_follow:
            offset = max_off
        else:
            offset = max(0, min(self._session_offset, max_off))
        visible = sessions[offset:offset + _SESSION_MAX_ROWS]

        p.save()
        p.setClipRect(rows_rect)
        for i, ent in enumerate(visible):
            y = rows_rect.y() + i * _SESSION_ROW_H
            if i > 0:
                p.setPen(QPen(_line_color(tk, 40), 0.8))
                p.drawLine(QPointF(r.x() + 12.0, y), QPointF(r.right() - 12.0, y))
            connected = float(ent.get("connected_at") or 0.0)
            disconnected = ent.get("disconnected_at")
            open_now = not disconnected
            time_txt = f"{_fmt_time(connected)} → {'现在' if open_now else _fmt_time(disconnected)}"
            draw_text(p, QRectF(r.x() + 16.0, y, 150.0, _SESSION_ROW_H), time_txt, 8.6,
                      rgb(148, 178, 214), families=["Segoe UI", "Microsoft YaHei UI"],
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            device = str(ent.get("device") or "心率设备")
            draw_text(p, QRectF(r.x() + 170.0, y, 88.0, _SESSION_ROW_H), device, 8.8,
                      rgb(176, 214, 240), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            key_s = float(ent.get("key_seconds") or 0.0)
            mouse_s = float(ent.get("mouse_seconds") or 0.0)
            dur_txt = f"键 {_fmt_clock(key_s)} · 鼠 {_fmt_clock(mouse_s)}"
            draw_text(p, QRectF(r.x() + 262.0, y, 176.0, _SESSION_ROW_H), dur_txt, 8.4,
                      rgb(196, 224, 246), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            reason = str(ent.get("reason") or "")
            gap = float(ent.get("disconnect_duration") or 0.0)
            if open_now:
                reason_txt, col = "进行中…", rgb(150, 206, 250)
            elif gap > 0:
                reason_txt, col = f"{reason} · 断后 {fmt_duration_short(gap)}", rgb(255, 176, 132)
            else:
                reason_txt, col = reason, rgb(255, 176, 132)
            draw_text(p, QRectF(r.x() + 442.0, y, r.width() - 458.0, _SESSION_ROW_H), reason_txt,
                      8.4, col, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        p.restore()

        if total > _SESSION_MAX_ROWS:
            track_x = r.right() - 8.0
            top = rows_rect.y() + 5.0
            bottom = rows_rect.bottom() - 5.0
            p.save()
            p.setPen(QPen(_line_color(tk, 50), 2.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(track_x, top), QPointF(track_x, bottom))
            span = bottom - top
            thumb_h = max(18.0, span * _SESSION_MAX_ROWS / max(1, total))
            travel = max(1.0, span - thumb_h)
            ty = top + travel * (offset / max(1, max_off))
            p.setPen(QPen(_accent_soft(tk, 190), 2.4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(track_x, ty), QPointF(track_x, ty + thumb_h))
            p.restore()

    def _paint_footer(self, p: QPainter) -> None:
        if self._status and time.monotonic() < self._status_until:
            msg, col = self._status, rgb(162, 244, 255)
        else:
            msg = "键盘/鼠标按有效操作时长统计，并记录每次蓝牙连接会话；不记录按键内容 · 按天保存在用户数据目录"
            col = rgb(112, 136, 170)
        draw_text(p, QRectF(26.0, 720.0, MW - 52.0, 18.0), msg, 8.8, col,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        # 启用开关
        draw_text(p, QRectF(78.0, 778.0, 74.0, 24.0), "启用识别", 10.0, rgb(205, 226, 252),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        paint_toggle_switch(p, _ENABLE_RECT, self._enabled, hot=self._hover == "enable")

        # 空闲阈值
        draw_text(p, QRectF(162.0, 778.0, 70.0, 24.0), "空闲阈值", 9.6, rgb(176, 200, 230),
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        paint_neon_button(p, _IDLE_MINUS, "−", hot=self._hover == "idle-", px=12.0)
        draw_text(p, _IDLE_VALUE, f"{self._idle_threshold()} 秒", 10.0, rgb(235, 246, 255),
                  bold=True, families=_FAM, align=Qt.AlignCenter)
        paint_neon_button(p, _IDLE_PLUS, "＋", hot=self._hover == "idle+", px=11.0)
        paint_neon_button(p, _CLEAR_RECT, "清空记录", hot=self._hover == "clear", px=10.0)
        paint_neon_button(p, _CLOSE_RECT, "关闭", hot=self._hover == "close", px=11.5)