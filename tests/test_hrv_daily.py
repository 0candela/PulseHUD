"""实时 HRV 每日累计（hrv_daily.py）与「断连继续累计 + 6 小时封顶加权趋势」测试。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

from heartwidget.features.hrv_daily import (  # noqa: E402
    DEFAULT_CAP_HOURS, METRICS, HrvDailyLog,
)


def _ts(day: str, hh: int, mm: int = 0, ss: int = 0) -> float:
    return time.mktime(time.strptime(f"{day} {hh:02d}:{mm:02d}:{ss:02d}", "%Y-%m-%d %H:%M:%S"))


def test_daily_log_accumulates_effective_time_and_average():
    log = HrvDailyLog(None)
    t0 = _ts("2026-12-22", 10, 0)
    assert log.add_sample(t0, 1.0, {"rmssd": 40.0, "pnn50": 20.0, "sdnn": 50.0})
    assert log.add_sample(t0 + 1.0, 2.0, {"rmssd": 60.0, "pnn50": 30.0})
    # 全部指标为空 → 不计有效时长
    assert log.add_sample(t0 + 3.0, 2.0, {"rmssd": None, "pnn50": None}) is False
    # 单次 dt 最多计 5 秒，防止程序卡顿把有效时长算多
    assert log.add_sample(t0 + 4.0, 999.0, {"rmssd": 50.0})

    s = log.summary("2026-12-22", now=t0 + 60)
    assert s["effective_seconds"] == pytest.approx(1.0 + 2.0 + 5.0)
    assert s["samples"] == 3
    assert s["avg"]["rmssd"] == pytest.approx((40 + 60 + 50) / 3.0, abs=0.01)
    assert s["avg"]["pnn50"] == pytest.approx(25.0, abs=0.01)
    assert s["avg"]["sdnn"] == pytest.approx(50.0, abs=0.01)
    assert s["avg"]["lf_hf"] is None
    assert s["has_data"] is True
    assert s["cap_hours"] == pytest.approx(DEFAULT_CAP_HOURS)

    # 没有数据的日期
    empty = log.summary("2026-12-21", now=t0)
    assert empty["effective_seconds"] == 0.0 and empty["has_data"] is False
    assert all(v is None for v in empty["avg"].values())


def test_daily_log_persists_and_continues_after_restart(tmp_path):
    path = tmp_path / "hrv_daily.json"
    t0 = _ts("2026-12-22", 10, 0)
    log = HrvDailyLog(path)
    log.add_sample(t0, 5.0, {"rmssd": 42.0, "pnn50": 18.0})
    log.add_sample(t0 + 5.0, 5.0, {"rmssd": 46.0, "pnn50": 22.0})
    log.close(now=t0 + 10.0)
    assert path.is_file()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["version"] == 1 and raw["cap_hours"] == pytest.approx(6.0)
    assert raw["days"]["2026-12-22"]["effective_seconds"] == pytest.approx(10.0)

    # 模拟蓝牙断开 / 程序重启后：新实例从文件恢复，同一天继续累计（不清零）
    log2 = HrvDailyLog(path)
    s = log2.summary("2026-12-22", now=t0 + 3600)
    assert s["effective_seconds"] == pytest.approx(10.0)
    assert s["avg"]["rmssd"] == pytest.approx(44.0, abs=0.01)

    log2.add_sample(t0 + 3600, 4.0, {"rmssd": 52.0, "pnn50": 26.0})
    s2 = log2.summary("2026-12-22", now=t0 + 3700)
    assert s2["effective_seconds"] == pytest.approx(14.0)
    assert s2["samples"] == 3
    assert s2["avg"]["rmssd"] == pytest.approx((42 + 46 + 52) / 3.0, abs=0.01)


def _fill_hours(log: HrvDailyLog, start_ts: float, hours: float, values: dict) -> None:
    """按单次最多 5 秒的规则填满指定有效时长（每 5 秒一条样本）。"""
    n = int(round(hours * 3600.0 / 5.0))
    for i in range(n):
        assert log.add_sample(start_ts + i * 5.0, 5.0, values)


def test_weighted_summary_caps_each_day_at_six_hours():
    log = HrvDailyLog(None)
    d1 = _ts("2026-12-18", 0, 5, 0)
    d2 = _ts("2026-12-19", 0, 5, 0)
    # 12-18：有效 2 小时，RMSSD 均值 40
    _fill_hours(log, d1, 2.0, {"rmssd": 40.0, "sdnn": 50.0})
    # 12-19：有效 9 小时（超过 6h），RMSSD 均值 60 —— 权重只按 6 小时算
    _fill_hours(log, d2, 9.0, {"rmssd": 60.0, "sdnn": 70.0})

    day1 = log.summary("2026-12-18", now=d1 + 8000)
    day2 = log.summary("2026-12-19", now=d2 + 40000)
    assert day1["effective_seconds"] == pytest.approx(2 * 3600, abs=1.0)
    assert day1["weight_seconds"] == pytest.approx(2 * 3600, abs=1.0)
    assert day2["effective_seconds"] == pytest.approx(9 * 3600, abs=1.0)
    assert day2["weight_seconds"] == pytest.approx(6 * 3600, abs=1.0)

    wt = log.weighted_summary(days=7, end_day="2026-12-20", now=d2 + 86400)
    assert wt["cap_hours"] == pytest.approx(6.0)
    assert wt["days"] == 7 and len(wt["items"]) == 7
    assert wt["days_with_data"] == 2
    assert wt["weight_seconds"] == pytest.approx(2 * 3600 + 6 * 3600)
    # (2h×40 + 6h×60) / 8h = 55
    assert wt["avg"]["rmssd"] == pytest.approx(55.0, abs=0.01)
    assert wt["avg"]["sdnn"] == pytest.approx((2 * 50 + 6 * 70) / 8.0, abs=0.01)
    assert wt["has_data"] is True
    # 12-19 的权重封顶 6h
    item2 = next(it for it in wt["items"] if it["day"] == "2026-12-19")
    assert item2["weight_seconds"] == pytest.approx(6 * 3600)

    # 只有一天且不足 6 小时：按实际有效时长计（权重就是它自己）
    log_b = HrvDailyLog(None)
    _fill_hours(log_b, d1, 0.5, {"rmssd": 48.0})          # 有效 30 分钟
    wt_b = log_b.weighted_summary(days=7, end_day="2026-12-18", now=d1 + 100)
    assert wt_b["days_with_data"] == 1
    assert wt_b["weight_seconds"] == pytest.approx(1800.0, abs=1.0)
    assert wt_b["avg"]["rmssd"] == pytest.approx(48.0, abs=0.01)

    # 完全没有数据
    wt_empty = HrvDailyLog(None).weighted_summary(days=7, end_day="2026-12-18", now=d1)
    assert wt_empty["has_data"] is False
    assert all(v is None for v in wt_empty["avg"].values())


def test_runtime_hrv_daily_accumulates_and_reports_disconnect_gaps(tmp_path):
    from heartwidget.features import MonitorRuntime

    now = [_ts("2026-12-22", 10, 0)]
    rt = MonitorRuntime(root=tmp_path / "hrv_rt", clock=lambda: now[0])
    try:
        rt.features.set_enabled(7, True)
        rt.connect_log.on_connected(now[0] - 60, "心率带", 1, 0.0, 0.0)
        rr = (600.0, 610.0, 590.0, 605.0, 595.0)
        for i in range(4):
            rt.add_sample(1000.0 + i, 98, rr, wall=now[0] + i)
        s = rt.hrv_daily_summary()
        assert s["day"] == "2026-12-22"
        assert s["effective_seconds"] > 0.0 and s["samples"] == 4
        assert s["avg"]["rmssd"] is not None
        assert s["gaps"] == []

        # 蓝牙断开 30 分钟后再连上：当日累计不清零，并把断开时段（起止 / 时长 / 原因）标出来
        t_disc = now[0] + 600
        rt.connect_log.on_disconnected(t_disc, "蓝牙断开", 0.0, 0.0)
        now[0] = t_disc + 1800
        rt.connect_log.on_connected(now[0], "心率带", 1, 0.0, 0.0)
        for i in range(4, 8):
            rt.add_sample(1000.0 + i, 98, rr, wall=now[0] + (i - 4))
        s2 = rt.hrv_daily_summary()
        assert s2["samples"] == 8
        assert s2["effective_seconds"] > s["effective_seconds"]      # 重连后接着累计
        assert len(s2["gaps"]) == 1
        gap = s2["gaps"][0]
        assert gap["open"] is False
        assert gap["start"] == pytest.approx(t_disc)
        assert gap["end"] == pytest.approx(t_disc + 1800)
        assert gap["seconds"] == pytest.approx(1800.0)
        assert gap["reason"] == "蓝牙断开"

        # 又断开且尚未重连：记为「进行中的断开段」
        t_disc2 = now[0] + 900
        rt.connect_log.on_disconnected(t_disc2, "超出距离", 0.0, 0.0)
        now[0] = t_disc2 + 300
        s3 = rt.hrv_daily_summary()
        open_gaps = [g for g in s3["gaps"] if g["open"]]
        assert len(open_gaps) == 1
        assert open_gaps[0]["start"] == pytest.approx(t_disc2)
        assert open_gaps[0]["end"] is None
        assert open_gaps[0]["seconds"] == pytest.approx(300.0)
        assert open_gaps[0]["reason"] == "超出距离"

        # 近 7 天加权趋势：今天一天有数据，权重=今日有效时长（< 6h 不封顶）
        wt = rt.hrv_weighted_trend(days=7)
        assert wt["days"] == 7 and wt["days_with_data"] == 1
        assert wt["cap_hours"] == pytest.approx(6.0)
        assert wt["avg"]["rmssd"] == pytest.approx(s3["avg"]["rmssd"], abs=0.05)
    finally:
        rt.close()