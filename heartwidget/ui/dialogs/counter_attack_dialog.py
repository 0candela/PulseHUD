"""独立「反击」窗口：心率仍合理却连续受挫、心态快崩时播放《反击(Counter Attack)》。

原功能名「一股强劲的音乐响起，你才是挑战者」保留在窗口主视觉中。
入口：监测面板点击「反击」卡片或世界树特色模式中的条目（独立功能窗口）。
交互与其他特色功能保持一致：右上角齿轮设置（右侧弹独立设置窗）、书本说明、关闭；
默认关闭，需要手动点「开始反击守护」；触发时播放本机 用户数据\\音乐\\特色 下的反击曲。
"""

from __future__ import annotations

import os
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog

from ...audio.mci import MciPlayer
from ...features.counter_attack import (
    MUSIC_DURATION_S, TAGLINE, CounterAttackEvent, CounterAttackSnapshot,
    counter_attack_music_path,
)
from ... import paths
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
_TOP_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_BOOK_RECT = QRectF(MW - 86.0, 16.0, 28.0, 28.0)
_SETTINGS_RECT = QRectF(MW - 122.0, 16.0, 28.0, 28.0)
_START_RECT = QRectF(26.0, 594.0, 154.0, 34.0)
_DEFEAT_RECT = QRectF(188.0, 594.0, 126.0, 34.0)
_FORCE_RECT = QRectF(322.0, 594.0, 108.0, 34.0)
_RESET_RECT = QRectF(438.0, 594.0, 60.0, 34.0)
_HERO_RECT = QRectF(26.0, 54.0, MW - 52.0, 156.0)
_METRIC_Y, _METRIC_H = 222.0, 88.0
_TIMELINE_CARD = QRectF(26.0, 324.0, MW - 52.0, 204.0)
_ROW_H = 36.0
_MAX_ROWS = 5

_CYAN = rgb(125, 249, 255)
_GREEN = rgb(86, 255, 190)
_YELLOW = rgb(255, 214, 120)
_ORANGE = rgb(255, 156, 112)
_PINK = rgb(255, 104, 142)
_GRAY = rgb(142, 168, 200)
_TEXT = rgb(228, 240, 254)
_DIM = rgb(126, 152, 188)


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def start_rect() -> QRectF:
    return QRectF(_START_RECT)


def defeat_rect() -> QRectF:
    return QRectF(_DEFEAT_RECT)


def force_rect() -> QRectF:
    return QRectF(_FORCE_RECT)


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


