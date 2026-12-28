"""阶段 0C：算法 Golden 保护测试（只锁定当前源码行为，不改算法）。

覆盖两套独立实现，不合并口径：
1. heartwidget.compute.hrv.HRVCalculator（真实 RR 与 BPM 插值两档，120s 窗口，2/2/1 位小数）
2. heartwidget.features.runtime.MonitorRuntime（按功能窗口的 _window_indicator / _spectral_ratio /
   _respiration / _compute_focus；1 位小数）

全部输入为确定性合成数据；不读取任何用户历史数据。
"""

from __future__ import annotations

import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from heartwidget import paths
from heartwidget.compute.hrv import HRVCalculator
from heartwidget.features.activity_detect import ForegroundInfo, InputInfo, SteamLibrary
from heartwidget.features.runtime import MonitorRuntime
from heartwidget.features.sedentary import NullSedentaryProbe


class _NoopActivityProbe:
    """只用于构造 MonitorRuntime；本文件不触发动态识别采样。"""

    def read(self):
        return ForegroundInfo(), InputInfo()


@pytest.fixture(autouse=True)
def _forbid_real_user_root(monkeypatch):
    """保护：若任何代码尝试回退到默认用户数据根目录，立即失败。"""
    monkeypatch.delenv(paths.ENV_ROOT, raising=False)

    def _boom(*_args, **_kwargs):
        raise AssertionError("阶段 0C 测试禁止访问默认用户数据目录")

    monkeypatch.setattr(paths, "find_app_root", _boom)


@pytest.fixture
def runtime(tmp_path):
    """全部状态落在 tmp_path 的 MonitorRuntime（合成时钟，无 GUI/BLE/MCI）。"""
    rt = MonitorRuntime(
        root=tmp_path,
        activity_probe=_NoopActivityProbe(),
        activity_library=SteamLibrary([]),
        sedentary_probe=NullSedentaryProbe(),
        clock=lambda: 1700000000.0,
    )
    try:
        yield rt
    finally:
        rt.close()


# ---------------------------------------------------------------------------
# 合成输入（固定常量）
# ---------------------------------------------------------------------------
RR_REAL = [800.0, 850.0, 900.0, 950.0, 880.0, 920.0, 860.0, 910.0]
# 相邻差值：50、50、50、50、-200、50、50 —— 只有 |diff| > 50 才计入 pNN50
RR_BOUNDARY_50 = [800.0, 850.0, 900.0, 950.0, 1000.0, 800.0, 850.0, 900.0]
BPMS_INTERP = [70, 72, 74, 73, 71, 70, 75, 78, 74, 72, 70, 71, 73, 76, 74, 72, 70, 69, 71, 73]
BPMS_PSEUDO = [70, 76, 72, 80, 68, 74]

T0 = 1000.0
BASE_WALL = 1700000000.0


# ---------------------------------------------------------------------------
# 一、compute.hrv.HRVCalculator（真实 RR 路径）
# ---------------------------------------------------------------------------
def test_compute_hrv_real_rr_golden():
    calc = HRVCalculator()
    for i, rr in enumerate(RR_REAL):
        calc.add(T0 + i * (rr / 1000.0), 70, rr_intervals_ms=(rr,))
    m = calc.compute()
    assert m.ready is True
    assert m.from_rr is True
    assert m.beats == 8
    assert m.rmssd == pytest.approx(53.59, abs=0.01)
    assert m.sdnn == pytest.approx(46.89, abs=0.01)
    assert m.pnn50 == pytest.approx(28.6, abs=0.05)
    assert m.mean_bpm == pytest.approx(67.9, abs=0.05)


def test_compute_hrv_real_rr_pnn50_strict_50ms_boundary():
    calc = HRVCalculator()
    for i, rr in enumerate(RR_BOUNDARY_50):
        calc.add(T0 + i, 70, rr_intervals_ms=(rr,))
    m = calc.compute()
    assert m.ready is True and m.from_rr is True and m.beats == 8
    # 7 个相邻差里只有 -200ms 满足 |diff| > 50（恰好 50ms 不计入）→ 1/7 = 14.3%
    assert m.pnn50 == pytest.approx(14.3, abs=0.05)
    assert m.rmssd == pytest.approx(88.64, abs=0.01)
    assert m.sdnn == pytest.approx(70.39, abs=0.01)
    assert m.mean_bpm == pytest.approx(68.1, abs=0.05)


