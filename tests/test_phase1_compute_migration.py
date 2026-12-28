"""阶段 1：compute.live 与 compute.focus 纯计算函数直接测试。"""

from __future__ import annotations

import ast
import inspect
import math
from pathlib import Path

import numpy as np
import pytest

import heartwidget.compute as compute
from heartwidget.compute import focus as focus_module
from heartwidget.compute import live as live_module
from heartwidget.compute.focus import focus_score
from heartwidget.compute.live import (
    respiration_rate,
    spectral_ratio,
    spectral_series,
    window_indicator,
    window_rr,
)
from heartwidget.features import runtime as runtime_module
from heartwidget.features.runtime import MonitorRuntime

ROOT = Path(__file__).resolve().parents[1]
T0 = 1000.0
BASE_WALL = 1700000000.0

RR_REAL = [800.0, 850.0, 900.0, 950.0, 880.0, 920.0, 860.0, 910.0]
RR_BOUNDARY_50 = [800.0, 850.0, 900.0, 950.0, 1000.0, 800.0, 850.0, 900.0]
BPMS_PSEUDO = [70, 76, 72, 80, 68, 74]


def _bpm_samples(bpms, start=T0):
    return [(start + i, BASE_WALL + i, bpm) for i, bpm in enumerate(bpms)]


def _real_rr_samples(values, start=T0):
    return [(start + i, rr) for i, rr in enumerate(values)]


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


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            mods.add(node.module or "")
    return mods


# ---------------------------------------------------------------------------
# 依赖与导出约束
# ---------------------------------------------------------------------------
def test_live_and_focus_dependencies_stay_minimal():
    live_imports = _imported_modules(ROOT / "heartwidget" / "compute" / "live.py")
    focus_imports = _imported_modules(ROOT / "heartwidget" / "compute" / "focus.py")

    assert "numpy" in live_imports
    assert live_imports <= {"__future__", "collections.abc", "numpy"}
    assert not any(mod.startswith("heartwidget") or mod.startswith(".") for mod in live_imports)
    assert "metrics_from_rr" not in (
        ROOT / "heartwidget" / "compute" / "live.py"
    ).read_text(encoding="utf-8")

    assert "numpy" in focus_imports
    assert focus_imports <= {"__future__", "collections.abc", "numpy"}
    assert not any(mod.startswith("heartwidget") or mod.startswith(".") for mod in focus_imports)


def test_no_unused_unified_live_abstractions_and_package_exports():
    for name in ("LiveWindows", "LiveMetrics", "analyze_live"):
        assert not hasattr(live_module, name)
    assert live_module.__all__ == [
        "window_rr", "window_indicator", "spectral_series", "spectral_ratio", "respiration_rate",
    ]
    assert focus_module.__all__ == ["focus_score"]

    names = (
        "metrics_from_rr", "window_rr", "window_indicator", "spectral_series",
        "spectral_ratio", "respiration_rate", "focus_score",
    )
    for name in names:
        assert name in compute.__all__
        assert callable(getattr(compute, name))


# ---------------------------------------------------------------------------
# window_rr / window_indicator
# ---------------------------------------------------------------------------
def test_window_rr_cutoff_boundary_and_real_rr_preferred():
    bpm = [(99.9, 0.0, 50), (100.0, 0.0, 60), (105.0, 0.0, 70), (120.0, 0.0, 80)]
    rr_real = [
        (99.9, 700.0),
        (100.0, 801.0),
        (105.0, 802.0),
        (119.9, 803.0),
        (120.0, 804.0),
    ]
    pts, approx = window_rr(120.0, 20.0, bpm, rr_real)
    assert approx is False
    assert pts == [(100.0, 801.0), (105.0, 802.0), (119.9, 803.0), (120.0, 804.0)]


