"""「人类测试」实时比对检测器（功能 37）。

把实时心率与正常成年人的四类心率特征并行比对，全部逻辑只做流式轻量计算，
会话记录仅保存在本次运行内存中：

1. 升降速度：方向确认且振幅达到阈值（默认 ≥15 BPM）的心率变化段，计算平均
   变化速度；正常参考 ≥12 BPM/分（运动停止后第 1 分钟通常至少回落 12 BPM），
   低于迟缓阈值（默认 <6 BPM/分，约为正常下限的一半）视为远低于正常人类。
2. 一分钟恢复 HRR1：一次有效上升形成峰值后，第 60 秒的下降幅度；≥12 BPM
   为正常，<6 BPM 为远低于正常（6~11 为偏慢，不单独触发伪人）。
3. 静息心率范围：正常成人静息心率约 60~100 BPM，仅作对照，不单独判伪人。
4. 节律自然度：正常心率会随呼吸、体位等产生波动；连续采样满时间窗（默认
   120 秒）且最近窗内峰谷差 ≤2 BPM 视为过于机械。

综合判定：任一路出现“远低于正常 / 过于机械”即判定为「伪人」；否则在观察
到正常升降速度或正常 1 分钟恢复后判定为「人类」；证据不足时为「待测」。
本功能仅用于娱乐化比对，不构成任何医学诊断。
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class HumanTuning:
    """可调参数与内置正常人类参考常量。"""

    min_change_bpm: int = 15          # 计入评估的最小变化幅度
    slow_bpm_per_min: int = 6         # 迟缓阈值：远低于正常下限（< 该值判伪人）
    reversal_bpm: int = 5             # 方向确认 / 转向回撤
    flat_s: int = 120                 # 节律机械判断窗口（秒）
    flat_range_bpm: int = 2           # 窗口内峰谷差 ≤ 该值视为机械平稳
    # 以下为固定参考常量，不暴露到设置窗
    normal_speed_bpm_per_min: int = 12
    resting_low_bpm: int = 60
    resting_high_bpm: int = 100
    seed_window_s: float = 180.0      # 方向起点最多回看多久，避免极慢漂移误触发
    gap_reset_s: float = 20.0         # 采样中断超过该间隔后重置当前变化段
    hrr_window_s: float = 60.0        # 一分钟恢复观察窗
    min_rhythm_samples: int = 6


@dataclass(frozen=True)
class HumanEvent:
    """一次完整且达到幅度阈值的心率变化段。"""

    index: int
    ts: float
    kind: str                         # "rise" / "fall"
    from_bpm: int
    to_bpm: int
    delta_bpm: int
    duration_s: float
    speed_bpm_per_min: float
    slow: bool


@dataclass(frozen=True)
class RecoveryResult:
    """一次 1 分钟心率恢复（HRR1）比对结果。"""

    peak_bpm: int
    recovery_bpm: int
    drop_bpm: int
    elapsed_s: float
    status: str                       # "normal" / "borderline" / "slow"


@dataclass(frozen=True)
class HumanSnapshot:
    active: bool = False
    has_session: bool = False
    verdict: str = "未开始"            # 未开始 / 待测 / 人类 / 伪人
    verdict_key: str = "idle"         # idle / waiting / human / fake
    verdict_hint: str = ""
    elapsed_s: float = 0.0
    current_bpm: int = 0
    slow_count: int = 0
    normal_count: int = 0
    total_count: int = 0
    events: tuple[HumanEvent, ...] = ()
    last_rise_speed: float | None = None
    last_fall_speed: float | None = None
    live_direction: str = ""          # "rise" / "fall" / ""
    live_delta_bpm: int = 0
    live_speed_bpm_per_min: float | None = None
    live_slow: bool = False
    # 当前生效阈值 / 参考常量
    min_change_bpm: int = 15
    slow_bpm_per_min: int = 6
    normal_speed_bpm_per_min: int = 12
    reversal_bpm: int = 5
    flat_s: int = 120
    flat_range_bpm: int = 2
    # 静息心率范围对照
    resting_bpm: int = 0
    resting_state: str = "waiting"    # waiting / low / normal / high
    resting_low_bpm: int = 60
    resting_high_bpm: int = 100
    # 一分钟恢复 HRR1
    hrr_status: str = "waiting"       # waiting / pending / normal / borderline / slow
    hrr_peak_bpm: int = 0
    hrr_drop_bpm: int | None = None
    hrr_recovery_bpm: int = 0
    hrr_elapsed_s: float = 0.0
    hrr_pending_s: float = 0.0
    # 节律自然度
    rhythm_ready: bool = False
    rhythm_flat: bool = False
    rhythm_range_bpm: int = 0
    rhythm_span_s: float = 0.0

    def summary_text(self) -> str:
        """监测面板卡片上显示的一句话实时值。"""
        if self.verdict_key == "fake":
            return "伪人 · 已结束" if not self.active and self.has_session else "伪人"
        if self.verdict_key == "human":
            return "人类 · 已结束" if not self.active and self.has_session else "人类"
        if self.active:
            return "检测中…"
        return "未开始" if not self.has_session else "观察中"


class HumanTestDetector:
    """流式「人类测试」检测器；线程安全由调用方（MonitorRuntime 的锁）保证。"""

    def __init__(self, tuning: HumanTuning | None = None) -> None:
        self._t = tuning or HumanTuning()
        self._active = False
        self._has_session = False
        self._start_mono: float | None = None
        self._start_wall = 0.0
        self._frozen_elapsed = 0.0
        self._last_mono: float | None = None
        self._last_wall = 0.0
        self._last_bpm = 0

        # 当前变化段状态
        self._anchor: tuple[float, float, int] | None = None
        self._dir = 0                     # +1 上升段 / -1 下降段 / 0 未定向
        self._t0 = 0.0
        self._b0 = 0
        self._t0_wall = 0.0
        self._ext_t = 0.0
        self._ext_b = 0
        self._ext_wall = 0.0

        self._events: list[HumanEvent] = []
        self._event_seq = 0
        self._recovery_pending: dict | None = None
        self._recovery_last: RecoveryResult | None = None
        self._rhythm: deque[tuple[float, int]] = deque()

    # ------------------------------------------------------------------
    @property
    def tuning(self) -> HumanTuning:
        return self._t

    @property
    def active(self) -> bool:
        return self._active

    def configure(self, *, min_change_bpm: int | None = None,
                  slow_bpm_per_min: int | None = None,
                  reversal_bpm: int | None = None,
                  flat_s: int | None = None,
                  flat_range_bpm: int | None = None) -> HumanTuning:
        """更新可调阈值（带保护性夹取）；修改在下一个样本起生效。"""
        t = self._t
        changes: dict[str, object] = {}
        if min_change_bpm is not None:
            changes["min_change_bpm"] = max(5, min(60, int(min_change_bpm)))
        if slow_bpm_per_min is not None:
            changes["slow_bpm_per_min"] = max(1, min(30, int(slow_bpm_per_min)))
        if reversal_bpm is not None:
            rev = max(2, min(20, int(reversal_bpm)))
            # 转向回撤必须小于有效变化幅度，否则永远无法确认方向
            mc = int(changes.get("min_change_bpm", t.min_change_bpm))
            changes["reversal_bpm"] = min(rev, max(2, mc - 1))
        if flat_s is not None:
            changes["flat_s"] = max(30, min(600, int(flat_s)))
        if flat_range_bpm is not None:
            changes["flat_range_bpm"] = max(0, min(10, int(flat_range_bpm)))
        if changes:
            self._t = replace(t, **changes)
        return self._t

    # ------------------------------------------------------------------
    def _clear_leg(self) -> None:
        self._anchor = None
        self._dir = 0
        self._recovery_pending = None

    def start(self, *, mono: float, wall: float) -> None:
        """开始一场新的人类测试；清空上一场记录与状态。"""
        mono = float(mono)
        wall = float(wall)
        self._active = True
        self._has_session = True
        self._start_mono = mono
        self._start_wall = wall
        self._frozen_elapsed = 0.0
        self._last_mono = None
        self._last_wall = wall
        self._last_bpm = 0
        self._anchor = None
        self._dir = 0
        self._events = []
        self._event_seq = 0
        self._recovery_pending = None
        self._recovery_last = None
        self._rhythm.clear()

    def prime_bpm(self, bpm: int) -> None:
        """用最近一次心率作为起始参照，避免开始时丢失当前基线。"""
        try:
            value = int(bpm)
        except (TypeError, ValueError):
            return
        if not (0 < value <= 260):
            return
        self._last_bpm = value
        if self._anchor is None and self._start_mono is not None:
            self._anchor = (float(self._start_mono), float(self._start_wall), value)

    def stop(self, *, now_mono: float | None = None) -> None:
        """结束本场：结算当前未转向但已达幅度要求的变化段，冻结本场结果。"""
        if not self._active:
            return
        if now_mono is None:
            now_mono = self._last_mono if self._last_mono is not None else self._start_mono
        now = float(now_mono) if now_mono is not None else time.monotonic()
        if self._dir != 0:
            self._finalize_leg(schedule_recovery=False)
        self._active = False
        self._frozen_elapsed = max(0.0, now - float(self._start_mono)) if self._start_mono is not None else 0.0
        self._recovery_pending = None
        self._dir = 0
        self._anchor = None

    def reset(self, *, mono: float, wall: float) -> None:
        """清空记录；若当前正在检测则从当前时刻重新开始，否则保持未开始。"""
        was_active = self._active
        last_bpm = self._last_bpm
        self._events = []
        self._event_seq = 0
        self._recovery_pending = None
        self._recovery_last = None
        self._rhythm.clear()
        self._dir = 0
        self._anchor = None
        self._frozen_elapsed = 0.0
        self._has_session = was_active
        self._active = was_active
        if was_active:
            self._start_mono = float(mono)
            self._start_wall = float(wall)
            self._last_mono = None
            self._last_wall = float(wall)
            self._last_bpm = 0
            if 0 < last_bpm <= 260:
                self.prime_bpm(last_bpm)
        else:
            self._start_mono = None
            self._start_wall = float(wall)
            self._last_bpm = 0

    # ------------------------------------------------------------------
    def _finalize_leg(self, *, schedule_recovery: bool) -> None:
        t = self._t
        delta = abs(int(self._ext_b) - int(self._b0))
        dur = max(0.0, float(self._ext_t) - float(self._t0))
        if delta < t.min_change_bpm or dur <= 0.0:
            return
        speed = delta * 60.0 / dur
        kind = "rise" if self._ext_b > self._b0 else "fall"
        slow = speed < float(t.slow_bpm_per_min) - 1e-9
        self._event_seq += 1
        ev = HumanEvent(
            index=self._event_seq,
            ts=float(self._ext_wall or self._last_wall),
            kind=kind,
            from_bpm=int(self._b0),
            to_bpm=int(self._ext_b),
            delta_bpm=delta,
            duration_s=round(dur, 3),
            speed_bpm_per_min=round(speed, 3),
            slow=slow,
        )
        self._events.append(ev)
        if len(self._events) > 200:
            self._events = self._events[-200:]
        if kind == "rise" and schedule_recovery:
            self._recovery_pending = {
                "peak_t": float(self._ext_t),
                "peak_bpm": int(self._ext_b),
                "peak_wall": float(self._ext_wall or self._last_wall),
                "due": float(self._ext_t) + float(t.hrr_window_s),
            }

    def _start_leg_from_anchor(self, direction: int, mono: float, wall: float, bpm: int) -> None:
        anchor = self._anchor
        if anchor is None:
            return
        self._dir = direction
        self._t0, self._t0_wall, self._b0 = anchor
        self._ext_t, self._ext_wall, self._ext_b = mono, wall, bpm

    def add_sample(self, mono: float, wall: float, bpm: int) -> None:
        """输入一个心率样本（mono 为单调秒，wall 为墙钟秒）。"""
        try:
            bpm_i = int(round(float(bpm)))
        except (TypeError, ValueError):
            return
        if not (0 < bpm_i <= 260):
            return
        mono = float(mono)
        wall = float(wall)

        if not self._active:
            self._last_mono = mono
            self._last_wall = wall
            self._last_bpm = bpm_i
            return

        # 采样中断过久：旧变化段与待结算恢复均失效，从当前样本重新建立基线。
        if self._last_mono is not None and mono - self._last_mono > float(self._t.gap_reset_s):
            self._anchor = (mono, wall, bpm_i)
            self._dir = 0
            self._recovery_pending = None

        # 先结算已经到达 60 秒观察点的恢复比对（使用本次最新心率）。
        pending = self._recovery_pending
        if pending is not None and mono >= float(pending["due"]):
            peak_bpm = int(pending["peak_bpm"])
            drop = peak_bpm - bpm_i
            elapsed = max(0.0, mono - float(pending["peak_t"]))
            t = self._t
            if drop >= int(t.normal_speed_bpm_per_min):
                status = "normal"
            elif drop < int(t.slow_bpm_per_min):
                status = "slow"
            else:
                status = "borderline"
            self._recovery_last = RecoveryResult(
                peak_bpm=peak_bpm, recovery_bpm=bpm_i, drop_bpm=drop,
                elapsed_s=round(elapsed, 2), status=status,
            )
            self._recovery_pending = None

        self._last_mono = mono
        self._last_wall = wall
        self._last_bpm = bpm_i
        self._rhythm.append((mono, bpm_i))
        cutoff = mono - float(self._t.flat_s)
        while self._rhythm and self._rhythm[0][0] < cutoff:
            self._rhythm.popleft()

        if self._anchor is None:
            self._anchor = (mono, wall, bpm_i)
            return

        t = self._t
        rev = int(t.reversal_bpm)
        if self._dir == 0:
            # 平缓基线超时后向前滚动，避免把长时间自然漂移算作一次急剧变化。
            if mono - float(self._anchor[0]) > float(t.seed_window_s):
                self._anchor = (mono, wall, bpm_i)
                return
            diff = bpm_i - int(self._anchor[2])
            if diff >= rev:
                self._start_leg_from_anchor(+1, mono, wall, bpm_i)
            elif diff <= -rev:
                self._start_leg_from_anchor(-1, mono, wall, bpm_i)
            return

        if self._dir > 0:
            if bpm_i > self._ext_b:
                self._ext_t, self._ext_wall, self._ext_b = mono, wall, bpm_i
            if self._ext_b - bpm_i >= rev:
                peak_t, peak_wall, peak_b = self._ext_t, self._ext_wall, self._ext_b
                self._finalize_leg(schedule_recovery=True)
                # 转向：从峰值开始新的下降段
                self._dir = -1
                self._t0, self._t0_wall, self._b0 = peak_t, peak_wall, peak_b
                self._ext_t, self._ext_wall, self._ext_b = mono, wall, bpm_i
            return

        if self._dir < 0:
            if bpm_i < self._ext_b:
                self._ext_t, self._ext_wall, self._ext_b = mono, wall, bpm_i
            if bpm_i - self._ext_b >= rev:
                trough_t, trough_wall, trough_b = self._ext_t, self._ext_wall, self._ext_b
                self._finalize_leg(schedule_recovery=False)
                # 转向：从谷值开始新的上升段
                self._dir = +1
                self._t0, self._t0_wall, self._b0 = trough_t, trough_wall, trough_b
                self._ext_t, self._ext_wall, self._ext_b = mono, wall, bpm_i

    # ------------------------------------------------------------------
    def snapshot(self, *, now_mono: float | None = None) -> HumanSnapshot:
        t = self._t
        if self._active:
            if now_mono is not None:
                ref = float(now_mono)
            elif self._last_mono is not None:
                ref = float(self._last_mono)
            elif self._start_mono is not None:
                ref = float(self._start_mono)
            else:
                ref = time.monotonic()
            elapsed = max(0.0, ref - float(self._start_mono)) if self._start_mono is not None else 0.0
        else:
            ref = float(self._last_mono) if self._last_mono is not None else 0.0
            elapsed = float(self._frozen_elapsed)

        current_bpm = int(self._last_bpm) if 0 < self._last_bpm <= 260 else 0

        # 当前未完成变化段的实时速度（只在该段幅度达到阈值后参与判定）
        live_dir = ""
        live_delta = 0
        live_speed: float | None = None
        live_slow = False
        if self._active and self._dir != 0:
            live_dir = "rise" if self._dir > 0 else "fall"
            live_delta = abs(int(self._ext_b) - int(self._b0))
            live_dur = max(0.0, float(self._ext_t) - float(self._t0))
            if live_dur > 0.0:
                live_speed = live_delta * 60.0 / live_dur
            if live_delta >= int(t.min_change_bpm) and live_speed is not None:
                live_slow = live_speed < float(t.slow_bpm_per_min) - 1e-9

        completed_slow = sum(1 for e in self._events if e.slow)
        completed_normal = sum(1 for e in self._events if not e.slow)
        slow_count = completed_slow + (1 if live_slow else 0)
        normal_count = completed_normal
        total_count = len(self._events)

        last_rise = next((e.speed_bpm_per_min for e in reversed(self._events) if e.kind == "rise"), None)
        last_fall = next((e.speed_bpm_per_min for e in reversed(self._events) if e.kind == "fall"), None)

        if current_bpm <= 0:
            resting_state = "waiting"
        elif current_bpm < int(t.resting_low_bpm):
            resting_state = "low"
        elif current_bpm > int(t.resting_high_bpm):
            resting_state = "high"
        else:
            resting_state = "normal"

        # 一分钟恢复状态：新的待测峰值优先显示，同时保留上一轮结果供综合判定
        hrr_status = "waiting"
        hrr_peak = 0
        hrr_drop: int | None = None
        hrr_recovery = 0
        hrr_elapsed = 0.0
        hrr_pending_s = 0.0
        pending = self._recovery_pending
        if self._active and pending is not None:
            hrr_status = "pending"
            hrr_peak = int(pending["peak_bpm"])
            hrr_pending_s = max(0.0, float(pending["due"]) - ref)
            if self._recovery_last is not None:
                hrr_drop = self._recovery_last.drop_bpm
                hrr_elapsed = self._recovery_last.elapsed_s
        elif self._recovery_last is not None:
            rec = self._recovery_last
            hrr_status = rec.status
            hrr_peak = rec.peak_bpm
            hrr_drop = rec.drop_bpm
            hrr_recovery = rec.recovery_bpm
            hrr_elapsed = rec.elapsed_s

        # 节律自然度：需要连续采样满时间窗且样本数足够
        span = 0.0
        if self._has_session and self._start_mono is not None and self._last_mono is not None:
            span = max(0.0, float(self._last_mono) - float(self._start_mono))
        rhythm_ready = (self._has_session and span >= float(t.flat_s) - 1e-6
                        and len(self._rhythm) >= int(t.min_rhythm_samples))
        rhythm_flat = False
        rhythm_range = 0
        if rhythm_ready:
            vals = [b for _, b in self._rhythm]
            rhythm_range = max(vals) - min(vals)
            rhythm_flat = rhythm_range <= int(t.flat_range_bpm)

        # 综合判定
        reasons: list[str] = []
        if completed_slow > 0:
            reasons.append(f"检测到 {completed_slow} 次变化速度远低于正常人类")
        if live_slow:
            dir_label = "上升" if self._dir > 0 else "下降"
            speed_txt = f"{live_speed:.1f} BPM/分" if live_speed is not None else "过慢"
            reasons.append(f"当前{dir_label}速度 {speed_txt}，远低于正常人类")
        rec = self._recovery_last
        if rec is not None and rec.status == "slow":
            if rec.drop_bpm >= 0:
                reasons.append(f"峰值后 1 分钟仅下降 {rec.drop_bpm} BPM，远低于正常恢复标准")
            else:
                reasons.append("峰值后 1 分钟心率仍未回落，远低于正常恢复标准")
        if rhythm_flat:
            reasons.append(f"心率连续 {int(t.flat_s)} 秒峰谷差仅 {rhythm_range} BPM，节律过于机械")

        if reasons:
            verdict, verdict_key = "伪人", "fake"
            hint = reasons[0] + ("；另有其他异常" if len(reasons) > 1 else "")
        elif completed_normal > 0 or (rec is not None and rec.status == "normal"):
            verdict, verdict_key = "人类", "human"
            if completed_normal > 0:
                hint = f"心率升降速度符合正常人类范围（正常变化 {completed_normal} 次）"
            else:
                hint = "峰值后 1 分钟恢复幅度符合正常人类标准"
        elif self._active:
            verdict, verdict_key = "待测", "waiting"
            hint = f"观察中：需要一次 ≥{int(t.min_change_bpm)} BPM 的完整升降变化或 1 分钟恢复"
        elif self._has_session:
            verdict, verdict_key = "待测", "waiting"
            hint = "本场样本不足，未观察到可判定的完整变化"
        else:
            verdict, verdict_key = "未开始", "idle"
            hint = "点击下方「开始人类测试」开始实时比对"

        return HumanSnapshot(
            active=self._active,
            has_session=self._has_session,
            verdict=verdict,
            verdict_key=verdict_key,
            verdict_hint=hint,
            elapsed_s=round(elapsed, 2),
            current_bpm=current_bpm,
            slow_count=slow_count,
            normal_count=normal_count,
            total_count=total_count,
            events=tuple(self._events),
            last_rise_speed=last_rise,
            last_fall_speed=last_fall,
            live_direction=live_dir,
            live_delta_bpm=live_delta,
            live_speed_bpm_per_min=None if live_speed is None else round(live_speed, 2),
            live_slow=live_slow,
            min_change_bpm=int(t.min_change_bpm),
            slow_bpm_per_min=int(t.slow_bpm_per_min),
            normal_speed_bpm_per_min=int(t.normal_speed_bpm_per_min),
            reversal_bpm=int(t.reversal_bpm),
            flat_s=int(t.flat_s),
            flat_range_bpm=int(t.flat_range_bpm),
            resting_bpm=current_bpm,
            resting_state=resting_state,
            resting_low_bpm=int(t.resting_low_bpm),
            resting_high_bpm=int(t.resting_high_bpm),
            hrr_status=hrr_status,
            hrr_peak_bpm=hrr_peak,
            hrr_drop_bpm=hrr_drop,
            hrr_recovery_bpm=hrr_recovery,
            hrr_elapsed_s=hrr_elapsed,
            hrr_pending_s=round(hrr_pending_s, 2),
            rhythm_ready=rhythm_ready,
            rhythm_flat=rhythm_flat,
            rhythm_range_bpm=rhythm_range,
            rhythm_span_s=round(min(span, float(t.flat_s)) if rhythm_ready else span, 2),
        )