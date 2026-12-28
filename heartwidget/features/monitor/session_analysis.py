"""单局判定与高光选择的纯策略函数。

只做确定性计算，不持有状态，不依赖 Runtime、MonitorState、Writer、
HealthStore、FeatureStore、时钟、文件、数据库、锁或通知。参数读取、
锁、持久化与调用顺序仍由 MonitorRuntime 负责。
"""

from __future__ import annotations

import numpy as np


def session_verdict(avg_bpm: float, baseline: dict, min_days: int) -> str:
    if baseline and int(baseline.get("days") or 0) >= max(1, int(min_days)) and baseline.get("avg_bpm"):
        delta = avg_bpm - float(baseline["avg_bpm"])
        if delta > 25:
            return "高负荷 · 注意休息"
        if delta > 10:
            return "兴奋 · 较高负荷"
        if delta < -5:
            return "轻松 · 状态平稳"
        return "稳定 · 状态良好"
    if avg_bpm <= 0:
        return "数据不足"
    if avg_bpm < 80:
        return "平稳"
    if avg_bpm <= 110:
        return "投入"
    return "高负荷"


def pick_session_highlights(samples: list[tuple[float, int]], baseline: dict,
                            min_days: int, *, delta_bpm: float,
                            gap_s: float) -> list[dict]:
    bpms = [int(b) for _, b in samples if int(b) > 0]
    if not bpms:
        return []
    base_rest = float(baseline.get("avg_bpm") or 0) if int(baseline.get("days") or 0) >= int(min_days) else 0.0
    p90 = float(np.percentile(bpms, 90)) if len(bpms) >= 5 else float(max(bpms))
    threshold = max(p90, base_rest + delta_bpm) if base_rest else p90
    picked: list[dict] = []
    last_ts = -1e18
    for i, (wall, bpm) in enumerate(samples):
        bpm = int(bpm)
        if bpm <= 0:
            continue
        # 局部峰值（端点也允许）
        prev_b = int(samples[i - 1][1]) if i > 0 else -1
        next_b = int(samples[i + 1][1]) if i + 1 < len(samples) else -1
        if bpm < prev_b or bpm < next_b:
            continue
        if bpm + 1e-6 < threshold:
            continue
        if wall - last_ts < gap_s:
            continue
        note = "超过本局 90% 分位" if bpm >= p90 else "明显高于个人基准"
        picked.append({"ts": float(wall), "bpm": bpm, "note": note})
        last_ts = float(wall)
    if not picked and samples:
        wall, bpm = max(samples, key=lambda x: int(x[1]))
        if int(bpm) > 0:
            picked.append({"ts": float(wall), "bpm": int(bpm), "note": "本局峰值"})
    return picked