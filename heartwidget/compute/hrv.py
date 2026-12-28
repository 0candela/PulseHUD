"""HRV 指标（numpy 加速）。

数据来源分两档，自动择优：
  1) 真实 RR 间期：若设备在 0x2A37 通知里带了 RR 字段（flags bit4，例如部分手表/胸带），
     直接用这些 RR 间期计算 SDNN / RMSSD / pNN50 —— 这是真正的 HRV；
  2) 近似算法：小米手环 10、OPPO Watch 3 等只广播 BPM 的设备通常不带 RR，此时把
     BPM 序列线性插值重采样到 4Hz → RR = 60000 / BPM → 对最近窗口求指标（仅作趋势参考，非医学级）。

指标：SDNN、RMSSD、pNN50（相邻 RR 差值 > 50ms 的占比，%）。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class HRVMetrics:
    ready: bool = False
    rmssd: float = 0.0
    sdnn: float = 0.0
    pnn50: float = 0.0
    beats: int = 0
    mean_bpm: float = 0.0
    from_rr: bool = False       # True=来自设备真实 RR 间期；False=BPM 插值近似


def metrics_from_rr(rr: np.ndarray) -> tuple[float, float, float]:
    """从 RR 间期（毫秒）计算未舍入的 (RMSSD, SDNN, pNN50)。"""
    diffs = np.diff(rr)
    sdnn = float(np.std(rr, ddof=1)) if rr.size > 1 else 0.0
    rmssd = float(np.sqrt(np.mean(diffs * diffs))) if diffs.size else 0.0
    pnn50 = float(np.mean(np.abs(diffs) > 50.0) * 100.0) if diffs.size else 0.0
    return rmssd, sdnn, pnn50


class HRVCalculator:
    def __init__(self, window_s: float = 120.0, fs: float = 4.0, min_samples: int = 10) -> None:
        self._window_s = float(window_s)
        self._fs = float(fs)
        self._min_samples = int(min_samples)
        self._t: list[float] = []
        self._b: list[int] = []
        self._rr_t: list[float] = []
        self._rr_v: list[float] = []

    def reset(self) -> None:
        self._t.clear()
        self._b.clear()
        self._rr_t.clear()
        self._rr_v.clear()

    def add(self, mono: float, bpm: int, rr_intervals_ms=()) -> None:
        if bpm <= 0 and not rr_intervals_ms:
            return
        mono = float(mono)
        if bpm > 0:
            self._t.append(mono)
            self._b.append(int(bpm))
        # 真实 RR 间期：从当前时刻向前回推每个心搏的时间
        cursor = mono
        for rr in reversed(tuple(rr_intervals_ms or ())):
            try:
                rv = float(rr)
            except (TypeError, ValueError):
                continue
            if 250.0 <= rv <= 2500.0:
                self._rr_t.append(cursor)
                self._rr_v.append(rv)
                cursor -= rv / 1000.0
        cutoff = mono - self._window_s
        self._trim(cutoff)

    def _trim(self, cutoff: float) -> None:
        def _drop(times: list[float]) -> int:
            drop = 0
            while drop < len(times) - 2 and times[drop] < cutoff:
                drop += 1
            return drop

        d = _drop(self._t)
        if d:
            del self._t[:d]
            del self._b[:d]
        d = _drop(self._rr_t)
        if d:
            del self._rr_t[:d]
            del self._rr_v[:d]

    @staticmethod
    def _metrics_from_rr(rr: np.ndarray) -> tuple[float, float, float]:
        return metrics_from_rr(rr)

    def compute(self) -> HRVMetrics:
        # —— 优先：真实 RR 间期 ——
        rr_n = len(self._rr_v)
        if rr_n >= 4:
            rr = np.asarray(self._rr_v, dtype=np.float64)
            rmssd, sdnn, pnn50 = self._metrics_from_rr(rr)
            mean_rr = float(np.mean(rr))
            return HRVMetrics(
                ready=True,
                rmssd=round(rmssd, 2),
                sdnn=round(sdnn, 2),
                pnn50=round(pnn50, 1),
                beats=rr_n,
                mean_bpm=round(60000.0 / mean_rr, 1) if mean_rr > 0 else 0.0,
                from_rr=True,
            )
        # —— 退化：BPM 插值近似 ——
        n = len(self._b)
        if n < self._min_samples:
            return HRVMetrics(ready=False, beats=n)
        t = np.asarray(self._t, dtype=np.float64)
        b = np.asarray(self._b, dtype=np.float64)
        span = float(t[-1] - t[0])
        if span <= 0:
            return HRVMetrics(ready=False, beats=n)
        grid = np.arange(t[0], t[-1] + 1.0 / self._fs, 1.0 / self._fs)
        if grid.size > 20000:  # 安全上限
            grid = grid[-20000:]
        bpm_i = np.interp(grid, t, b)
        rr = 60000.0 / np.clip(bpm_i, 25.0, 230.0)
        rmssd, sdnn, pnn50 = self._metrics_from_rr(rr)
        return HRVMetrics(
            ready=True,
            rmssd=round(rmssd, 2),
            sdnn=round(sdnn, 2),
            pnn50=round(pnn50, 1),
            beats=n,
            mean_bpm=round(float(np.mean(b)), 1),
            from_rr=False,
        )