"""专注评分纯计算。

只依赖 NumPy：60 秒窗口样本由调用方传入。
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

BpmSample = tuple[float, float, int]

__all__ = ["focus_score"]


def focus_score(
    mono: float,
    bpm: Sequence[BpmSample],
    rmssd: float | None = None,
) -> float | None:
    cutoff = mono - 60.0
    vals = [b for t, _, b in bpm if t >= cutoff]
    if len(vals) < 4:
        return None
    arr = np.asarray(vals, dtype=np.float64)
    std = float(np.std(arr))
    mean = float(np.mean(arr))
    stability = max(0.0, 100.0 - min(100.0, std * 12.0))
    calm = max(0.0, 100.0 - max(0.0, mean - 95.0) * 0.9 - max(0.0, 55.0 - mean) * 0.8)
    if rmssd is not None:
        hrv_score = max(0.0, 100.0 - abs(rmssd - 55.0) * 1.2)
        score = 0.65 * stability + 0.25 * calm + 0.10 * hrv_score
    else:
        score = 0.72 * stability + 0.28 * calm
    return round(max(0.0, min(100.0, score)), 1)