def test_window_rr_three_real_rr_falls_back_to_bounded_pseudo_and_empty():
    bpm = [(99.9, 0.0, 10), (100.0, 0.0, 10), (110.0, 0.0, 30), (120.0, 0.0, 120)]
    rr_real = [(100.0, 800.0), (105.0, 810.0), (110.0, 820.0)]
    pts, approx = window_rr(120.0, 20.0, bpm, rr_real)
    assert approx is True
    assert pts == [(100.0, 3000.0), (110.0, 2000.0), (120.0, 500.0)]

    assert window_rr(120.0, 20.0, [], []) == ([], True)


def test_window_indicator_real_rr_and_strict_pnn50_boundary():
    bpm = _bpm_samples([70] * len(RR_REAL))
    rr_real = _real_rr_samples(RR_REAL)
    mono = T0 + len(RR_REAL) - 1
    assert window_indicator(mono, 30.0, "rmssd", bpm, rr_real)[0] == pytest.approx(53.6, abs=0.05)
    assert window_indicator(mono, 30.0, "pnn50", bpm, rr_real)[0] == pytest.approx(28.6, abs=0.05)
    assert window_indicator(mono, 30.0, "sdnn", bpm, rr_real)[0] == pytest.approx(46.9, abs=0.05)
    assert window_indicator(mono, 30.0, "rmssd", bpm, rr_real)[1] is False

    rr_boundary = _real_rr_samples(RR_BOUNDARY_50)
    mono2 = T0 + len(RR_BOUNDARY_50) - 1
    assert window_indicator(mono2, 30.0, "pnn50", bpm, rr_boundary)[0] == pytest.approx(14.3, abs=0.05)
    assert window_indicator(mono2, 30.0, "rmssd", bpm, rr_boundary)[0] == pytest.approx(88.6, abs=0.05)
    assert window_indicator(mono2, 30.0, "sdnn", bpm, rr_boundary)[0] == pytest.approx(70.4, abs=0.05)


def test_window_indicator_pseudo_fallback_unknown_kind_and_no_sorting():
    bpm = _bpm_samples(BPMS_PSEUDO)
    mono = T0 + len(BPMS_PSEUDO) - 1
    assert window_indicator(mono, 30.0, "rmssd", bpm, []) == (pytest.approx(85.0, abs=0.05), True)
    assert window_indicator(mono, 30.0, "pnn50", bpm, []) == (pytest.approx(80.0, abs=0.05), True)
    assert window_indicator(mono, 30.0, "sdnn", bpm, []) == (pytest.approx(47.7, abs=0.05), True)
    assert window_indicator(mono, 30.0, "unknown", bpm, []) == (None, True)
    assert window_indicator(mono, 30.0, "rmssd", [], []) == (None, True)

    # 不足 4 条真实 RR 时回退 BPM 近似；数据不排序，按原顺序计算
    rr_real = _real_rr_samples([800.0, 900.0, 850.0, 950.0])
    mono = T0 + 3
    pnn50, approx = window_indicator(mono, 30.0, "pnn50", [], rr_real)
    assert (pnn50, approx) == (66.7, False)


def test_window_indicator_only_calculates_requested_metric(monkeypatch):
    rr_real = _real_rr_samples([800.0, 850.0, 900.0, 950.0])
    mono = T0 + 3

    def _boom(*_args, **_kwargs):
        raise AssertionError("不应计算当前请求之外的指标")

    with monkeypatch.context() as m:
        m.setattr(live_module.np, "std", _boom)
        assert window_indicator(mono, 30.0, "rmssd", [], rr_real)[0] is not None
        assert window_indicator(mono, 30.0, "pnn50", [], rr_real)[0] is not None
    with monkeypatch.context() as m:
        m.setattr(live_module.np, "diff", _boom)
        assert window_indicator(mono, 30.0, "sdnn", [], rr_real)[0] is not None


