"""独立「引导呼吸放松」窗口：跟随光球节律进行放松呼吸练习（主流程无参数配置）。

参考常见放松呼吸练习：
  · 4-7-8 呼吸：吸气 4 秒 → 屏息 7 秒 → 呼气 8 秒（美国心脏协会 / NHS 资料）
  · 箱式呼吸 4-4-4-4：吸气 4 → 屏息 4 → 呼气 4 → 屏息 4（NHS 放松呼吸练习）
  · 共振呼吸 5-5：吸气 5 秒 → 呼气 5 秒，约每分钟 6 次（coherent / resonance breathing）

窗口包含：三种呼吸法切换、随呼吸放大缩小的全息光球、阶段倒计时、轮次/时长/心率统计、
开始 / 暂停 / 重置 与安全提示。关闭窗口或重置会同步停止运行时呼吸状态。
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QDialog

from ..aux_theme import current_tokens, draw_aux_panel
from ..painters.primitives import (
    draw_text, lin_grad, rgb, rounded_path,
)
from .cyber_frame import build_cyber_backdrop, clip_cyber_surface, paint_cyber_frame, paint_neon_button
from .feature_aux import FeatureAuxWindows
from .holo_paint import (
    draw_book_button, draw_holo_title, draw_round_close_button, draw_section_title,
    draw_settings_button,
)

MW, MH = 620.0, 670.0
_FAM = ["Microsoft YaHei UI", "Microsoft YaHei"]

# 布局几何
_TAB_Y, _TAB_H, _TAB_GAP = 62.0, 56.0, 10.0
_ORB_CX, _ORB_CY = MW / 2.0, 278.0
_STAT_Y, _STAT_H = 440.0, 78.0
_INFO_RECT = QRectF(26.0, 530.0, MW - 52.0, 68.0)
_PRIMARY_RECT = QRectF(26.0, 622.0, 170.0, 36.0)
_RESET_RECT = QRectF(206.0, 622.0, 100.0, 36.0)
_CLOSE_RECT = QRectF(MW - 112.0, 622.0, 86.0, 36.0)
_TOP_CLOSE_RECT = QRectF(MW - 50.0, 16.0, 28.0, 28.0)
_BOOK_RECT = QRectF(MW - 86.0, 16.0, 28.0, 28.0)
_SETTINGS_RECT = QRectF(MW - 122.0, 16.0, 28.0, 28.0)


@dataclass(frozen=True)
class BreathPhase:
    kind: str          # inhale / hold_in / exhale / hold_out
    label: str         # 吸气 / 屏息 / 呼气 / 停顿
    seconds: float
    cue: str
    color: tuple[int, int, int]


@dataclass(frozen=True)
class BreathTechnique:
    key: str
    name: str
    subtitle: str
    pattern: str
    target_rounds: int
    description: str
    phases: tuple[BreathPhase, ...]

    @property
    def cycle_seconds(self) -> float:
        try:
            return float(sum(float(p.seconds) for p in self.phases))
        except Exception:
            return 0.0

    @property
    def cycle_text(self) -> str:
        return "-".join(f"{p.seconds:g}" for p in self.phases)

    @property
    def breaths_per_min(self) -> float:
        c = self.cycle_seconds
        return 60.0 / c if c > 0 else 0.0


_IN = (86, 226, 255)      # 青蓝：吸气
_HOLD_IN = (176, 140, 255)  # 星云紫：屏息
_OUT = (96, 240, 178)     # 青绿：呼气
_HOLD_OUT = (132, 166, 224)  # 灰蓝：停顿
_TAB_ACCENT = rgb(86, 232, 255)  # 选中呼吸法标签的青色强调（功能语义色，保持色相）


def _soft_color(color, tk, base_alpha: int) -> QColor:
    """仅用于容器装饰强调色：保持色相，把 Alpha 映射到当前 Token 透明度体系。"""
    col = QColor(color)
    col.setAlpha(max(1, min(255, int(tk.alpha_for(base_alpha)))))
    return col


TECHNIQUES: tuple[BreathTechnique, ...] = (
    BreathTechnique(
        "478", "4-7-8 放松", "吸气 4 · 屏息 7 · 呼气 8", "4-7-8", 4,
        "吸气 4 秒、屏息 7 秒、呼气 8 秒；延长呼气帮助身体慢下来，适合睡前或紧张时练习，初学者先做 4 轮。",
        (
            BreathPhase("inhale", "吸气", 4.0, "用鼻子缓慢吸气，感受腹部轻轻隆起", _IN),
            BreathPhase("hold_in", "屏息", 7.0, "轻轻屏住呼吸，不要绷紧肩膀", _HOLD_IN),
            BreathPhase("exhale", "呼气", 8.0, "用嘴缓慢呼气，像轻轻吹灭蜡烛一样", _OUT),
        ),
    ),
    BreathTechnique(
        "box", "箱式呼吸", "吸气 4 · 屏息 4 · 呼气 4 · 屏息 4", "4-4-4-4", 12,
        "四段等长，想象沿正方形四边画一圈：吸 4、停 4、呼 4、停 4；适合压力大时稳住注意力，建议 3~5 分钟。",
        (
            BreathPhase("inhale", "吸气", 4.0, "用鼻子吸气 4 秒，像沿方块左边向上", _IN),
            BreathPhase("hold_in", "屏息", 4.0, "屏住呼吸 4 秒，停在方块上边", _HOLD_IN),
            BreathPhase("exhale", "呼气", 4.0, "用嘴缓慢呼气 4 秒，沿方块右边向下", _OUT),
            BreathPhase("hold_out", "停顿", 4.0, "保持放空 4 秒，停在方块下边", _HOLD_OUT),
        ),
    ),
    BreathTechnique(
        "coherent", "共振呼吸", "吸气 5 · 呼气 5", "5-5", 18,
        "吸气与呼气各 5 秒、不屏息，约每分钟 6 次；节奏温和，适合日常放松，建议练习 3~5 分钟。",
        (
            BreathPhase("inhale", "吸气", 5.0, "用鼻子缓慢吸气 5 秒，不用刻意吸满", _IN),
            BreathPhase("exhale", "呼气", 5.0, "用嘴缓慢呼气 5 秒，让空气自然流走", _OUT),
        ),
    ),
)

# 安全提示（参考 AHA / NHS：初次练习不要过度，出现头晕立即停止）
SAFETY_NOTE = "安全提示：仅作日常放松练习；若感到头晕、胸闷或不适，请立即停止并恢复自然呼吸。"


def technique_rect(i: int) -> QRectF:
    total_w = MW - 52.0
    w = (total_w - _TAB_GAP * (len(TECHNIQUES) - 1)) / len(TECHNIQUES)
    return QRectF(26.0 + i * (w + _TAB_GAP), _TAB_Y, w, _TAB_H)


def primary_rect() -> QRectF:
    return QRectF(_PRIMARY_RECT)


def reset_rect() -> QRectF:
    return QRectF(_RESET_RECT)


def close_rect() -> QRectF:
    return QRectF(_CLOSE_RECT)


def top_close_rect() -> QRectF:
    return QRectF(_TOP_CLOSE_RECT)


def settings_rect() -> QRectF:
    return QRectF(_SETTINGS_RECT)


def book_rect() -> QRectF:
    return QRectF(_BOOK_RECT)


def info_rect() -> QRectF:
    return QRectF(_INFO_RECT)


def stat_rect(i: int) -> QRectF:
    gap = 8.0
    w = (MW - 52.0 - gap * 3) / 4.0
    return QRectF(26.0 + i * (w + gap), _STAT_Y, w, _STAT_H)


def orb_center() -> QPointF:
    return QPointF(_ORB_CX, _ORB_CY)


def _fmt_clock(seconds: float) -> str:
    s = max(0, int(seconds or 0))
    return f"{s // 60:02d}:{s % 60:02d}"


def _ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, float(t)))
    return 0.5 - 0.5 * math.cos(math.pi * t)


class BreathingRelaxDialog(QDialog):
    """引导呼吸放松独立窗口：光球呼吸节律引导 + 三种常见放松呼吸法。"""

    def __init__(self, parent=None, *, runtime=None, store=None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.store = store
        self._hover = ""
        self._drag = False
        self._drag_off = QPointF()
        self._status = ""
        self._status_until = 0.0

        self._tech_index = 0
        self._state = "idle"          # idle / running / paused / done
        self._phase_i = 0
        self._phase_total = TECHNIQUES[0].phases[0].seconds
        self._phase_remain = self._phase_total
        self._rounds_done = 0
        self._total_elapsed = 0.0
        self._last_tick_mono: float | None = None
        self._last_snap = None
        self._aux = FeatureAuxWindows(self)

        self.setWindowTitle("引导呼吸放松")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(int(MW), int(MH))
        self._bg = build_cyber_backdrop(MW, MH)
        self.setMouseTracking(True)

        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._on_tick)
        self._refresh_snapshot()

    # ------------------------------------------------------------------
    # 外部 / 状态接口
    # ------------------------------------------------------------------
    @property
    def technique(self) -> BreathTechnique:
        return TECHNIQUES[self._tech_index]

    @property
    def phase(self) -> BreathPhase:
        return self.technique.phases[self._phase_i]

    @property
    def state(self) -> str:
        return self._state

    @property
    def rounds_done(self) -> int:
        return self._rounds_done

    @property
    def total_elapsed(self) -> float:
        return self._total_elapsed

    @property
    def phase_remain(self) -> float:
        return self._phase_remain

    def phase_progress(self) -> float:
        total = max(0.001, float(self._phase_total))
        return max(0.0, min(1.0, 1.0 - float(self._phase_remain) / total))

    def select_technique(self, index: int) -> None:
        index = max(0, min(len(TECHNIQUES) - 1, int(index)))
        if index == self._tech_index and self._state != "idle":
            return
        self._tech_index = index
        self._reset_session("已切换为「" + self.technique.name + "」")

    def _set_status(self, text: str, seconds: float = 2.6) -> None:
        self._status = str(text)
        self._status_until = time.monotonic() + seconds

    def _refresh_snapshot(self) -> None:
        if self.runtime is not None:
            try:
                self._last_snap = self.runtime.snapshot()
            except Exception:
                self._last_snap = None

    def _sync_runtime_status(self) -> None:
        rt = self.runtime
        if rt is None:
            return
        try:
            if self._state == "running":
                rt.set_breathing_status(f"{self.phase.label} {max(0.0, self._phase_remain):.1f}s")
            elif self._state == "paused":
                rt.set_breathing_status("已暂停")
            elif self._state == "done":
                rt.set_breathing_status(f"已完成 {self._rounds_done} 轮")
        except Exception:
            pass

    def _begin_running(self) -> None:
        self._state = "running"
        self._last_tick_mono = time.monotonic()
        rt = self.runtime
        if rt is not None:
            try:
                if not bool(getattr(rt, "breathing", False)):
                    rt.start_breathing()
                self._sync_runtime_status()
            except Exception:
                pass

    def toggle_primary(self) -> None:
        """主按钮：开始练习 / 暂停 / 继续 / 再来一次。"""
        if self._state in ("idle", "done"):
            self._rounds_done = 0
            self._total_elapsed = 0.0
            self._phase_i = 0
            self._phase_total = self.technique.phases[0].seconds
            self._phase_remain = self._phase_total
            self._begin_running()
            self._set_status("开始练习 · 跟随光球吸气与呼气")
        elif self._state == "running":
            # 暂停前把最后不足一帧的时间结算掉，保持倒计时准确
            self._settle_tick()
            self._state = "paused"
            self._sync_runtime_status()
            self._set_status("已暂停 · 点击继续")
        elif self._state == "paused":
            self._begin_running()
            self._set_status("继续练习")
        self.update()

    def _reset_session(self, message: str = "") -> None:
        self._state = "idle"
        self._phase_i = 0
        tech = self.technique
        self._phase_total = tech.phases[0].seconds
        self._phase_remain = self._phase_total
        self._rounds_done = 0
        self._total_elapsed = 0.0
        self._last_tick_mono = None
        if self.runtime is not None:
            try:
                self.runtime.stop_breathing()
            except Exception:
                pass
        if message:
            self._set_status(message)
        self.update()

    def reset(self) -> None:
        self._reset_session("已重置 · 准备好后点击开始")

    def _advance(self, dt: float) -> None:
        """推进练习状态机 dt 秒（也供测试确定性调用）。"""
        if self._state != "running":
            return
        dt = float(dt)
        if dt <= 0.0:
            return
        self._total_elapsed += dt
        remain_dt = dt
        guard = 0
        while remain_dt > 1e-9 and guard < 512:
            guard += 1
            if self._phase_remain > remain_dt + 1e-9:
                self._phase_remain -= remain_dt
                remain_dt = 0.0
                break
            remain_dt -= self._phase_remain
            self._phase_i += 1
            if self._phase_i >= len(self.technique.phases):
                self._rounds_done += 1
                self._phase_i = 0
                if self._rounds_done >= self.technique.target_rounds:
                    # 达到建议轮次：完成本次练习
                    self._rounds_done = self.technique.target_rounds
                    self._state = "done"
                    self._phase_i = len(self.technique.phases) - 1
                    self._phase_total = self.technique.phases[self._phase_i].seconds
                    self._phase_remain = 0.0
                    self._last_tick_mono = time.monotonic()
                    if self.runtime is not None:
                        try:
                            self.runtime.finish_breathing(f"已完成 {self._rounds_done} 轮")
                        except Exception:
                            pass
                    self._set_status(
                        f"已完成 {technique_label(self.technique)} 建议的 {self._rounds_done} 轮 · 用时 {_fmt_clock(self._total_elapsed)}",
                        4.5,
                    )
                    return
            self._phase_total = self.technique.phases[self._phase_i].seconds
            self._phase_remain = self._phase_total
        self._sync_runtime_status()

    def _settle_tick(self) -> None:
        if self._last_tick_mono is None or self._state != "running":
            return
        now = time.monotonic()
        dt = min(0.5, max(0.0, now - self._last_tick_mono))
        self._last_tick_mono = now
        if dt > 0:
            self._advance(dt)

    def _on_tick(self) -> None:
        if self._state == "running":
            self._settle_tick()
        self._refresh_snapshot()
        self.update()

    # ------------------------------------------------------------------
    # 事件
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
        if _PRIMARY_RECT.contains(pos):
            return "primary"
        if _RESET_RECT.contains(pos):
            return "reset"
        for i in range(len(TECHNIQUES)):
            if technique_rect(i).contains(pos):
                return f"tech:{i}"
        return ""

    def _in_top_controls(self, pos: QPointF) -> bool:
        return (_TOP_CLOSE_RECT.contains(pos) or _SETTINGS_RECT.contains(pos)
                or _BOOK_RECT.contains(pos))

    def _open_settings_window(self) -> None:
        if self.store is None:
            self._set_status("运行时未接入")
            return
        self._aux.open_settings(33, self.store, self.runtime,
                                on_saved=self._on_settings_saved, show_action=False)

    def _open_info_window(self) -> None:
        self._aux.open_info(33)

    def _on_settings_saved(self, fid: int) -> None:
        self._refresh_snapshot()
        self.update()
        parent = self.parent()
        if parent is not None:
            try:
                if hasattr(parent, "_on_feature_saved"):
                    parent._on_feature_saved(int(fid))
            except RuntimeError:
                pass

    def _do_action(self, hit: str) -> None:
        if hit in ("close", "top_close"):
            self.close()
        elif hit == "settings":
            self._open_settings_window()
        elif hit == "book":
            self._open_info_window()
        elif hit == "primary":
            self.toggle_primary()
        elif hit == "reset":
            self.reset()
        elif hit.startswith("tech:"):
            try:
                self.select_technique(int(hit.split(":", 1)[1]))
            except Exception:
                pass

    def showEvent(self, event) -> None:  # noqa: N802
        self._refresh_snapshot()
        if not self._timer.isActive():
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._aux.close_all()
        if self._state == "running":
            self._state = "paused"
        if self.runtime is not None:
            try:
                self.runtime.stop_breathing()
            except Exception:
                pass
        super().closeEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        if event.key() == Qt.Key_Space:
            self.toggle_primary()
            return
        if event.key() == Qt.Key_R:
            self.reset()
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
        if pos.y() < 46.0 and not self._in_top_controls(pos):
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
        if pos.y() < 46.0 and not hit:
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

        draw_holo_title(p, "引导呼吸放松", 24.0, 14.0, 18.0, 100)
        draw_text(p, QRectF(280.0, 19.0, _SETTINGS_RECT.left() - 8.0 - 280.0, 16.0),
                  "GUIDED BREATHING // 放松节律", 9.4, rgb(134, 156, 192),
                  families=_FAM, align=Qt.AlignRight | Qt.AlignVCenter)
        draw_settings_button(p, _SETTINGS_RECT, hot=self._hover == "settings",
                             active=self._aux.settings_open)
        draw_book_button(p, _BOOK_RECT, hot=self._hover == "book",
                         active=self._aux.info_open)
        draw_round_close_button(p, _TOP_CLOSE_RECT, hot=self._hover == "top_close")

        self._paint_tabs(p)
        self._paint_orb(p)
        self._paint_cue(p)
        for i in range(4):
            self._paint_stat(p, i)
        self._paint_info(p)
        self._paint_footer(p)
        p.end()

    def _paint_tabs(self, p: QPainter) -> None:
        tk = current_tokens()
        for i, tech in enumerate(TECHNIQUES):
            r = technique_rect(i)
            sel = i == self._tech_index
            hot = self._hover == f"tech:{i}"
            # 呼吸法标签纯容器底板：统一 card 角色；选中保留青色语义强调与顶部指示条
            if sel:
                draw_aux_panel(p, r, role="card", selected=True, accent=_TAB_ACCENT, tokens=tk)
            else:
                draw_aux_panel(p, r, role="card", hover=hot, tokens=tk)
            if sel:
                bar = QRectF(r.x() + 14.0, r.y(), r.width() - 28.0, 2.0)
                p.save()
                p.setPen(Qt.NoPen)
                p.setBrush(_soft_color(_TAB_ACCENT, tk, 210))
                p.drawRoundedRect(bar, 1.0, 1.0)
                p.restore()
            draw_text(p, QRectF(r.x() + 12.0, r.y() + 8.0, r.width() - 24.0, 22.0),
                      tech.name, 12.4, rgb(230, 246, 255) if sel else rgb(190, 210, 236),
                      bold=sel, families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
            draw_text(p, QRectF(r.x() + 12.0, r.y() + 31.0, r.width() - 24.0, 16.0),
                      tech.subtitle, 8.2, rgb(140, 186, 224) if sel else rgb(120, 144, 180),
                      families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _orb_scale(self, now: float) -> float:
        """返回光球缩放系数 0.64~1.0：吸气放大、屏息保持、呼气缩小、停顿保持。"""
        if self._state == "idle":
            return 0.80 + 0.045 * math.sin(now * 1.35)
        if self._state == "done":
            return 0.80 + 0.025 * math.sin(now * 1.1)
        ph = self.phase
        prog = self.phase_progress()
        if self._state == "paused":
            # 暂停时保持当前大小（吸气按进度放大，呼气按进度缩小）
            if ph.kind == "inhale":
                return 0.64 + 0.36 * _ease_in_out(prog)
            if ph.kind == "exhale":
                return 1.0 - 0.36 * _ease_in_out(prog)
            if ph.kind == "hold_in":
                return 1.0
            if ph.kind == "hold_out":
                return 0.64
            return 0.8
        if ph.kind == "inhale":
            return 0.64 + 0.36 * _ease_in_out(prog)
        if ph.kind == "exhale":
            return 1.0 - 0.36 * _ease_in_out(prog)
        if ph.kind == "hold_in":
            return 1.0 + 0.014 * math.sin(now * 2.4)
        if ph.kind == "hold_out":
            return 0.64 + 0.012 * math.sin(now * 2.0)
        return 0.8

    def _phase_color(self) -> tuple[int, int, int]:
        if self._state in ("idle", "done"):
            return _IN
        return self.phase.color

    def _paint_orb(self, p: QPainter) -> None:
        now = time.monotonic()
        cx, cy = _ORB_CX, _ORB_CY
        col = self._phase_color()
        scale = self._orb_scale(now)
        orb_r = 62.0 + 38.0 * scale          # ~86 .. 100
        halo_r = orb_r + 24.0
        ring_r = 116.0

        # 外圈刻度与轨道环
        p.save()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(96, 150, 214, 50), 1.0))
        p.drawEllipse(QPointF(cx, cy), ring_r, ring_r)
        p.setPen(QPen(rgb(96, 150, 214, 32), 1.0))
        p.drawEllipse(QPointF(cx, cy), ring_r - 9.0, ring_r - 9.0)
        for i in range(48):
            ang = math.radians(i * 7.5)
            r0 = ring_r + 2.0
            r1 = ring_r + (6.0 if i % 4 == 0 else 4.0)
            p.setPen(QPen(rgb(col[0], col[1], col[2], 110 if i % 4 == 0 else 55),
                          1.2 if i % 4 == 0 else 0.8))
            p.drawLine(QPointF(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0),
                       QPointF(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1))
        p.restore()

        # 当前阶段进度弧
        if self._state in ("running", "paused"):
            span = 360.0 * self.phase_progress()
            rect = QRectF(cx - ring_r, cy - ring_r, ring_r * 2.0, ring_r * 2.0)
            p.save()
            p.setBrush(Qt.NoBrush)
            pen = QPen(rgb(col[0], col[1], col[2], 225), 4.2)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, -int(span * 16))
            p.restore()

        # 外部光晕（径向渐变）
        grad_out = QRadialGradient(QPointF(cx, cy), halo_r)
        grad_out.setColorAt(0.0, rgb(col[0], col[1], col[2], 62))
        grad_out.setColorAt(0.65, rgb(col[0], col[1], col[2], 20))
        grad_out.setColorAt(1.0, rgb(col[0], col[1], col[2], 0))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(grad_out)
        p.drawEllipse(QPointF(cx, cy), halo_r, halo_r)
        p.restore()

        # 光球主体
        grad_main = QRadialGradient(QPointF(cx - orb_r * 0.26, cy - orb_r * 0.30), orb_r * 1.55)
        grad_main.setColorAt(0.0, rgb(245, 252, 255, 235))
        grad_main.setColorAt(0.30, rgb(col[0], col[1], col[2], 215))
        grad_main.setColorAt(0.72, rgb(max(0, col[0] - 40), max(0, col[1] - 36), col[2], 175))
        grad_main.setColorAt(1.0, rgb(10, 26, 48, 200))
        p.save()
        p.setPen(QPen(rgb(210, 246, 255, 150), 1.4))
        p.setBrush(grad_main)
        p.drawEllipse(QPointF(cx, cy), orb_r, orb_r)
        # 内侧高光弧
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgb(255, 255, 255, 90), 1.6))
        p.drawArc(QRectF(cx - orb_r + 9.0, cy - orb_r + 9.0, (orb_r - 9.0) * 2.0, (orb_r - 9.0) * 2.0),
                  48 * 16, 78 * 16)
        p.setPen(QPen(rgb(col[0], col[1], col[2], 95), 1.2))
        p.drawEllipse(QPointF(cx, cy), orb_r * 0.74, orb_r * 0.74)
        p.restore()

        # 光球内部文案：阶段 + 倒计时
        inner = QRectF(cx - orb_r + 10.0, cy - 46.0, (orb_r - 10.0) * 2.0, 92.0)
        if self._state == "idle":
            draw_text(p, QRectF(inner.x(), cy - 30.0, inner.width(), 34.0),
                      "准备开始", 21.0, rgb(240, 252, 255), bold=True, families=_FAM,
                      align=Qt.AlignCenter)
            draw_text(p, QRectF(inner.x(), cy + 8.0, inner.width(), 22.0),
                      self.technique.pattern, 11.2, rgb(200, 234, 250), families=_FAM,
                      align=Qt.AlignCenter)
            draw_text(p, QRectF(inner.x(), cy + 30.0, inner.width(), 18.0),
                      "点击下方开始练习", 8.8, rgb(190, 220, 244), families=_FAM,
                      align=Qt.AlignCenter)
        elif self._state == "done":
            draw_text(p, QRectF(inner.x(), cy - 32.0, inner.width(), 34.0),
                      "练习完成", 22.0, rgb(240, 255, 250), bold=True, families=_FAM,
                      align=Qt.AlignCenter)
            draw_text(p, QRectF(inner.x(), cy + 6.0, inner.width(), 22.0),
                      f"{self._rounds_done} 轮 · {_fmt_clock(self._total_elapsed)}", 11.4,
                      rgb(210, 246, 238), bold=True, families=_FAM, align=Qt.AlignCenter)
            draw_text(p, QRectF(inner.x(), cy + 30.0, inner.width(), 18.0),
                      "已回到自然呼吸", 8.8, rgb(184, 222, 238), families=_FAM,
                      align=Qt.AlignCenter)
        else:
            label = self.phase.label if self._state == "running" else "已暂停"
            draw_text(p, QRectF(inner.x(), cy - 44.0, inner.width(), 30.0),
                      label, 21.0, rgb(244, 252, 255), bold=True, families=_FAM,
                      align=Qt.AlignCenter)
            count = max(0.0, self._phase_remain)
            draw_text(p, QRectF(inner.x(), cy - 9.0, inner.width(), 40.0),
                      f"{count:.1f}", 29.0, rgb(255, 255, 255), bold=True, families=_FAM,
                      align=Qt.AlignCenter)
            draw_text(p, QRectF(inner.x(), cy + 28.0, inner.width(), 18.0),
                      "秒 · " + ("跟随光球" if self._state == "running" else "点击继续"),
                      8.8, rgb(214, 240, 252), families=_FAM, align=Qt.AlignCenter)

        # 底部阶段指示点（当前呼吸法周期）
        phases = self.technique.phases
        n = len(phases)
        dot_gap = 30.0
        x0 = cx - (n - 1) * dot_gap / 2.0
        y = cy + 136.0
        for i, ph in enumerate(phases):
            x = x0 + i * dot_gap
            active = (i == self._phase_i) and self._state not in ("idle", "done")
            p.save()
            p.setPen(Qt.NoPen)
            if active:
                p.setBrush(rgb(ph.color[0], ph.color[1], ph.color[2], 235))
            else:
                p.setBrush(rgb(110, 146, 186, 120))
            p.drawEllipse(QPointF(x, y), 4.0 if active else 3.0, 4.0 if active else 3.0)
            p.restore()
            if active:
                draw_text(p, QRectF(x - 26.0, y - 24.0, 52.0, 16.0), ph.label, 8.2,
                          rgb(ph.color[0], ph.color[1], ph.color[2]), bold=True, families=_FAM,
                          align=Qt.AlignCenter)

    def _paint_cue(self, p: QPainter) -> None:
        if self._state == "running":
            cue, col = self.phase.cue, rgb(226, 244, 255)
        elif self._state == "paused":
            cue, col = "已暂停 · 准备好后点击「继续」，从当前阶段接着练习", rgb(198, 220, 244)
        elif self._state == "done":
            cue, col = "慢慢回到自然呼吸，感受肩膀和腹部放松下来", rgb(196, 242, 226)
        else:
            cue = "坐姿放松，肩膀自然下沉；准备好后点击下方「开始练习」"
            col = rgb(176, 204, 232)
        draw_text(p, QRectF(26.0, 408.0, MW - 52.0, 24.0), cue, 11.0, col,
                  families=_FAM, align=Qt.AlignCenter, elide=True)

    def _paint_stat(self, p: QPainter, i: int) -> None:
        r = stat_rect(i)
        tk = current_tokens()
        # 统计卡片：统一 card 底板（移除深蓝高不透明度切角底板与独立蓝边框）
        draw_aux_panel(p, r, role="card", tokens=tk)

        tech = self.technique
        titles = ("当前轮次", "本次时长", "呼吸节律", "实时心率")
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 7.0, r.width() - 20.0, 16.0), titles[i], 9.2,
                  rgb(142, 174, 210), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter)
        accent = rgb(238, 250, 255)
        if i == 0:
            val = f"{self._rounds_done} / {tech.target_rounds} 轮"
            sub = f"建议完成 {tech.target_rounds} 轮"
            accent = rgb(156, 236, 255)
        elif i == 1:
            val = _fmt_clock(self._total_elapsed)
            sub = "本次练习累计时长"
        elif i == 2:
            val = f"{tech.cycle_seconds:g} 秒/轮"
            sub = f"约 {tech.breaths_per_min:.1f} 次/分"
        else:
            hr = 0
            try:
                if self._last_snap is not None:
                    hr = int(getattr(self._last_snap, "hr", 0) or 0)
            except Exception:
                hr = 0
            val = f"{hr} BPM" if hr > 0 else "—"
            sub = "仅作状态参考" if hr > 0 else "等待手环数据"
            accent = rgb(120, 240, 190) if hr > 0 else rgb(180, 200, 224)
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 25.0, r.width() - 20.0, 28.0), val, 15.2,
                  accent, bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 10.0, r.y() + 56.0, r.width() - 20.0, 15.0), sub, 8.2,
                  rgb(126, 152, 188), families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_info(self, p: QPainter) -> None:
        r = _INFO_RECT
        tech = self.technique
        tk = current_tokens()
        # 呼吸法说明与安全提示信息卡：统一 card 底板（移除深蓝切角底板与独立蓝边框）
        draw_aux_panel(p, r, role="card", tokens=tk)
        draw_text(p, QRectF(r.x() + 14.0, r.y() + 7.0, r.width() - 28.0, 18.0),
                  f"{tech.name}  ·  节律 {tech.cycle_text}  ·  建议 {tech.target_rounds} 轮",
                  9.8, rgb(154, 228, 255), bold=True, families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 14.0, r.y() + 26.0, r.width() - 28.0, 18.0),
                  tech.description, 8.9, rgb(206, 222, 244), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)
        draw_text(p, QRectF(r.x() + 14.0, r.y() + 45.0, r.width() - 28.0, 16.0),
                  SAFETY_NOTE, 8.3, rgb(238, 196, 132), families=_FAM,
                  align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

    def _paint_footer(self, p: QPainter) -> None:
        now = time.monotonic()
        if self._status and now < self._status_until:
            msg, col = self._status, rgb(154, 238, 255)
        elif self._state == "running":
            msg, col = "跟随光球节奏呼吸，不必刻意吸满；如不适可随时暂停", rgb(132, 180, 220)
        elif self._state == "paused":
            msg, col = "已暂停 · 空格继续 / R 重置 / Esc 关闭", rgb(160, 184, 218)
        elif self._state == "done":
            msg, col = "本次练习完成，可点击「再来一次」或切换其他呼吸法", rgb(140, 230, 196)
        else:
            msg, col = "空格 开始/暂停 · R 重置 · Esc 关闭", rgb(126, 152, 188)
        draw_text(p, QRectF(26.0, 599.0, MW - 52.0, 18.0), msg, 8.9, col,
                  families=_FAM, align=Qt.AlignLeft | Qt.AlignVCenter, elide=True)

        label = {"idle": "开始练习", "running": "暂停", "paused": "继续", "done": "再来一次"}[self._state]
        paint_neon_button(p, _PRIMARY_RECT, label, primary=True, hot=self._hover == "primary", px=11.0)
        paint_neon_button(p, _RESET_RECT, "重置", hot=self._hover == "reset", px=10.4)
        paint_neon_button(p, _CLOSE_RECT, "关闭", hot=self._hover == "close", px=11.5)


def technique_label(tech: BreathTechnique) -> str:
    return f"「{tech.name}」"