"""恐怖片模式：惊吓刺激计数与惊吓承受能力评估。

判定思路：
  · 以最近 ``rise_s`` 秒内的最低心率为参照，当前心率在短时间内相比参照猛然
    提升达到 ``delta_bpm``，记作一次惊吓刺激（猛然心率提升）；
  · 同一次惊吓会进入 ``cooldown_s`` 秒冷却并持续记录峰值，避免把一次持续
    心跳加速重复计数；冷却结束后若心率再次相对近期低点骤升，才计为下一次；
  · 猛烈提升次数越多，承受能力判定越弱；次数越少，承受能力越强。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass


# 承受能力档位：count 下限 → (评级, 说明, 强度档位 5 强 ~ 1 弱)
_TOLERANCE_BANDS: tuple[tuple[int, str, str, int], ...] = (
    (10, "弱", "频繁出现惊吓性心率骤升，很容易被吓到", 1),
    (6, "较弱", "多次因惊吓出现心率骤升，承受能力偏弱", 2),
    (3, "一般", "惊吓反应处于常见范围，承受能力普通", 3),
    (1, "较强", "只有少数几次猛然提升，心跳很快能稳住", 4),
    (0, "极强", "全程没有出现惊吓性心率骤升，稳如泰山", 5),
)


def tolerance_for_count(count: int) -> tuple[str, str, int]:
    """按惊吓次数给出（评级, 说明, 档位）：次数越多档位越低、承受能力越弱。"""
    c = max(0, int(count))
    for minimum, label, hint, level in _TOLERANCE_BANDS:
        if c >= minimum:
            return label, hint, level
    return "极强", _TOLERANCE_BANDS[-1][2], 5


@dataclass(frozen=True)
class HorrorTuning:
    delta_bpm: int = 15          # 相比近期低点猛然提升多少 BPM 记一次
    rise_s: float = 6.0          # 骤升判定窗口（秒）
    cooldown_s: float = 20.0     # 同一场惊吓的合并冷却（秒）


@dataclass(frozen=True)
class HorrorEvent:
    index: int
    ts: float
    mono: float
    from_bpm: int
    peak_bpm: int
    delta_bpm: int
    rise_s: float

    def to_dict(self) -> dict:
        return {
            "index": self.index, "ts": self.ts, "from_bpm": self.from_bpm,
            "peak_bpm": self.peak_bpm, "delta_bpm": self.delta_bpm,
            "rise_s": self.rise_s,
        }


@dataclass(frozen=True)
class HorrorSnapshot:
    active: bool = False
    count: int = 0
    tolerance_label: str = "未评估"
    tolerance_hint: str = "开始恐怖片模式后自动评估"
    tolerance_level: int = 0        # 0 未评估；1~5 由弱到强
    elapsed_s: float = 0.0
    current_bpm: int = 0
    peak_bpm: int = 0
    baseline_bpm: int = 0
    events: tuple[HorrorEvent, ...] = ()
    delta_bpm: int = 15
    rise_s: float = 6.0
    cooldown_s: float = 20.0
    summary_text: str = "未开始"


class HorrorDetector:
    """流式惊吓检测器。由 MonitorRuntime 在锁内调用；纯 Python，无 Qt 依赖。"""

    MAX_EVENTS = 200

    def __init__(self, tuning: HorrorTuning | None = None) -> None:
        self._tuning = tuning or HorrorTuning()
        self._active = False
        self._start_mono: float | None = None
        self._start_wall: float | None = None
        self._samples: deque[tuple[float, int]] = deque()
        self._events: list[HorrorEvent] = []
        self._cooldown_until = -1e18
        self._last_mono: float | None = None
        self._last_wall: float | None = None
        self._last_bpm = 0
        self._peak_bpm = 0
        self._frozen_elapsed = 0.0
        self._baseline_bpm = 0

    # ------------------------------------------------------------------
    @property
    def active(self) -> bool:
        return self._active

    @property
    def tuning(self) -> HorrorTuning:
        return self._tuning

    def configure(self, *, delta_bpm: int | float | None = None,
                  rise_s: float | None = None,
                  cooldown_s: float | None = None) -> HorrorTuning:
        cur = self._tuning
        self._tuning = HorrorTuning(
            delta_bpm=max(4, int(cur.delta_bpm if delta_bpm is None else delta_bpm)),
            rise_s=max(1.5, float(cur.rise_s if rise_s is None else rise_s)),
            cooldown_s=max(1.0, float(cur.cooldown_s if cooldown_s is None else cooldown_s)),
        )
        return self._tuning

    # ------------------------------------------------------------------
    def prime_bpm(self, bpm: int) -> None:
        """开始/重置时带入当前心率，避免窗口在收到下一拍前显示 0。"""
        bpm = int(bpm or 0)
        if bpm > 0:
            self._last_bpm = bpm
            self._peak_bpm = max(int(self._peak_bpm or 0), bpm)

    def start(self, mono: float | None = None, wall: float | None = None) -> None:
        self._active = True
        self._start_mono = mono
        self._start_wall = wall
        self._samples.clear()
        self._events.clear()
        self._cooldown_until = -1e18
        self._last_mono = mono
        self._last_wall = wall
        self._last_bpm = 0
        self._peak_bpm = 0
        self._frozen_elapsed = 0.0
        self._baseline_bpm = 0

    def stop(self, now_mono: float | None = None) -> None:
        if self._active:
            ref = now_mono if now_mono is not None else (
                self._last_mono if self._last_mono is not None else self._start_mono
            )
            self._frozen_elapsed = self._elapsed_locked(ref)
        self._active = False

    def reset(self, mono: float | None = None, wall: float | None = None) -> None:
        was_active = self._active
        self._events.clear()
        self._samples.clear()
        self._cooldown_until = -1e18
        self._peak_bpm = self._last_bpm if was_active else 0
        self._frozen_elapsed = 0.0
        self._baseline_bpm = 0
        if was_active:
            self._start_mono = mono
            self._start_wall = wall
        else:
            self._start_mono = None
            self._start_wall = None

    # ------------------------------------------------------------------
    def add_sample(self, mono: float, wall: float, bpm: int) -> HorrorEvent | None:
        """输入一条心率样本；若本次触发新的惊吓刺激则返回该事件。"""
        bpm = int(bpm)
        if bpm <= 0:
            return None
        mono = float(mono)
        wall = float(wall)
        self._last_mono = mono
        self._last_wall = wall
        self._last_bpm = bpm
        if not self._active:
            return None
        if self._start_mono is None:
            self._start_mono = mono
        if self._start_wall is None:
            self._start_wall = wall
        if bpm > self._peak_bpm:
            self._peak_bpm = bpm

        rise_s = self._tuning.rise_s
        keep_s = max(30.0, rise_s * 5.0)
        while self._samples and self._samples[0][0] < mono - keep_s:
            self._samples.popleft()
        self._samples.append((mono, bpm))

        recent = [(t, b) for t, b in self._samples if t >= mono - rise_s]
        if recent:
            self._baseline_bpm = min(b for _, b in recent)

        event: HorrorEvent | None = None
        if mono >= self._cooldown_until and len(recent) >= 2:
            min_t, min_b = min(recent, key=lambda x: x[1])
            delta = bpm - int(min_b)
            if delta >= self._tuning.delta_bpm and mono > min_t:
                idx = len(self._events) + 1
                event = HorrorEvent(
                    index=idx, ts=wall, mono=mono, from_bpm=int(min_b), peak_bpm=bpm,
                    delta_bpm=delta, rise_s=round(max(0.0, mono - min_t), 1),
                )
                self._events.append(event)
                if len(self._events) > self.MAX_EVENTS:
                    del self._events[:-self.MAX_EVENTS]
                self._cooldown_until = mono + self._tuning.cooldown_s
                self._baseline_bpm = int(min_b)
                return event

        # 同一次惊吓的后续峰值（冷却期间或余波内继续抬升）更新到最近一条记录
        if self._events and bpm > self._events[-1].peak_bpm and mono - self._events[-1].mono <= self._tuning.cooldown_s * 1.5:
            last = self._events[-1]
            self._events[-1] = HorrorEvent(
                index=last.index, ts=last.ts, mono=last.mono,
                from_bpm=last.from_bpm, peak_bpm=bpm,
                delta_bpm=max(last.delta_bpm, bpm - last.from_bpm),
                rise_s=round(max(last.rise_s, mono - (last.mono - last.rise_s)), 1),
            )
        return event

    # ------------------------------------------------------------------
    def _elapsed_locked(self, now_mono: float | None) -> float:
        if self._start_mono is None:
            return 0.0
        ref = now_mono if now_mono is not None else self._last_mono
        if ref is None:
            ref = self._start_mono
        return max(0.0, float(ref) - float(self._start_mono))

    def summary_text(self) -> str:
        count = len(self._events)
        if not self._active and count == 0:
            return "未开始"
        label, _hint, _level = tolerance_for_count(count)
        if self._active:
            return f"{count} 次惊吓 · 承受力{label}"
        return f"{count} 次惊吓 · 承受力{label}（已结束）"

    def snapshot(self, now_mono: float | None = None) -> HorrorSnapshot:
        count = len(self._events)
        elapsed = self._frozen_elapsed if not self._active else self._elapsed_locked(now_mono)
        if not self._active and count == 0:
            label, hint, level = "未评估", "开始恐怖片模式后自动评估", 0
        else:
            label, hint, level = tolerance_for_count(count)
        tuning = self._tuning
        return HorrorSnapshot(
            active=self._active, count=count,
            tolerance_label=label, tolerance_hint=hint, tolerance_level=level,
            elapsed_s=round(elapsed, 1), current_bpm=int(self._last_bpm or 0),
            peak_bpm=int(self._peak_bpm or 0), baseline_bpm=int(self._baseline_bpm or 0),
            events=tuple(self._events[-60:]), delta_bpm=tuning.delta_bpm,
            rise_s=tuning.rise_s, cooldown_s=tuning.cooldown_s,
            summary_text=self.summary_text(),
        )