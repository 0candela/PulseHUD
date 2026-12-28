"""双模式状态判定（v0.1 规则，阈值集中在此，便于迭代调整）。

mode = "zone"：按心率五档直接输出状态名（巡航/同调/过载/临界/爆星）——与主界面一致；
mode = "hrv"：按近似 RMSSD 判定自主神经负荷倾向：恢复 ≥60 / 平衡 35~60 / 紧张 20~35 / 过载 <20，
              样本不足时输出“采集中”。
"""

from __future__ import annotations

from dataclasses import dataclass

from .hrv import HRVMetrics
from .zones import ZONE_NAMES, zone_index

STATE_MODE_ZONE = "zone"
STATE_MODE_HRV = "hrv"

HRV_RECOVERY_MIN = 60.0
HRV_BALANCED_MIN = 35.0
HRV_TENSE_MIN = 20.0


@dataclass(frozen=True)
class ComputeState:
    zone: int
    zone_name: str
    label: str          # 当前模式下的状态文字
    mode: str
    hrv: HRVMetrics


def hrv_label(hrv: HRVMetrics) -> str:
    if not hrv.ready:
        return "采集中"
    if hrv.rmssd >= HRV_RECOVERY_MIN:
        return "恢复"
    if hrv.rmssd >= HRV_BALANCED_MIN:
        return "平衡"
    if hrv.rmssd >= HRV_TENSE_MIN:
        return "紧张"
    return "过载"


def evaluate(mode: str, bpm: int, hrv: HRVMetrics, zone_names: tuple[str, ...] = ZONE_NAMES) -> ComputeState:
    zi = zone_index(int(bpm)) if int(bpm) > 0 else 0
    zname = zone_names[zi] if zi < len(zone_names) else ZONE_NAMES[zi]
    if mode == STATE_MODE_HRV:
        label = hrv_label(hrv)
    else:
        label = zname
    return ComputeState(zone=zi, zone_name=zname, label=label, mode=mode, hrv=hrv)