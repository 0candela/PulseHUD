"""中层：计算线程（numpy 加速）。

  zones.py   五档心率区间阈值 / 预设心率 / 档位颜色（与 C# ZoneIndex 一致）
  hrv.py     HRV 指标：SDNN / RMSSD / pNN50（BPM 序列插值近似，滑动窗口）
  state.py   双模式状态判定（"zone" 心率区间模式 / "hrv" 自主神经负荷模式）
  worker.py  ComputeWorker 独立计算线程：消费底层 HeartRateEvent → 产出 ComputeState
"""

from .focus import focus_score
from .hrv import HRVCalculator, HRVMetrics, metrics_from_rr
from .live import (
    respiration_rate, spectral_ratio, spectral_series, window_indicator, window_rr,
)
from .state import ComputeState, STATE_MODE_HRV, STATE_MODE_ZONE, evaluate, hrv_label
from .worker import ComputeWorker
from .zones import (
    MUSIC_ZONE_BOUNDS, MUSIC_ZONE_PRESETS, ZONE_BOUNDS, ZONE_COLORS, ZONE_NAMES, ZONE_PRESETS,
    music_zone_index, zone_index,
)

__all__ = [
    "ComputeState", "ComputeWorker", "HRVCalculator", "HRVMetrics",
    "metrics_from_rr", "focus_score",
    "window_rr", "window_indicator", "spectral_series", "spectral_ratio", "respiration_rate",
    "STATE_MODE_HRV", "STATE_MODE_ZONE",
    "MUSIC_ZONE_BOUNDS", "MUSIC_ZONE_PRESETS", "ZONE_BOUNDS", "ZONE_COLORS", "ZONE_NAMES", "ZONE_PRESETS",
    "evaluate", "hrv_label", "music_zone_index", "zone_index",
]