# ---------------------------------------------------------------------------
# spectral_series / spectral_ratio / respiration_rate
# ---------------------------------------------------------------------------
def test_spectral_series_real_rr_thresholds_and_fallback():
    # 30 个真实 RR 且首尾跨度正好 60s -> 使用真实 RR
    times_30 = [60.0 * i / 29 for i in range(30)]
    rr_real = [(t, 900.0) for t in times_30]
    series = spectral_series(60.0, 300.0, [], rr_real)
    assert series is not None
    grid, interp, approx = series
    assert approx is False
    assert grid[0] == pytest.approx(0.0) and grid[-1] == pytest.approx(60.0)
    assert len(grid) == 241 and np.allclose(interp, 900.0)

    # 29 个真实 RR（即使跨度 60s）不足 30 -> 回退 BPM 伪 RR
    times_29 = [60.0 * i / 28 for i in range(29)]
    rr_real_29 = [(t, 900.0) for t in times_29]
    bpm_31 = [(2.0 * i, 0.0, 60) for i in range(31)]
    series = spectral_series(60.0, 300.0, bpm_31, rr_real_29)
    assert series is not None
    grid, interp, approx = series
    assert approx is True
    assert np.allclose(interp, 1000.0)

    # 30 个真实 RR 但跨度 59.9s < 60 -> 回退 BPM
    times_short = list(np.linspace(0.0, 59.9, 30))
    rr_real_short = [(float(t), 900.0) for t in times_short]
    series = spectral_series(59.9, 300.0, bpm_31, rr_real_short)
    assert series is not None
    assert series[2] is True


def test_spectral_series_ordering_and_none_boundaries():
    # 真实 RR 数量足够且首尾顺序跨度 60s，中间乱序；排序后仍生成递增网格
    times = [0.0] + [1.0 + 2.0 * i for i in range(28)] + [60.0]
    rr_real = [(t, 900.0 + (i % 5)) for i, t in enumerate(times)]
    series = spectral_series(60.0, 300.0, [], rr_real)
    assert series is not None
    grid, interp, approx = series
    assert approx is False
    assert np.all(np.diff(grid) > 0)
    assert grid[0] == pytest.approx(0.0) and grid[-1] == pytest.approx(60.0)
    assert interp.shape == grid.shape

    # 少于 12 点 / 跨度不足 30s -> None
    assert spectral_series(60.0, 300.0, [(float(i), 0.0, 70) for i in range(11)], []) is None
    assert spectral_series(29.0, 300.0, [(float(i), 0.0, 70) for i in range(12)], []) is None
    assert spectral_series(100.0, 300.0, [], []) is None


def test_spectral_ratio_golden_and_bpm_fallback():
    rr, bpm = _synthetic_series()
    base = 1000.0
    rr_samples = [(base + t, rr[t]) for t in range(121)]
    bpm_samples = [(base + t, BASE_WALL + t, bpm[t]) for t in range(121)]

    assert spectral_ratio(base + 120.0, 300.0, bpm_samples, rr_samples) == (
        pytest.approx(12.54, abs=0.01), False,
    )
    assert spectral_ratio(base + 120.0, 300.0, bpm_samples, []) == (
        pytest.approx(6.23, abs=0.01), True,
    )
    bpm_short = [(base + t, BASE_WALL + t, 70) for t in range(20)]
    assert spectral_ratio(base + 19.0, 300.0, bpm_short, []) == (None, True)