def test_compute_hrv_rr_filter_and_fallback_golden():
    # 合法 RR 仅接受 250~2500ms（含边界），其余丢弃；不足 4 个有效 RR 时退化为 BPM 路径
    calc = HRVCalculator()
    calc.add(T0, 70, rr_intervals_ms=(249.0, 250.0, 2500.0, 2501.0))
    assert calc._rr_v == [2500.0, 250.0]  # 仅用于确认过滤结果，不改变算法
    m = calc.compute()
    assert m.ready is False
    assert m.from_rr is False
    assert m.beats == 1
    assert (m.rmssd, m.sdnn, m.pnn50, m.mean_bpm) == (0.0, 0.0, 0.0, 0.0)


# ---------------------------------------------------------------------------
# 二、compute.hrv.HRVCalculator（BPM 插值近似路径）
# ---------------------------------------------------------------------------
def test_compute_hrv_bpm_interpolation_golden():
    calc = HRVCalculator()
    for i, bpm in enumerate(BPMS_INTERP):
        calc.add(100.0 + i, bpm)
    m = calc.compute()
    assert m.ready is True
    assert m.from_rr is False
    assert m.beats == 20
    assert m.rmssd == pytest.approx(6.65, abs=0.01)
    assert m.sdnn == pytest.approx(23.38, abs=0.01)
    assert m.pnn50 == pytest.approx(0.0, abs=0.05)
    assert m.mean_bpm == pytest.approx(72.4, abs=0.05)


def test_compute_hrv_min_samples_boundary_golden():
    c9 = HRVCalculator()
    for i in range(9):
        c9.add(100.0 + i, 70 + (i % 3))
    m9 = c9.compute()
    assert m9.ready is False and m9.beats == 9 and m9.rmssd == 0.0

    c10 = HRVCalculator()
    for i in range(10):
        c10.add(100.0 + i, 70 + (i % 3))
    m10 = c10.compute()
    assert m10.ready is True and m10.from_rr is False and m10.beats == 10
    assert m10.rmssd == pytest.approx(4.21, abs=0.01)
    assert m10.sdnn == pytest.approx(7.35, abs=0.01)
    assert m10.pnn50 == pytest.approx(0.0, abs=0.05)
    assert m10.mean_bpm == pytest.approx(70.9, abs=0.05)


# ---------------------------------------------------------------------------
# 三、runtime._window_indicator（独立第二套实现，1 位小数、按窗口计算）
# ---------------------------------------------------------------------------
def _put_real(rt, values, start=T0):
    rt._rr_real.clear()
    rt._bpm.clear()
    for i, rr in enumerate(values):
        rt._rr_real.append((start + i, rr))
        rt._bpm.append((start + i, BASE_WALL + i, 70))
    return start + len(values) - 1


def test_runtime_window_indicator_real_rr_golden(runtime):
    mono = _put_real(runtime, RR_REAL)
    rmssd, approx = runtime._window_indicator(mono, 30.0, "rmssd")
    assert (rmssd, approx) == (pytest.approx(53.6, abs=0.05), False)
    pnn50, approx = runtime._window_indicator(mono, 30.0, "pnn50")
    assert (pnn50, approx) == (pytest.approx(28.6, abs=0.05), False)
    sdnn, approx = runtime._window_indicator(mono, 30.0, "sdnn")
    assert (sdnn, approx) == (pytest.approx(46.9, abs=0.05), False)

    mono2 = _put_real(runtime, RR_BOUNDARY_50)
    pnn50, approx = runtime._window_indicator(mono2, 30.0, "pnn50")
    assert pnn50 == pytest.approx(14.3, abs=0.05) and approx is False
    rmssd, _ = runtime._window_indicator(mono2, 30.0, "rmssd")
    assert rmssd == pytest.approx(88.6, abs=0.05)
    sdnn, _ = runtime._window_indicator(mono2, 30.0, "sdnn")
    assert sdnn == pytest.approx(70.4, abs=0.05)


