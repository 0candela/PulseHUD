"""反击（功能 35）：心率仍合理却连续受挫时播放《反击(Counter Attack)》打气。

原功能名「一股强劲的音乐响起，你才是挑战者」保留在功能内部。
判定思路（纯 Python，无 Qt 依赖，由 MonitorRuntime 在锁内调用）：
  · 主动保护：用户每次在游戏里被击杀时点「记一次击杀」或按热键记录一次受挫；
  · 辅助识别：守护期间若心率在合理区间内短时间内急升达到阈值，也记一次「疑似破防」；
  · 在统计窗口内累计受挫次数达到阈值，且当前心率仍在合理区间（或未连接心率、
    手动测试）时触发反击：递增 trigger_serial，由界面播放反击音乐；
  · 触发后清空当前连败计数并进入冷却，重新累计满下一次仍可再次触发；
  · 心率偏高/偏低时仍记录事件但不计数，避免把运动后的正常心率波动误判为连败。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path

from .. import paths

TAGLINE = "一股强劲的音乐响起，你才是挑战者"
SONG_TITLE = "反击(Counter Attack)"
SONG_ARTIST = "Cynthia_祁言 / BUTON"
MUSIC_FILENAME = "反击(Counter Attack).mp3"
MUSIC_FOLDER = "特色"
# 曲目约 2 分 06 秒；MCI 单次播放用于界面计时收尾，避免一直显示“播放中”。
MUSIC_DURATION_S = 126.5


def counter_attack_music_path(root=None) -> Path | None:
    """定位用户数据目录里的反击音乐文件；找不到返回 None。"""
    base = paths.data_dir(root)
    candidates = (
        base / "音乐" / MUSIC_FOLDER / MUSIC_FILENAME,
        base / "音乐" / MUSIC_FILENAME,
        base / MUSIC_FILENAME,
    )
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


@dataclass(frozen=True)
class CounterAttackTuning:
    defeats_needed: int = 3       # 统计窗口内累计多少次受挫后触发
    window_s: float = 180.0       # 连败统计窗口（秒）
    hr_min: int = 50              # 心率合理区间下限
    hr_max: int = 125             # 心率合理区间上限
    cooldown_s: float = 45.0      # 触发后再次累计的冷却（秒）
    tilt_delta_bpm: int = 14      # 辅助识别：心率急升阈值
    tilt_rise_s: float = 8.0      # 辅助识别：急升判定窗口（秒）
    tilt_cooldown_s: float = 25.0  # 辅助识别：同一次波动合并冷却


@dataclass(frozen=True)
class CounterAttackEvent:
    index: int
    ts: float
    mono: float
    kind: str                     # defeat / tilt / trigger / rejected
    label: str
    bpm: int
    hr_ok: bool
    counted: bool
    detail: str

    def to_dict(self) -> dict:
        return {
            "index": self.index, "ts": self.ts, "mono": self.mono,
            "kind": self.kind, "label": self.label, "bpm": self.bpm,
            "hr_ok": self.hr_ok, "counted": self.counted, "detail": self.detail,
        }


@dataclass(frozen=True)
class CounterAttackSnapshot:
    enabled: bool = False
    active: bool = False
    defeat_count: int = 0
    recent_count: int = 0
    needed: int = 3
    window_s: float = 180.0
    current_bpm: int = 0
    hr_min: int = 50
    hr_max: int = 125
    hr_ok: bool = True
    hr_label: str = "未检测到心率"
    trigger_count: int = 0
    trigger_serial: int = 0
    last_trigger_ts: float = 0.0
    cooldown_remaining_s: float = 0.0
    events: tuple[CounterAttackEvent, ...] = ()
    summary_text: str = "已关闭"


class CounterAttackDetector:
    """流式「反击」检测器；会话状态只保存在本次运行内存。"""

    MAX_EVENTS = 200

    def __init__(self, tuning: CounterAttackTuning | None = None) -> None:
        self._tuning = tuning or CounterAttackTuning()
        self._active = False
        self._start_mono: float | None = None
        self._start_wall: float | None = None
        self._last_mono: float | None = None
        self._last_wall: float | None = None
        self._last_bpm = 0
        self._samples: deque[tuple[float, int]] = deque()
        self._streak: deque[tuple[float, str]] = deque()
        self._events: list[CounterAttackEvent] = []
        self._defeat_count = 0
        self._trigger_count = 0
        self._trigger_serial = 0
        self._last_trigger_ts = 0.0
        self._last_trigger_mono = -1e18
        self._cooldown_until = -1e18
        self._tilt_cooldown_until = -1e18

    # ------------------------------------------------------------------
    @property
    def active(self) -> bool:
        return self._active

    @property
    def tuning(self) -> CounterAttackTuning:
        return self._tuning

    def configure(
        self,
        *,
        defeats_needed: int | float | None = None,
        window_s: float | None = None,
        hr_min: int | float | None = None,
        hr_max: int | float | None = None,
        cooldown_s: float | None = None,
    ) -> CounterAttackTuning:
        cur = self._tuning
        low = int(cur.hr_min if hr_min is None else hr_min)
        high = int(cur.hr_max if hr_max is None else hr_max)
        low = max(30, min(120, low))
        high = max(70, min(200, high))
        if high <= low:
            high = min(200, low + 20)
        self._tuning = CounterAttackTuning(
            defeats_needed=max(2, int(cur.defeats_needed if defeats_needed is None else defeats_needed)),
            window_s=max(15.0, float(cur.window_s if window_s is None else window_s)),
            hr_min=low,
            hr_max=high,
            cooldown_s=max(5.0, float(cur.cooldown_s if cooldown_s is None else cooldown_s)),
            tilt_delta_bpm=cur.tilt_delta_bpm,
            tilt_rise_s=cur.tilt_rise_s,
            tilt_cooldown_s=cur.tilt_cooldown_s,
        )
        return self._tuning

    # ------------------------------------------------------------------
    def prime_bpm(self, bpm: int) -> None:
        bpm = int(bpm or 0)
        if bpm > 0:
            self._last_bpm = bpm

    def start(self, mono: float | None = None, wall: float | None = None, bpm: int = 0) -> None:
        self._active = True
        self._start_mono = mono
        self._start_wall = wall
        self._last_mono = mono
        self._last_wall = wall
        self._last_bpm = int(bpm or 0)
        self._samples.clear()
        self._streak.clear()
        self._events.clear()
        self._defeat_count = 0
        self._trigger_count = 0
        self._last_trigger_ts = 0.0
        self._last_trigger_mono = -1e18
        self._cooldown_until = -1e18
        self._tilt_cooldown_until = -1e18

    def stop(self, now_mono: float | None = None) -> None:
        if now_mono is not None:
            self._last_mono = float(now_mono)
        self._active = False

    def reset(self, mono: float | None = None, wall: float | None = None) -> None:
        self._events.clear()
        self._streak.clear()
        self._samples.clear()
        self._defeat_count = 0
        self._trigger_count = 0
        self._last_trigger_ts = 0.0
        self._last_trigger_mono = -1e18
        self._cooldown_until = -1e18
        self._tilt_cooldown_until = -1e18
        if self._active:
            self._start_mono = mono
            self._start_wall = wall
            self._last_mono = mono
            self._last_wall = wall

    # ------------------------------------------------------------------
    def _hr_ok(self, bpm: int) -> tuple[bool, str]:
        bpm = int(bpm or 0)
        if bpm <= 0:
            return True, "未检测到心率"
        if bpm < self._tuning.hr_min:
            return False, f"心率偏低（{bpm} < {self._tuning.hr_min}）"
        if bpm > self._tuning.hr_max:
            return False, f"心率偏高（{bpm} > {self._tuning.hr_max}）"
        return True, "心率合理"

    def _append_event(self, *, ts: float, mono: float, kind: str, label: str,
                      bpm: int, hr_ok: bool, counted: bool, detail: str) -> CounterAttackEvent:
        event = CounterAttackEvent(
            index=len(self._events) + 1, ts=float(ts), mono=float(mono),
            kind=kind, label=label, bpm=int(bpm or 0), hr_ok=bool(hr_ok),
            counted=bool(counted), detail=detail,
        )
        self._events.append(event)
        if len(self._events) > self.MAX_EVENTS:
            del self._events[:-self.MAX_EVENTS]
        return event

    def _prune_streak(self, now_mono: float) -> None:
        cutoff = float(now_mono) - self._tuning.window_s
        while self._streak and self._streak[0][0] < cutoff:
            self._streak.popleft()

    def _maybe_trigger(self, mono: float, wall: float, bpm: int, *, source: str) -> bool:
        if mono < self._cooldown_until:
            return False
        self._prune_streak(mono)
        if len(self._streak) < self._tuning.defeats_needed:
            return False
        self._streak.clear()
        self._trigger_count += 1
        self._trigger_serial += 1
        self._last_trigger_ts = float(wall)
        self._last_trigger_mono = float(mono)
        self._cooldown_until = float(mono) + self._tuning.cooldown_s
        if source == "manual":
            label = "手动反击"
            detail = f"立即播放《{SONG_TITLE}》· {SONG_ARTIST}"
        else:
            label = "反击触发 · 音乐响起"
            source_text = "连续被击杀" if source == "defeat" else "心率急升疑似破防"
            detail = f"{source_text}累计 {self._tuning.defeats_needed} 次且心率合理 · 播放《{SONG_TITLE}》"
        self._append_event(
            ts=wall, mono=mono, kind="trigger", label=label, bpm=bpm,
            hr_ok=True, counted=False, detail=detail,
        )
        return True

    # ------------------------------------------------------------------
    def add_sample(self, mono: float, wall: float, bpm: int) -> bool:
        """喂入一条心率样本；若辅助识别触发反击返回 True。"""
        bpm = int(bpm or 0)
        if bpm <= 0:
            return False
        mono = float(mono)
        wall = float(wall)
        self._last_mono = mono
        self._last_wall = wall
        self._last_bpm = bpm
        if not self._active:
            return False
        if self._start_mono is None:
            self._start_mono = mono
        if self._start_wall is None:
            self._start_wall = wall

        keep_s = max(30.0, self._tuning.tilt_rise_s * 4.0)
        while self._samples and self._samples[0][0] < mono - keep_s:
            self._samples.popleft()
        self._samples.append((mono, bpm))

        hr_ok, _hr_label = self._hr_ok(bpm)
        if not hr_ok or mono < self._tilt_cooldown_until:
            return False
        recent = [(t, b) for t, b in self._samples if t >= mono - self._tuning.tilt_rise_s]
        if len(recent) < 2:
            return False
        min_t, min_b = min(recent, key=lambda x: x[1])
        delta = bpm - int(min_b)
        if delta < self._tuning.tilt_delta_bpm or mono <= min_t:
            return False
        self._tilt_cooldown_until = mono + self._tuning.tilt_cooldown_s
        self._prune_streak(mono)
        self._streak.append((mono, "tilt"))
        count = len(self._streak)
        self._append_event(
            ts=wall, mono=mono, kind="tilt", label="心率骤升（疑似破防）", bpm=bpm,
            hr_ok=True, counted=True,
            detail=f"{int(min_b)} → {bpm} BPM（+{delta}）· 计入 {count}/{self._tuning.defeats_needed}",
        )
        return self._maybe_trigger(mono, wall, bpm, source="tilt")

    def record_defeat(self, mono: float, wall: float, bpm: int) -> bool:
        """记录一次被击杀/受挫；若达到阈值触发反击返回 True。"""
        mono = float(mono)
        wall = float(wall)
        bpm = int(bpm or 0)
        self._last_mono = mono
        self._last_wall = wall
        if bpm > 0:
            self._last_bpm = bpm
        else:
            bpm = int(self._last_bpm or 0)
        hr_ok, hr_label = self._hr_ok(bpm)
        if not self._active:
            return False
        if not hr_ok:
            self._append_event(
                ts=wall, mono=mono, kind="rejected", label="被击杀 · 未计数",
                bpm=bpm, hr_ok=False, counted=False,
                detail=f"{hr_label} · 心率不在合理区间，本次不计入连败",
            )
            return False
        self._defeat_count += 1
        self._prune_streak(mono)
        self._streak.append((mono, "defeat"))
        count = len(self._streak)
        bpm_text = f"{bpm} BPM" if bpm > 0 else "未连接心率（手动测试）"
        self._append_event(
            ts=wall, mono=mono, kind="defeat", label="被敌击杀", bpm=bpm,
            hr_ok=True, counted=True,
            detail=f"{bpm_text} · 连败 {count}/{self._tuning.defeats_needed} · 窗口 {int(self._tuning.window_s)} 秒",
        )
        return self._maybe_trigger(mono, wall, bpm, source="defeat")

    def force_trigger(self, mono: float, wall: float, bpm: int | None = None) -> None:
        """手动立即反击：不要求连败次数与心率区间，直接触发一次音乐。"""
        mono = float(mono)
        wall = float(wall)
        if bpm is None:
            bpm = int(self._last_bpm or 0)
        self._last_mono = mono
        self._last_wall = wall
        if int(bpm or 0) > 0:
            self._last_bpm = int(bpm)
        self._cooldown_until = mono + min(10.0, self._tuning.cooldown_s)
        self._trigger_count += 1
        self._trigger_serial += 1
        self._last_trigger_ts = wall
        self._last_trigger_mono = mono
        self._append_event(
            ts=wall, mono=mono, kind="trigger", label="手动反击", bpm=int(bpm or 0),
            hr_ok=True, counted=False,
            detail=f"立即播放《{SONG_TITLE}》· {SONG_ARTIST}",
        )

    # ------------------------------------------------------------------
    def summary_text(self, *, enabled: bool = True, now_mono: float | None = None) -> str:
        if not enabled:
            return "已关闭"
        if not self._active:
            if self._trigger_count > 0:
                return f"待机 · 已触发 {self._trigger_count} 次"
            return "待机 · 点击开始守护"
        ref = now_mono if now_mono is not None else self._last_mono
        if ref is not None:
            self._prune_streak(float(ref))
        recent = len(self._streak)
        if recent > 0:
            return f"守护中 · 连败 {recent}/{self._tuning.defeats_needed}"
        if (self._trigger_count > 0 and ref is not None
                and float(ref) - self._last_trigger_mono < 12.0):
            return "反击中 · 音乐响起"
        hr_ok, _label = self._hr_ok(self._last_bpm)
        return "守护中 · 等心率合理" if not hr_ok else "守护中 · 待命"

    def snapshot(self, now_mono: float | None = None, *, enabled: bool = True) -> CounterAttackSnapshot:
        ref = now_mono if now_mono is not None else self._last_mono
        if self._active and ref is not None:
            self._prune_streak(float(ref))
        bpm = int(self._last_bpm or 0)
        hr_ok, hr_label = self._hr_ok(bpm)
        cooldown = 0.0
        if self._active and ref is not None:
            cooldown = max(0.0, self._cooldown_until - float(ref))
        tuning = self._tuning
        return CounterAttackSnapshot(
            enabled=bool(enabled),
            active=bool(self._active),
            defeat_count=self._defeat_count,
            recent_count=len(self._streak),
            needed=tuning.defeats_needed,
            window_s=tuning.window_s,
            current_bpm=bpm,
            hr_min=tuning.hr_min,
            hr_max=tuning.hr_max,
            hr_ok=bool(hr_ok),
            hr_label=hr_label,
            trigger_count=self._trigger_count,
            trigger_serial=self._trigger_serial,
            last_trigger_ts=self._last_trigger_ts,
            cooldown_remaining_s=round(cooldown, 1),
            events=tuple(self._events[-60:]),
            summary_text=self.summary_text(enabled=enabled, now_mono=ref),
        )