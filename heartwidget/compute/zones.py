"""心率五档区间——界面阈值与 C# V17 的 ZoneIndex 完全一致。

巡航 <60、同调 <100、过载 <140、临界 <169、爆星 ≥169
预设演示/缩略图心率：45 / 86 / 118 / 152 / 175

区间音乐单独使用 `music_zone_index`：第三档「过载」从 120 BPM 开始触发
（60~119 同调、120~139 过载），界面档位名/配色/主线阈值保持不变。
"""

from __future__ import annotations

ZONE_NAMES: tuple[str, ...] = ("巡航", "同调", "过载", "临界", "爆星")
ZONE_PRESETS: tuple[int, ...] = (45, 86, 118, 152, 175)
ZONE_BOUNDS: tuple[int, ...] = (60, 100, 140, 169)
ZONE_COLORS: tuple[str, ...] = ("#38A8FF", "#38E8A0", "#FFD640", "#FF9030", "#FF4060")

# 仅区间音乐使用：第三档门槛 120（其余与界面阈值一致）
MUSIC_ZONE_BOUNDS: tuple[int, ...] = (60, 120, 140, 169)
# 设置页「预览」驱动音乐时使用的演示心率：界面仍显示 118（过载），音频按 120 命中过载档
MUSIC_ZONE_PRESETS: tuple[int, ...] = (45, 86, 120, 152, 175)


def zone_index(bpm: int) -> int:
    """心率 → 界面档位下标 0..4（bpm<=0 视为 0）。"""
    v = int(bpm)
    if v < 60:
        return 0
    if v < 100:
        return 1
    if v < 140:
        return 2
    if v < 169:
        return 3
    return 4


def music_zone_index(bpm: int) -> int:
    """心率 → 区间音乐档位下标 0..4；第三档「过载」从 120 BPM 才触发。"""
    v = int(bpm)
    if v < MUSIC_ZONE_BOUNDS[0]:
        return 0
    if v < MUSIC_ZONE_BOUNDS[1]:
        return 1
    if v < MUSIC_ZONE_BOUNDS[2]:
        return 2
    if v < MUSIC_ZONE_BOUNDS[3]:
        return 3
    return 4