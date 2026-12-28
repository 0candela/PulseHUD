"""实时窗口指标、LF/HF 频谱与呼吸率纯计算。

只依赖 NumPy：窗口数据、功能开关和参数读取均由调用方处理。
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

BpmSample = tuple[float, float, int]
RrSample = tuple[float, float]
LivePoint = tuple[float, float]

__all__ = [
    "window_rr",
    "window_indicator",
    "spectral_series",
    "spectral_ratio",
    "respiration_rate",
]


def window_rr(
    mono: float,
    window_s: float,
    bpm: Sequence[BpmSample],
    rr_real: Sequence[RrSample],
) -> tuple[list[LivePoint], bool]:
    cutoff = mono - window_s
    real = [(t, v) for t, v in rr_real if t >= cutoff]
    if len(real) >= 4:
        return real, False
    pseudo = [(t, 60000.0 / max(20, b)) for t, _, b in bpm if t >= cutoff]
    return [(t, b) for t, b in pseudo], True


def window_indicator(
    mono: float,
    window_s: float,
    kind: str,
    bpm: Sequence[BpmSample],
    rr_real: Sequence[RrSample],
) -> tuple[float | None, bool]:
    pts, approx = window_rr(mono, window_s, bpm, rr_real)
    if len(pts) < 4:
        return None, approx
    rr = np.asarray([v for _, v in pts], dtype=np.float64)
    if kind == "rmssd":
        diff = np.diff(rr)
        return (round(float(np.sqrt(np.mean(diff * diff))), 1), approx)
    if kind == "pnn50":
        diff = np.diff(rr)
        return (round(float(np.mean(np.abs(diff) > 50.0) * 100.0), 1), approx)
    if kind == "sdnn":
        return (round(float(np.std(rr, ddof=1)) if rr.size > 1 else 0.0, 1), approx)
    return None, approx


def spectral_series(
    mono: float,
    window_s: float,
    bpm: Sequence[BpmSample],
    rr_real: Sequence[RrSample],
) -> tuple[np.ndarray, np.ndarray, bool] | None:
    cutoff = mono - window_s
    real = [(t, v) for t, v in rr_real if t >= cutoff]
    if len(real) >= 30 and (real[-1][0] - real[0][0]) >= 60.0:
        pts, approx = real, False
    else:
        pts = [(t, 60000.0 / max(20, b)) for t, _, b in bpm if t >= cutoff]
        approx = True
    if len(pts) < 12 or (pts[-1][0] - pts[0][0]) < 30.0:
        return None
    ts = np.asarray([t for t, _ in pts], dtype=np.float64)
    vals = np.asarray([v for _, v in pts], dtype=np.float64)
    order = np.argsort(ts)
    ts, vals = ts[order], vals[order]
    span = float(ts[-1] - ts[0])
    if span <= 0:
        return None
    fs = 4.0
    grid = np.arange(ts[0], ts[-1] + 1.0 / fs, 1.0 / fs)
    if grid.size < 16:
        return None
    interp = np.interp(grid, ts, vals)
    return grid, interp, approx


def spectral_ratio(
    mono: float,
    window_s: float,
    bpm: Sequence[BpmSample],
    rr_real: Sequence[RrSample],
) -> tuple[float | None, bool]:
    series = spectral_series(mono, window_s, bpm, rr_real)
    if series is None:
        return None, True
    grid, interp, approx = series
    span = float(grid[-1] - grid[0])
    if span < 60.0:
        return None, approx
    fs = 4.0
    x = interp - float(np.mean(interp))
    # 简单 Welch：64 秒分段、50% 重叠，频率分辨率约 0.0156Hz
    seg_len = min(256, max(64, int(64 * fs)))
    step = max(1, seg_len // 2)
    if x.size < seg_len:
        seg_len = x.size
        step = seg_len
    win = np.hanning(seg_len)
    psd = None
    freqs = None
    starts = list(range(0, max(1, x.size - seg_len + 1), step))
    for st in starts:
        seg = x[st:st + seg_len]
        if seg.size < 16:
            continue
        seg = seg * win[:seg.size]
        spec = np.fft.rfft(seg)
        power = (np.abs(spec) ** 2) / max(1, seg.size)
        if psd is None:
            psd = power
            freqs = np.fft.rfftfreq(seg.size, d=1.0 / fs)
    if psd is None or freqs is None:
        return None, approx
    lf_mask = (freqs >= 0.04) & (freqs < 0.15)
    hf_mask = (freqs >= 0.15) & (freqs <= 0.40)
    lf = float(np.sum(psd[lf_mask]))
    hf = float(np.sum(psd[hf_mask]))
    if hf <= 1e-12 or not np.isfinite(hf) or not np.isfinite(lf):
        return None, approx
    ratio = lf / hf
    if not np.isfinite(ratio):
        return None, approx
    return round(ratio, 2), approx


def respiration_rate(
    mono: float,
    window_s: float,
    bpm: Sequence[BpmSample],
    rr_real: Sequence[RrSample],
) -> tuple[float | None, bool]:
    series = spectral_series(mono, window_s, bpm, rr_real)
    if series is None:
        return None, True
    grid, interp, approx = series
    if float(grid[-1] - grid[0]) < 30.0:
        return None, approx
    x = interp - float(np.mean(interp))
    if x.size < 16:
        return None, approx
    win = np.hanning(x.size)
    spec = np.abs(np.fft.rfft(x * win)) ** 2
    freqs = np.fft.rfftfreq(x.size, d=0.25)
    mask = (freqs >= 0.08) & (freqs <= 0.50)
    if not np.any(mask):
        return None, approx
    idx = np.argmax(spec[mask])
    peak = float(freqs[mask][idx])
    rate = peak * 60.0
    if not (4.0 <= rate <= 40.0) or not np.isfinite(rate):
        return None, approx
    return round(rate, 1), approx