class CounterAttackDialog(QDialog):
    """独立「反击」窗口：反击守护控制、连败记录、心率合理性与音乐触发。"""

    def __init__(self, parent=None, *, runtime=None, store=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.store = store
        self._hover = ""
        self._drag = False
        self._drag_off = QPointF()
        self._status = ""
        self._status_until = 0.0
        self._snap = CounterAttackSnapshot()
        self._seen_trigger_serial = 0
        self._aux = FeatureAuxWindows(self)
        self._player = MciPlayer("heartwidget_counter_attack")
        self._music_playing = False
        self._music_end_mono = 0.0
        self._zone_ducked = False
        self._zone_manager = None
        self._hotkey_down = False

        self.setWindowTitle("反击")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_cyber_backdrop(MW, MH)
        self.setMouseTracking(True)

        self._refresh(play_triggers=False)
        self._seen_trigger_serial = self._snap.trigger_serial
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._tick)

    # ------------------------------------------------------------------
    def _set_status(self, text: str) -> None:
        self._status = str(text)
        self._status_until = time.monotonic() + 4.5
        self.update()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        self._poll_hotkey()
        self._refresh()

    def _refresh(self, *, play_triggers: bool = True) -> None:
        if self.runtime is not None:
            try:
                snap = self.runtime.counter_attack_snapshot()
                if isinstance(snap, CounterAttackSnapshot):
                    self._snap = snap
            except Exception:
                pass
        if self._music_playing and time.monotonic() >= self._music_end_mono:
            self._stop_music(update_status=False)
        if not self._snap.enabled and self._music_playing:
            self._stop_music(update_status=False)
        if play_triggers and self._snap.trigger_serial > self._seen_trigger_serial:
            self._seen_trigger_serial = self._snap.trigger_serial
            self._start_music()
        self.update()

    # ------------------------------------------------------------------
    def _music_root(self):
        root = getattr(self.runtime, "root", None)
        return root if root is not None else paths.find_app_root()

    def _find_zone_music(self):
        if self._zone_manager is not None:
            return self._zone_manager
        w = self.parentWidget()
        while w is not None:
            status = getattr(w, "zone_music_status", None)
            toggle = getattr(w, "toggle_zone_music_pause", None)
            if callable(status) and callable(toggle):
                self._zone_manager = w
                return w
            w = w.parentWidget()
        return None

    def _duck_zone_music(self) -> None:
        if self._zone_ducked:
            return
        wm = self._find_zone_music()
        if wm is None:
            return
        try:
            playing, paused, _current = wm.zone_music_status()
            if paused or not playing:
                return
            wm.toggle_zone_music_pause()
            self._zone_ducked = True
        except Exception:
            self._zone_ducked = False

    def _restore_zone_music(self) -> None:
        if not self._zone_ducked:
            return
        self._zone_ducked = False
        wm = self._find_zone_music()
        if wm is None:
            return
        try:
            _playing, paused, _current = wm.zone_music_status()
            if paused:
                wm.toggle_zone_music_pause()
        except Exception:
            pass

    def _start_music(self) -> bool:
        path = counter_attack_music_path(self._music_root())
        if path is None:
            self._set_status("未找到音乐：用户数据\\音乐\\特色\\反击(Counter Attack).mp3")
            return False
        self._duck_zone_music()
        ok = False
        try:
            ok = bool(self._player.play(path, loop=False))
        except Exception:
            ok = False
        if not ok:
            self._restore_zone_music()
            self._music_playing = False
            if self.runtime is not None:
                try:
                    self.runtime.set_counter_attack_music_playing(False)
                except Exception:
                    pass
            self._set_status("反击触发，但音乐播放失败（请检查系统音频输出）")
            return False
        self._music_playing = True
        self._music_end_mono = time.monotonic() + MUSIC_DURATION_S
        if self.runtime is not None:
            try:
                self.runtime.set_counter_attack_music_playing(True)
            except Exception:
                pass
        self._set_status("反击！一股强劲的音乐响起，你才是挑战者")
        return True

    def _stop_music(self, *, update_status: bool = True) -> None:
        was_playing = self._music_playing
        self._music_playing = False
        self._music_end_mono = 0.0
        try:
            self._player.stop()
        except Exception:
            pass
        self._restore_zone_music()
        if self.runtime is not None:
            try:
                self.runtime.set_counter_attack_music_playing(False)
            except Exception:
                pass
        if was_playing and update_status:
            self._set_status("反击音乐已停止")

    # ------------------------------------------------------------------
    def _poll_hotkey(self) -> None:
        if os.name != "nt":
            return
        if not self._snap.enabled:
            self._hotkey_down = False
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            ctrl = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
            shift = bool(user32.GetAsyncKeyState(0x10) & 0x8000)
            key_k = bool(user32.GetAsyncKeyState(0x4B) & 0x8000)
            down = ctrl and shift and key_k
        except Exception:
            down = False
        if down and not self._hotkey_down:
            self._do_action("defeat")
        self._hotkey_down = down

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
        if _DEFEAT_RECT.contains(pos):
            return "defeat"
        if _FORCE_RECT.contains(pos):
            return "force"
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
        self._aux.open_settings(35, self.store, self.runtime,
                                on_saved=self._on_settings_saved, show_action=False)

    def _open_info_window(self) -> None:
        self._aux.open_info(35)

    def _on_settings_saved(self, fid: int) -> None:
        if self.runtime is not None:
            try:
                enabled = bool(self.store.enabled(35)) if self.store is not None else True
                if hasattr(self.runtime, "set_counter_attack_enabled"):
                    self.runtime.set_counter_attack_enabled(enabled)
            except Exception:
                pass
        self._refresh(play_triggers=False)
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
        if self.runtime is None:
            self._set_status("运行时未接入")
            return
        if action == "start":
            if self._snap.enabled:
                snap = self.runtime.stop_counter_attack()
                self._snap = snap
                self._stop_music(update_status=False)
                self._set_status("反击守护已暂停")
            else:
                snap = self.runtime.start_counter_attack()
                self._snap = snap
                self._seen_trigger_serial = max(self._seen_trigger_serial, snap.trigger_serial)
                self._set_status("反击守护已开始 · 被击杀时点「记一次击杀」或按 Ctrl+Shift+K")
            self._refresh(play_triggers=False)
            return
        if action == "defeat":
            before_serial = self._snap.trigger_serial
            snap = self.runtime.record_counter_attack_defeat()
            self._snap = snap
            if snap.trigger_serial > before_serial:
                self._seen_trigger_serial = snap.trigger_serial
                self._start_music()
            elif not snap.hr_ok:
                self._set_status(f"已记录被击杀，但{snap.hr_label}，本次未计入连败")
            else:
                self._set_status(f"已记录被击杀 · 连败 {snap.recent_count}/{snap.needed}")
            self.update()
            return
        if action == "force":
            snap = self.runtime.force_counter_attack()
            self._snap = snap
            self._seen_trigger_serial = snap.trigger_serial
            self._start_music()
            self.update()
            return
        if action == "reset":
            snap = self.runtime.reset_counter_attack()
            self._snap = snap
            self._stop_music(update_status=False)
            self._set_status("连败与触发记录已清空")
            self.update()

    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        self._refresh(play_triggers=False)
        self._seen_trigger_serial = self._snap.trigger_serial
        if not self._timer.isActive():
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._stop_music(update_status=False)
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._stop_music(update_status=False)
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

        draw_holo_title(p, "反击", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(240, 19, _SETTINGS_RECT.left() - 8.0 - 240.0, 16),
                  "COUNTER ATTACK // GUARD", 9.5,
                  rgb(134, 156, 192), families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hover == "settings",
                             active=self._aux.settings_open)
        draw_book_button(p, _BOOK_RECT, hot=self._hover == "book",
                         active=self._aux.info_open)
        draw_round_close_button(p, _TOP_CLOSE_RECT, hot=self._hover == "top_close")

        self._paint_hero(p)
        for i in range(4):
            self._paint_metric(p, i)
        draw_section_title(p, "最近受挫与反击记录", 26.0, 302.0, 0.0, 0)
        self._paint_timeline(p)
        self._paint_footer(p)
        p.end()

    def _paint_hero(self, p: QPainter) -> None:
        r = _HERO_RECT
        snap = self._snap
        if not snap.enabled:
            col = _GRAY
        elif self._music_playing:
            col = _PINK
        elif snap.active:
            col = _CYAN if snap.hr_ok else _ORANGE
        else:
            col = _GRAY
        tk = current_tokens()
        # 主状态面板：统一 panel 底板（移除深蓝高不透明度填充与状态色→紫渐变霓虹切角外框）
        draw_aux_panel(p, r, role="panel", tokens=tk)

        # 左侧状态光条（保留反击状态语义色，透明度随背景不透明度联动）
        bar = QRectF(r.x() + 18.0, r.y() + 18.0, 4.0, 50.0)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(lin_grad(bar, [(0.0, _soft_color(col, tk, 240)),
                                         (1.0, _soft_color(col, tk, 70))], 90.0)))
        p.drawRoundedRect(bar, 2.0, 2.0)
        p.restore()

        # 原功能名保留在窗口内部作为主标语
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 10.0, r.width() - 214.0, 32.0),
                  TAGLINE, 15.2, rgb(238, 248, 255), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        # 右侧大号连败计数
        draw_text(p, QRectF(r.right() - 168.0, r.y() + 6.0, 150.0, 48.0),
                  f"{snap.recent_count} / {snap.needed}", 32.0, col,
                  bold=True, families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_text(p, QRectF(r.right() - 168.0, r.y() + 56.0, 150.0, 16.0),
                  "连败计数", 9.4, rgb(168, 194, 226), families=_FAM,
                  align=Qt.AlignRight | Qt.AlignVCenter)

        if not snap.enabled:
            status, dot_col = "○ 已关闭", _GRAY
        elif self._music_playing:
            status, dot_col = "● 反击中 · 音乐响起", _PINK
        elif snap.active and snap.recent_count > 0:
            status, dot_col = "● 守护中 · 连败累计中", _ORANGE
        elif snap.active:
            status, dot_col = "● 守护中 · 等下一次受挫", _CYAN
        else:
            status, dot_col = "○ 待机", _GRAY
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 44.0, 300.0, 18.0), status, 9.8,
                  dot_col, bold=True, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)

        if snap.current_bpm > 0:
            hr_line = (f"当前心率 {snap.current_bpm} BPM · {snap.hr_label} · "
                       f"合理区间 {snap.hr_min}~{snap.hr_max} BPM")
        else:
            hr_line = f"当前心率未检测到 · 合理区间 {snap.hr_min}~{snap.hr_max} BPM（可手动记录）"
        hr_col = _GREEN if (snap.current_bpm > 0 and snap.hr_ok) else (
            _ORANGE if snap.current_bpm > 0 else _DIM)
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 66.0, r.width() - 56.0, 20.0),
                  hr_line, 10.4, hr_col, bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 90.0, r.width() - 56.0, 18.0),
                  "《反击(Counter Attack)》 · Cynthia_祁言 / BUTON",
                  9.5, rgb(196, 214, 244), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        if not snap.enabled:
            tail = "点击下方「开始反击守护」；默认关闭，开启后才会检测并播放"
        elif snap.cooldown_remaining_s > 0:
            tail = (f"本轮已触发 {snap.trigger_count} 次 · 再次累计冷却 {snap.cooldown_remaining_s:.0f} 秒"
                    " · 也可点「立即反击」")
        else:
            tail = "每次被击杀点「记一次击杀」或按 Ctrl+Shift+K；达标且心率合理即播放"
        draw_text(p, QRectF(r.x() + 34.0, r.y() + 118.0, r.width() - 56.0, 18.0),
                  tail, 8.9, rgb(132, 158, 194), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_metric(self, p: QPainter, i: int) -> None:
        r = metric_rect(i)
        tk = current_tokens()
        snap = self._snap
        # 指标卡：统一 card 底板；守护关闭时使用统一 disabled 态
        draw_aux_panel(p, r, role="card", disabled=not snap.enabled, tokens=tk)
        titles = ("连败计数", "心率合理性", "触发次数", "反击状态")
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 7.0, r.width() - 20.0, 16.0), titles[i], 9.4,
                  rgb(142, 174, 210), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        accent = rgb(238, 250, 255)
        if i == 0:
            val = f"{snap.recent_count} / {snap.needed} 次"
            sub = f"{int(snap.window_s)} 秒内累计"
            accent = _ORANGE if snap.recent_count > 0 else accent
        elif i == 1:
            val = f"{snap.current_bpm} BPM" if snap.current_bpm > 0 else "无数据"
            sub = f"合理 {snap.hr_min}~{snap.hr_max}" + ("" if snap.hr_ok else " · 不在区间")
            accent = _GREEN if (snap.current_bpm > 0 and snap.hr_ok) else (
                _ORANGE if snap.current_bpm > 0 else rgb(190, 208, 232))
        elif i == 2:
            val = f"{snap.trigger_count} 次"
            sub = "已触发反击音乐" if snap.trigger_count > 0 else "达标自动触发"
            accent = _PINK if snap.trigger_count > 0 else accent
        else:
            if self._music_playing:
                val, sub, accent = "反击中", "音乐播放中", _PINK
            elif snap.enabled and snap.active:
                val, sub, accent = "守护中", "等待连败触发", _CYAN
            else:
                val, sub, accent = "已关闭", "点击开始守护", _GRAY
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 26.0, r.width() - 20.0, 30.0), val, 17.0,
                  accent, bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 60.0, r.width() - 20.0, 16.0), sub, 8.4,
                  rgb(126, 152, 188), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _event_color(self, ev: CounterAttackEvent):
        if ev.kind == "trigger":
            return _PINK
        if ev.kind == "defeat":
            return _ORANGE
        if ev.kind == "tilt":
            return _YELLOW
        return _GRAY

    def _paint_timeline(self, p: QPainter) -> None:
        r = _TIMELINE_CARD
        tk = current_tokens()
        # 最近记录分区：统一 panel 底板（移除深蓝高不透明度填充与独立霓虹边框）
        draw_aux_panel(p, r, role="panel", tokens=tk)
        events: list[CounterAttackEvent] = list(reversed(self._snap.events))[:_MAX_ROWS]
        if not events:
            draw_text(p, QRectF(r.x() + 18.0, r.y() + 16.0, r.width() - 36.0, 24.0),
                      "暂无受挫记录 · 开启守护后，点「记一次击杀」或心率急升会记录在这里",
                      9.8, rgb(132, 156, 190), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            return
        for i, ev in enumerate(events):
            y = r.y() + 9.0 + i * _ROW_H
            if i > 0:
                p.setPen(QPen(_line_color(tk, 44), 0.8))
                p.drawLine(QPointF(r.x() + 12.0, y), QPointF(r.right() - 12.0, y))
            cy = y + _ROW_H / 2.0
            ev_col = self._event_color(ev)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(_soft_color(ev_col, tk, 255))
            p.drawEllipse(QPointF(r.x() + 17.0, cy), 3.0, 3.0)
            p.restore()
            draw_text(p, QRectF(r.x() + 27.0, y, 78.0, _ROW_H), _fmt_time(ev.ts), 8.8,
                      rgb(148, 178, 214), families=["Segoe UI", "Microsoft YaHei UI"],
                      align=Qt.AlignLeft | Qt.AlignVCenter)
            draw_text(p, QRectF(r.x() + 102.0, y, 148.0, _ROW_H), f"#{ev.index} {ev.label}", 8.8,
                      ev_col, bold=True, families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            draw_text(p, QRectF(r.x() + 252.0, y, r.width() - 264.0, _ROW_H), ev.detail, 9.0,
                      rgb(224, 238, 252), families=_FAM,
                      align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_footer(self, p: QPainter) -> None:
        snap = self._snap
        if self._status and time.monotonic() < self._status_until:
            msg, col = self._status, rgb(255, 176, 200)
        else:
            msg = (f"判定：{int(snap.window_s)} 秒内累计 {snap.needed} 次受挫且心率 "
                   f"{snap.hr_min}~{snap.hr_max} BPM 触发 · 冷却中不重复播放")
            col = rgb(132, 156, 190)
        draw_text(p, QRectF(26.0, 536.0, MW - 52.0, 22.0), msg, 9.1, col,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(26.0, 555.0, MW - 52.0, 18.0),
                  "受挫 = 点击「记一次击杀」/ Ctrl+Shift+K / 合理心率内急升辅助识别 · 不读取游戏内存 · 仅作娱乐鼓励",
                  8.5, rgb(112, 136, 170), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        start_label = "暂停守护" if snap.enabled else "开始反击守护"
        paint_neon_button(p, _START_RECT, start_label, primary=True,
                          hot=self._hover == "start", px=10.8)
        paint_neon_button(p, _DEFEAT_RECT, "记一次击杀", hot=self._hover == "defeat", px=10.4)
        paint_neon_button(p, _FORCE_RECT, "立即反击", hot=self._hover == "force", px=11.0,
                          primary=bool(self._music_playing))
        paint_neon_button(p, _RESET_RECT, "清空", hot=self._hover == "reset", px=10.2)
        paint_neon_button(p, _CLOSE_RECT, "关闭", hot=self._hover == "close", px=11.5)