def test_runtime_window_indicator_pseudo_fallback_and_windows_golden(runtime):
    runtime._rr_real.clear()
    runtime._bpm.clear()
    for i, bpm in enumerate(BPMS_PSEUDO):
        runtime._bpm.append((T0 + i, BASE_WALL + i, bpm))
    mono = T0 + len(BPMS_PSEUDO) - 1
    rmssd, approx = runtime._window_indicator(mono, 30.0, "rmssd")
    assert (rmssd, approx) == (pytest.approx(85.0, abs=0.05), True)
    pnn50, approx = runtime._window_indicator(mono, 30.0, "pnn50")
    assert (pnn50, approx) == (pytest.approx(80.0, abs=0.05), True)
    sdnn, approx = runtime._window_indicator(mono, 30.0, "sdnn")
    assert (sdnn, approx) == (pytest.approx(47.7, abs=0.05), True)

    # 查询窗口 30 秒内只有 3 个真实 RR（不足 4）→ 自动退化为 BPM 近似路径
    # 真实 RR 位于 T0+90..T0+92，查询 T0+105 的窗口起点为 T0+75，3 个均在窗口内
    runtime._rr_real.clear()
    runtime._bpm.clear()
    for mono, rr in zip((T0 + 90.0, T0 + 91.0, T0 + 92.0), RR_REAL[:3]):
        runtime._rr_real.append((mono, rr))
    for i, bpm in enumerate(BPMS_PSEUDO):
        runtime._bpm.append((T0 + 100 + i, BASE_WALL + i, bpm))
    assert runtime._window_indicator(T0 + 105, 30.0, "rmssd") == (
        pytest.approx(85.0, abs=0.05), True
    )
    # 独立场景：窗口内没有任何真实 RR，仅 BPM 数据同样走近似路径
    runtime._rr_real.clear()
    runtime._bpm.clear()
    for i, bpm in enumerate(BPMS_PSEUDO):
        runtime._bpm.append((T0 + 100 + i, BASE_WALL + i, bpm))
    assert runtime._window_indicator(T0 + 105, 30.0, "rmssd") == (
        pytest.approx(85.0, abs=0.05), True
    )
    # 窗口内完全无样本
    assert runtime._window_indicator(T0 + 500, 30.0, "rmssd") == (None, True)


# ---------------------------------------------------------------------------
# 四、runtime._spectral_ratio（LF/HF）与 _respiration（呼吸）
# ---------------------------------------------------------------------------
def _synthetic_series():
    rr = [
        900.0 + 60.0 * math.sin(2 * math.pi * 0.10 * t) + 20.0 * math.cos(2 * math.pi * 0.25 * t)
        for t in range(121)
    ]
    bpm = [
        int(round(72.0 + 6.0 * math.sin(2 * math.pi * 0.10 * t) + 3.0 * math.cos(2 * math.pi * 0.25 * t)))
        for t in range(121)
    ]
    return rr, bpm


def test_runtime_spectral_lf_hf_golden(runtime):
    rr, bpm = _synthetic_series()
    base = 1000.0
    runtime._rr_real.clear()
    runtime._bpm.clear()
    for t in range(121):
        runtime._rr_real.append((base + t, rr[t]))
        runtime._bpm.append((base + t, BASE_WALL + t, bpm[t]))
    lf_hf, approx = runtime._spectral_ratio(base + 120.0)
    assert lf_hf == pytest.approx(12.54, abs=0.01)
    assert approx is False

    # 仅 BPM（无真实 RR）→ 近似路径
    runtime._rr_real.clear()
    runtime._bpm.clear()
    for t in range(121):
        runtime._bpm.append((base + t, BASE_WALL + t, bpm[t]))
    lf_hf, approx = runtime._spectral_ratio(base + 120.0)
    assert lf_hf == pytest.approx(6.23, abs=0.01)
    assert approx is True

    # 数据跨度不足 → None + 近似标记
    runtime._rr_real.clear()
    runtime._bpm.clear()
    for t in range(20):
        runtime._bpm.append((base + t, BASE_WALL + t, 70))
    assert runtime._spectral_ratio(base + 19.0) == (None, True)