def test_spectral_ratio_uses_only_first_valid_segment(monkeypatch):
    grid = np.arange(0.0, 180.0 + 0.25, 0.25)
    mixed = np.sin(2 * np.pi * 0.10 * grid) + 0.5 * np.sin(2 * np.pi * 0.25 * grid)
    later = np.sin(2 * np.pi * 0.25 * grid)
    interp = np.where(grid < 128.0, mixed, later)
    monkeypatch.setattr(
        live_module, "spectral_series",
        lambda *_args, **_kwargs: (grid, interp, False),
    )

    x = interp - float(np.mean(interp))
    seg_len = min(256, max(64, int(64 * 4.0)))
    step = max(1, seg_len // 2)
    win = np.hanning(seg_len)

    def _segment_ratio(start: int) -> float:
        seg = x[start:start + seg_len] * win[:seg_len]
        spec = np.fft.rfft(seg)
        power = (np.abs(spec) ** 2) / max(1, seg.size)
        freqs = np.fft.rfftfreq(seg.size, d=0.25)
        lf = float(np.sum(power[(freqs >= 0.04) & (freqs < 0.15)]))
        hf = float(np.sum(power[(freqs >= 0.15) & (freqs <= 0.40)]))
        return round(lf / hf, 2)

    expected_first = _segment_ratio(0)
    starts = list(range(0, max(1, x.size - seg_len + 1), step))
    assert len(starts) >= 2
    assert _segment_ratio(starts[-1]) != expected_first
    assert spectral_ratio(1000.0, 300.0, [], []) == (expected_first, False)


def test_spectral_ratio_short_span_no_segment_and_hf_zero(monkeypatch):
    grid_short = np.arange(0.0, 50.25, 0.25)
    monkeypatch.setattr(
        live_module, "spectral_series",
        lambda *_args, **_kwargs: (grid_short, np.sin(grid_short), True),
    )
    assert spectral_ratio(1000.0, 300.0, [], []) == (None, True)

    grid_tiny = np.array([0.0, 60.0])
    monkeypatch.setattr(
        live_module, "spectral_series",
        lambda *_args, **_kwargs: (grid_tiny, np.array([1.0, 2.0]), False),
    )
    assert spectral_ratio(1000.0, 300.0, [], []) == (None, False)

    grid_long = np.arange(0.0, 90.25, 0.25)
    monkeypatch.setattr(
        live_module, "spectral_series",
        lambda *_args, **_kwargs: (grid_long, np.ones_like(grid_long), False),
    )
    assert spectral_ratio(1000.0, 300.0, [], []) == (None, False)


def test_respiration_rate_golden_and_boundaries(monkeypatch):
    rr, bpm = _synthetic_series()
    base = 1000.0
    rr_samples = [(base + t, rr[t]) for t in range(121)]
    bpm_samples = [(base + t, BASE_WALL + t, bpm[t]) for t in range(121)]

    assert respiration_rate(base + 120.0, 90.0, bpm_samples, rr_samples) == (
        pytest.approx(6.0, abs=0.05), False,
    )
    assert respiration_rate(base + 120.0, 90.0, bpm_samples, []) == (
        pytest.approx(6.0, abs=0.05), True,
    )
    bpm_short = [(base + t, BASE_WALL + t, 70) for t in range(20)]
    assert respiration_rate(base + 19.0, 90.0, bpm_short, []) == (None, True)

    # 频谱跨度 < 30s -> (None, approx)
    grid_20 = np.arange(0.0, 20.25, 0.25)
    monkeypatch.setattr(
        live_module, "spectral_series",
        lambda *_args, **_kwargs: (grid_20, np.ones_like(grid_20), False),
    )
    assert respiration_rate(1000.0, 90.0, [], []) == (None, False)

    # x.size < 16 -> (None, approx)
    grid_2 = np.array([0.0, 30.0])
    monkeypatch.setattr(
        live_module, "spectral_series",
        lambda *_args, **_kwargs: (grid_2, np.array([1.0, 2.0]), True),
    )
    assert respiration_rate(1000.0, 90.0, [], []) == (None, True)


# ---------------------------------------------------------------------------
# focus_score
# ---------------------------------------------------------------------------
def test_focus_score_golden_branches_and_rounding():
    base = 1000.0
    bpm4 = _bpm_samples([60, 62, 64, 66], start=base)
    mono = base + 3
    assert focus_score(mono, bpm4) == pytest.approx(80.7, abs=0.05)
    assert focus_score(mono, bpm4, None) == pytest.approx(80.7, abs=0.05)
    assert focus_score(mono, bpm4, 55.0) == pytest.approx(82.6, abs=0.05)

    bpm_high = _bpm_samples([130] * 6, start=base)
    assert focus_score(base + 5, bpm_high, 0.0) == pytest.approx(85.5, abs=0.05)

    bpm_low = _bpm_samples([50] * 6, start=base)
    assert focus_score(base + 5, bpm_low, 100.0) == pytest.approx(93.6, abs=0.05)


def test_focus_score_window_boundary_empty_clamp_and_ddof_zero():
    base = 1000.0
    bpm4 = _bpm_samples([60, 62, 64, 66], start=base)
    # mono - 60 == 第一条样本时间 -> 4 条全部包含；再晚一点只剩 3 条 -> None
    assert focus_score(base + 60.0, bpm4, None) == pytest.approx(80.7, abs=0.05)
    assert focus_score(base + 60.0 + 1e-4, bpm4, None) is None
    assert focus_score(base + 3.0, bpm4[:3], None) is None
    assert focus_score(base + 500.0, bpm4, None) is None

    # 上限 100.0
    bpm_calm = _bpm_samples([70] * 4, start=base)
    assert focus_score(base + 3.0, bpm_calm, 55.0) == 100.0
    # 下限 0.0（高均值导致 calm=0、高方差导致 stability=0）
    bpm_extreme = _bpm_samples([230, 230, 230, 140], start=base)
    assert focus_score(base + 3.0, bpm_extreme, None) == 0.0

    # ddof=0：按总体标准差计算 stability，结果保留 1 位小数
    arr = np.asarray([60, 62, 64, 66], dtype=np.float64)
    std = float(np.std(arr))
    mean = float(np.mean(arr))
    stability = max(0.0, 100.0 - min(100.0, std * 12.0))
    calm = max(0.0, 100.0 - max(0.0, mean - 95.0) * 0.9 - max(0.0, 55.0 - mean) * 0.8)
    expected = round(max(0.0, min(100.0, 0.72 * stability + 0.28 * calm)), 1)
    assert focus_score(base + 3.0, _bpm_samples([60, 62, 64, 66], start=base), None) == expected


# ---------------------------------------------------------------------------
# MonitorRuntime 私有方法薄包装
# ---------------------------------------------------------------------------
RUNTIME_SIGNATURES = {
    "_window_rr": (
        [("self", inspect.Parameter.empty), ("mono", "float"), ("window_s", "float")],
        "tuple[list[tuple[float, float]], bool]",
    ),
    "_window_indicator": (
        [
            ("self", inspect.Parameter.empty),
            ("mono", "float"),
            ("window_s", "float"),
            ("kind", "str"),
        ],
        "tuple[float | None, bool]",
    ),
    "_spectral_series": (
        [("self", inspect.Parameter.empty), ("mono", "float"), ("window_s", "float")],
        "tuple[np.ndarray, np.ndarray, bool] | None",
    ),
    "_spectral_ratio": (
        [("self", inspect.Parameter.empty), ("mono", "float")],
        "tuple[float | None, bool]",
    ),
    "_respiration": (
        [("self", inspect.Parameter.empty), ("mono", "float")],
        "tuple[float | None, bool]",
    ),
    "_compute_focus": (
        [
            ("self", inspect.Parameter.empty),
            ("mono", "float"),
            ("rmssd", "float | None"),
        ],
        "float | None",
    ),
}


class _FakeRuntimeState:
    def __init__(self, param_values=None):
        self._bpm = [("bpm-sentinel",)]
        self._rr_real = [("rr-sentinel",)]
        self.param_values = param_values or {}
        self.param_calls = []

    def _param(self, fid: int, key: str):
        self.param_calls.append((fid, key))
        return self.param_values[(fid, key)]


def test_runtime_private_method_signatures_unchanged():
    for name, (expected_params, expected_return) in RUNTIME_SIGNATURES.items():
        sig = inspect.signature(getattr(MonitorRuntime, name))
        assert [(p.name, p.annotation) for p in sig.parameters.values()] == expected_params
        assert all(
            p.default is inspect.Parameter.empty
            and p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
            for p in sig.parameters.values()
        )
        assert sig.return_annotation == expected_return


def test_runtime_window_methods_delegate_to_live_with_exact_parameters(monkeypatch):
    fake = _FakeRuntimeState()
    sentinel_rr = ([(1000.0, 800.0), (1001.0, 850.0)], False)
    sentinel_indicator = (53.6, False)
    calls = []

    def fake_window_rr(*args, **kwargs):
        calls.append(("window_rr", args, kwargs))
        return sentinel_rr

    def fake_window_indicator(*args, **kwargs):
        calls.append(("window_indicator", args, kwargs))
        return sentinel_indicator

    monkeypatch.setattr(runtime_module.compute_live, "window_rr", fake_window_rr)
    monkeypatch.setattr(runtime_module.compute_live, "window_indicator", fake_window_indicator)

    assert MonitorRuntime._window_rr(fake, 1234.5, 30.0) is sentinel_rr
    assert MonitorRuntime._window_indicator(fake, 1234.5, 60.0, "pnn50") is sentinel_indicator
    assert fake.param_calls == []
    assert [call[0] for call in calls] == ["window_rr", "window_indicator"]
    assert all(call[2] == {} for call in calls)
    args_rr = calls[0][1]
    assert args_rr[:2] == (1234.5, 30.0)
    assert args_rr[2] is fake._bpm and args_rr[3] is fake._rr_real
    args_ind = calls[1][1]
    assert args_ind[:3] == (1234.5, 60.0, "pnn50")
    assert args_ind[3] is fake._bpm and args_ind[4] is fake._rr_real


def test_runtime_spectral_methods_delegate_to_live_with_exact_parameters(monkeypatch):
    fake = _FakeRuntimeState({(10, "window_s"): 171.25, (11, "window_s"): 132.5})
    sentinel_series = (np.array([0.0, 0.25]), np.array([800.0, 810.0]), False)
    sentinel_ratio = (12.54, False)
    sentinel_resp = (6.0, False)
    calls = []

    def fake_spectral_series(*args, **kwargs):
        calls.append(("spectral_series", args, kwargs))
        return sentinel_series

    def fake_spectral_ratio(*args, **kwargs):
        calls.append(("spectral_ratio", args, kwargs))
        return sentinel_ratio

    def fake_respiration_rate(*args, **kwargs):
        calls.append(("respiration_rate", args, kwargs))
        return sentinel_resp

    monkeypatch.setattr(runtime_module.compute_live, "spectral_series", fake_spectral_series)
    monkeypatch.setattr(runtime_module.compute_live, "spectral_ratio", fake_spectral_ratio)
    monkeypatch.setattr(runtime_module.compute_live, "respiration_rate", fake_respiration_rate)

    assert MonitorRuntime._spectral_series(fake, 2000.0, 300.0) is sentinel_series
    assert MonitorRuntime._spectral_ratio(fake, 2000.0) is sentinel_ratio
    assert MonitorRuntime._respiration(fake, 2000.0) is sentinel_resp
    assert fake.param_calls == [(10, "window_s"), (11, "window_s")]
    assert [call[0] for call in calls] == [
        "spectral_series", "spectral_ratio", "respiration_rate",
    ]
    assert all(call[2] == {} for call in calls)
    args_series = calls[0][1]
    assert args_series[:2] == (2000.0, 300.0)
    assert args_series[2] is fake._bpm and args_series[3] is fake._rr_real
    args_ratio = calls[1][1]
    assert args_ratio[:2] == (2000.0, 171.25)
    assert args_ratio[2] is fake._bpm and args_ratio[3] is fake._rr_real
    args_resp = calls[2][1]
    assert args_resp[:2] == (2000.0, 132.5)
    assert args_resp[2] is fake._bpm and args_resp[3] is fake._rr_real


def test_runtime_compute_focus_delegates_with_exact_parameters(monkeypatch):
    fake = _FakeRuntimeState()
    inputs = [(3000.0, 54.3), (3000.0, 0.0), (3000.0, None)]
    outputs = [81.2, 85.5, 80.7]
    calls = []

    def fake_focus_score(*args, **kwargs):
        calls.append((args, kwargs))
        return outputs[len(calls) - 1]

    monkeypatch.setattr(runtime_module.compute_focus, "focus_score", fake_focus_score)
    for (mono, rmssd), expected in zip(inputs, outputs):
        assert MonitorRuntime._compute_focus(fake, mono, rmssd) == expected
    assert fake.param_calls == []
    assert len(calls) == 3
    for (args, kwargs), (mono, rmssd) in zip(calls, inputs):
        assert kwargs == {}
        assert args[0] == mono
        assert args[1] is fake._bpm
        assert args[2] is rmssd or args[2] == rmssd


def test_runtime_window_wrappers_preserve_window_rr_and_spectral_series_values():
    class _State:
        pass

    state = _State()
    state._bpm = [(float(i), BASE_WALL + i, 70) for i in range(6)]
    state._rr_real = []
    pts, approx = MonitorRuntime._window_rr(state, 5.0, 30.0)
    assert approx is True
    assert pts == [(float(i), 60000.0 / 70) for i in range(6)]

    times = [60.0 * i / 29 for i in range(30)]
    state._rr_real = [(t, 900.0 + (i % 5)) for i, t in enumerate(times)]
    state._bpm = []
    series = MonitorRuntime._spectral_series(state, 60.0, 300.0)
    assert series is not None
    grid, interp, approx = series
    assert approx is False
    assert grid[0] == pytest.approx(0.0)
    assert grid[-1] == pytest.approx(60.0)
    assert len(grid) == 241
    assert interp.shape == grid.shape


def test_add_sample_keeps_call_order_and_fid_parameter_sources(tmp_path, monkeypatch):
    from heartwidget.features.activity_detect import ForegroundInfo, InputInfo, SteamLibrary
    from heartwidget.features.sedentary import NullSedentaryProbe

    class _NoopActivityProbe:
        def read(self):
            return ForegroundInfo(), InputInfo()

    base = 1700000000.0
    rt = MonitorRuntime(
        root=tmp_path,
        activity_probe=_NoopActivityProbe(),
        activity_library=SteamLibrary([]),
        sedentary_probe=NullSedentaryProbe(),
        clock=lambda: base,
    )
    try:
        rt.features.set_enabled(7, True)
        for i in range(4):
            rt.add_sample(1000.0 + i, 72, (800.0 + 20.0 * i,), wall=base + i)

        calls = []
        param_calls = []
        original_param = rt._param

        def spy_param(fid, key):
            param_calls.append((fid, key))
            return original_param(fid, key)

        monkeypatch.setattr(rt, "_param", spy_param)
        for name in ("_window_indicator", "_spectral_ratio", "_respiration", "_compute_focus"):
            original = getattr(rt, name)

            def make_spy(method_name, fn):
                def spy(*args, **kwargs):
                    result = fn(*args, **kwargs)
                    calls.append((method_name, args, kwargs, result))
                    return result

                return spy

            monkeypatch.setattr(rt, name, make_spy(name, original))

        rt.add_sample(1004.0, 75, (900.0,), wall=base + 4)

        assert [call[0] for call in calls] == [
            "_window_indicator", "_window_indicator", "_window_indicator",
            "_spectral_ratio", "_respiration", "_compute_focus",
        ]
        assert calls[0][1:3] == ((1004.0, 30.0, "rmssd"), {})
        assert calls[1][1:3] == ((1004.0, 60.0, "pnn50"), {})
        assert calls[2][1:3] == ((1004.0, 300.0, "sdnn"), {})
        assert calls[3][1:3] == ((1004.0,), {})
        assert calls[4][1:3] == ((1004.0,), {})
        rmssd = calls[0][3][0]
        assert rmssd is not None
        assert calls[5][1:3] == ((1004.0, rmssd), {})
        assert param_calls[:5] == [
            (7, "window_s"), (8, "window_s"), (9, "window_s"),
            (10, "window_s"), (11, "window_s"),
        ]
    finally:
        rt.close()