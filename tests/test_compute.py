"""中层测试：心率区间 / HRV（真实 RR + BPM 近似）/ 双模式状态 / ComputeWorker 线程。"""

import time

import pytest

from heartwidget.compute import (
    ComputeWorker, HRVCalculator, STATE_MODE_HRV, STATE_MODE_ZONE,
    ZONE_PRESETS, evaluate, zone_index,
)
from heartwidget.compute.zones import ZONE_NAMES


@pytest.mark.parametrize(
    "bpm,expected",
    [(0, 0), (25, 0), (59, 0), (60, 1), (99, 1), (100, 2), (139, 2), (140, 3), (168, 3), (169, 4), (230, 4)],
)
def test_zone_index_matches_csharp(bpm, expected):
    assert zone_index(bpm) == expected


def test_zone_presets_cover_all_five_zones():
    assert [zone_index(b) for b in ZONE_PRESETS] == [0, 1, 2, 3, 4]


def test_hrv_falls_back_to_bpm_interpolation_when_no_rr():
    calc = HRVCalculator()
    for i in range(40):
        calc.add(100.0 + i, 70 + (i % 2) * 4)
    m = calc.compute()
    assert m.ready and m.from_rr is False and m.beats == 40
    assert m.rmssd > 0 and m.sdnn > 0 and 0 <= m.pnn50 <= 100


def test_hrv_not_ready_with_too_few_samples():
    calc = HRVCalculator()
    for i in range(5):
        calc.add(100.0 + i, 72)
    m = calc.compute()
    assert not m.ready and m.rmssd == 0.0


def test_hrv_uses_real_rr_intervals_when_device_sends_them():
    calc = HRVCalculator()
    # 交替 800/900ms → 相邻差 100ms → RMSSD≈100，pNN50=100%
    for i in range(8):
        calc.add(100.0 + i, 70, rr_intervals_ms=(900.0 if i % 2 else 800.0,))
    m = calc.compute()
    assert m.ready and m.from_rr is True and m.beats == 8
    assert m.rmssd == pytest.approx(100.0, abs=0.01)
    assert m.pnn50 == pytest.approx(100.0, abs=0.1)
    assert m.mean_bpm == pytest.approx(60000.0 / 850.0, abs=0.2)


def test_hrv_constant_rr_has_zero_variability():
    calc = HRVCalculator()
    for i in range(6):
        calc.add(100.0 + i, 75, rr_intervals_ms=(800.0,))
    m = calc.compute()
    assert m.ready and m.from_rr and m.rmssd == 0.0 and m.sdnn == 0.0 and m.pnn50 == 0.0


def test_hrv_rejects_unrealistic_rr_values():
    calc = HRVCalculator()
    calc.add(100.0, 70, rr_intervals_ms=(50.0, 99999.0))
    assert len(calc._rr_v) == 0


def test_evaluate_zone_mode_uses_custom_zone_names():
    state = evaluate(STATE_MODE_ZONE, 120, HRVCalculator().compute(), ("A", "B", "C", "D", "E"))
    assert state.zone == 2 and state.label == "C" and state.zone_name == "C"


def test_evaluate_hrv_mode_labels():
    calc = HRVCalculator()
    for i in range(10):
        calc.add(100.0 + i, 70, rr_intervals_ms=(800.0, 900.0))
    hrv = calc.compute()
    assert evaluate(STATE_MODE_HRV, 70, hrv).label == "恢复"       # RMSSD≈100 ≥ 60
    assert evaluate(STATE_MODE_HRV, 70, HRVCalculator().compute()).label == "采集中"


def test_compute_worker_thread_processes_samples():
    got = []
    worker = ComputeWorker(on_result=got.append)
    worker.start()

    class _S:
        def __init__(self, mono, bpm, rr=()):
            self.mono, self.bpm, self.rr_intervals_ms = mono, bpm, rr

    try:
        for i in range(20):
            worker.submit(_S(10.0 + i, 70 + (i % 3) * 5))
        deadline = time.time() + 2.0
        while worker.latest() is None and time.time() < deadline:
            time.sleep(0.01)
        st = worker.latest()
        assert st is not None and st.zone_name in ZONE_NAMES
        assert st.hrv.ready and st.hrv.beats == 20 and len(got) >= 20
    finally:
        worker.stop()
        worker.join(timeout=2.0)
    assert not worker.is_alive()