def test_runtime_respiration_golden(runtime):
    rr, bpm = _synthetic_series()
    base = 1000.0
    runtime._rr_real.clear()
    runtime._bpm.clear()
    for t in range(121):
        runtime._rr_real.append((base + t, rr[t]))
        runtime._bpm.append((base + t, BASE_WALL + t, bpm[t]))
    resp, approx = runtime._respiration(base + 120.0)
    assert resp == pytest.approx(6.0, abs=0.05)
    assert approx is False

    runtime._rr_real.clear()
    runtime._bpm.clear()
    for t in range(121):
        runtime._bpm.append((base + t, BASE_WALL + t, bpm[t]))
    resp, approx = runtime._respiration(base + 120.0)
    assert resp == pytest.approx(6.0, abs=0.05)
    assert approx is True

    runtime._rr_real.clear()
    runtime._bpm.clear()
    for t in range(20):
        runtime._bpm.append((base + t, BASE_WALL + t, 70))
    assert runtime._respiration(base + 19.0) == (None, True)


# ---------------------------------------------------------------------------
# 五、runtime._compute_focus（专注评分）
# ---------------------------------------------------------------------------
def _put_bpms(rt, bpms, start=BASE_WALL):
    rt._bpm.clear()
    for i, bpm in enumerate(bpms):
        rt._bpm.append((start + i, BASE_WALL + i, bpm))
    return start + len(bpms) - 1


def test_runtime_focus_score_golden(runtime):
    base = 1000.0
    mono = _put_bpms(runtime, [60, 62, 64, 66], start=base)
    assert runtime._compute_focus(mono, None) == pytest.approx(80.7, abs=0.05)
    assert runtime._compute_focus(mono, 55.0) == pytest.approx(82.6, abs=0.05)

    mono = _put_bpms(runtime, [130] * 6, start=base)
    assert runtime._compute_focus(mono, 0.0) == pytest.approx(85.5, abs=0.05)

    mono = _put_bpms(runtime, [50] * 6, start=base)
    assert runtime._compute_focus(mono, 100.0) == pytest.approx(93.6, abs=0.05)

    # 不足 4 条，或全部早于 60 秒窗口 → None
    mono = _put_bpms(runtime, [70, 72, 74], start=base)
    assert runtime._compute_focus(mono, 50.0) is None
    _put_bpms(runtime, [70, 72, 74, 76], start=base + 100.0)
    assert runtime._compute_focus(base + 500.0, 50.0) is None


# ---------------------------------------------------------------------------
# 六、隔离与参数声明（确认测试只写入 tmp_path）
# ---------------------------------------------------------------------------
def test_runtime_golden_fixture_is_confined_to_tmp_path(tmp_path, runtime):
    assert runtime.root == tmp_path
    assert runtime.store.path.resolve().is_relative_to(tmp_path.resolve())
    assert runtime.features.path.resolve().is_relative_to(tmp_path.resolve())
    assert runtime.activity._timeline_path.resolve().is_relative_to(tmp_path.resolve())
    assert runtime._reports_dir.resolve().is_relative_to(tmp_path.resolve())
    # 默认参数（用于明确上面 Golden 使用的是哪套窗口）
    assert runtime.features.param(7, "window_s") == 30
    assert runtime.features.param(8, "window_s") == 60
    assert runtime.features.param(9, "window_s") == 300
    assert runtime.features.param(10, "window_s") == 300
    assert runtime.features.param(11, "window_s") == 90
    assert runtime.features.param(13, "good_score") == 60
    assert runtime.features.param(13, "distract_score") == 40