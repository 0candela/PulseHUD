"""阶段 1：compute.hrv.metrics_from_rr(rr) 共享原语与 HRVCalculator 兼容接口测试。"""

from __future__ import annotations

import inspect

import numpy as np
import pytest

from heartwidget.compute.hrv import HRVCalculator, metrics_from_rr


def test_metrics_from_rr_returns_unrounded_values_in_original_order():
    rr = np.array([800.0, 900.0, 830.0], dtype=np.float64)
    diffs = np.diff(rr)
    expected = (
        float(np.sqrt(np.mean(diffs * diffs))),
        float(np.std(rr, ddof=1)),
        float(np.mean(np.abs(diffs) > 50.0) * 100.0),
    )

    got = metrics_from_rr(rr)

    assert got == expected
    assert got[0] != round(got[0], 1)
    assert got[1] != round(got[1], 1)


def test_metrics_from_rr_empty_and_too_short_inputs():
    assert metrics_from_rr(np.array([], dtype=np.float64)) == (0.0, 0.0, 0.0)
    assert metrics_from_rr(np.array([800.0], dtype=np.float64)) == (0.0, 0.0, 0.0)
    assert metrics_from_rr(np.array([800.0, 800.0], dtype=np.float64)) == (0.0, 0.0, 0.0)


def test_metrics_from_rr_pnn50_uses_strictly_greater_than_50ms():
    assert metrics_from_rr(np.array([800.0, 850.0, 900.0]))[2] == 0.0
    assert metrics_from_rr(np.array([800.0, 850.0, 901.0]))[2] == 50.0


def test_metrics_from_rr_rejects_python_list_with_original_attribute_error():
    rr = [800.0, 900.0, 830.0]
    with pytest.raises(AttributeError):
        metrics_from_rr(rr)
    with pytest.raises(AttributeError):
        HRVCalculator._metrics_from_rr(rr)


def test_metrics_from_rr_rejects_python_tuple_with_original_attribute_error():
    rr = (800.0, 900.0, 830.0)
    with pytest.raises(AttributeError):
        metrics_from_rr(rr)
    with pytest.raises(AttributeError):
        HRVCalculator._metrics_from_rr(rr)


def test_hrv_calculator_keeps_original_interface_and_delegates():
    sig = inspect.signature(HRVCalculator)
    assert list(sig.parameters) == ["window_s", "fs", "min_samples"]
    assert sig.parameters["window_s"].default == 120.0
    assert sig.parameters["fs"].default == 4.0
    assert sig.parameters["min_samples"].default == 10
    for name in ("reset", "add", "compute"):
        assert callable(getattr(HRVCalculator, name))

    rr = np.array([800.0, 900.0, 830.0], dtype=np.float64)
    assert HRVCalculator._metrics_from_rr(rr) == metrics_from_rr(rr)
    assert HRVCalculator()._metrics_from_rr(rr) == metrics_from_rr(rr)