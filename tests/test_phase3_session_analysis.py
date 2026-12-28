"""阶段3第四步：单局判定与高光选择纯策略及 Runtime 薄包装保护。"""

from __future__ import annotations

import ast
import copy
import inspect
from pathlib import Path

import pytest

import heartwidget.features.runtime as runtime_module
from heartwidget.features.monitor.session_analysis import (
    pick_session_highlights,
    session_verdict,
)
from heartwidget.features.runtime import MonitorRuntime

MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "heartwidget"
    / "features"
    / "monitor"
    / "session_analysis.py"
)

BASELINE = {"days": 7, "avg_bpm": 80.0}


# ---------------------------------------------------------------------------
# 纯函数边界
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("avg_bpm", "baseline", "min_days", "expected"),
    [
        # 有足够基准：按相对基准的 delta 判定
        (106.0, BASELINE, 7, "高负荷 · 注意休息"),
        (105.0, BASELINE, 7, "兴奋 · 较高负荷"),
        (90.1, BASELINE, 7, "兴奋 · 较高负荷"),
        (90.0, BASELINE, 7, "稳定 · 状态良好"),
        (85.0, BASELINE, 7, "稳定 · 状态良好"),
        (75.0, BASELINE, 7, "稳定 · 状态良好"),
        (74.9, BASELINE, 7, "轻松 · 状态平稳"),
        # 有足够基准但 avg_bpm<=0 时仍先走基准分支
        (0.0, BASELINE, 7, "轻松 · 状态平稳"),
        # 基准天数不足/基准字段缺失：退回绝对心率判定
        (120.0, {"days": 6, "avg_bpm": 80.0}, 7, "高负荷"),
        (110.0, {"days": 6, "avg_bpm": 80.0}, 7, "投入"),
        (80.0, {"days": 6, "avg_bpm": 80.0}, 7, "投入"),
        (79.9, {"days": 6, "avg_bpm": 80.0}, 7, "平稳"),
        (0.0, {}, 7, "数据不足"),
        (-1.0, {"days": 7, "avg_bpm": None}, 7, "数据不足"),
        (79.9, {"days": 7}, 7, "平稳"),
        # min_days 下限 max(1, int(min_days))
        (106.0, {"days": 1, "avg_bpm": 80.0}, 0, "高负荷 · 注意休息"),
        (80.0, {"days": 0, "avg_bpm": 80.0}, 0, "投入"),
        # 字符串数值按原逻辑转换
        (106.0, {"days": "7", "avg_bpm": "80.0"}, 7, "高负荷 · 注意休息"),
    ],
)
def test_session_verdict_thresholds_and_baseline_boundaries(
    avg_bpm, baseline, min_days, expected
):
    before = copy.deepcopy(baseline)
    assert session_verdict(avg_bpm, baseline, min_days) == expected
    assert baseline == before


def test_pick_session_highlights_empty_or_non_positive_samples():
    assert pick_session_highlights([], {}, 7, delta_bpm=15.0, gap_s=60.0) == []
    assert pick_session_highlights(
        [(0.0, 0), (10.0, -5), (20.0, 0)], {}, 7, delta_bpm=15.0, gap_s=60.0
    ) == []


def test_pick_session_highlights_fewer_than_five_uses_max_and_local_peak():
    samples = [(0.0, 70), (10.0, 90), (20.0, 80), (30.0, 85)]
    baseline = {"days": 0, "avg_bpm": 0.0}
    before = copy.deepcopy(samples)
    before_baseline = copy.deepcopy(baseline)
    result = pick_session_highlights(
        samples, baseline, 7, delta_bpm=15.0, gap_s=60.0
    )
    assert result == [{"ts": 10.0, "bpm": 90, "note": "超过本局 90% 分位"}]
    assert samples == before
    assert baseline == before_baseline
    assert all(isinstance(item["ts"], float) and isinstance(item["bpm"], int) for item in result)


def test_pick_session_highlights_endpoints_are_eligible_peaks():
    assert pick_session_highlights(
        [(0.0, 50), (10.0, 100)], {}, 7, delta_bpm=15.0, gap_s=60.0
    ) == [{"ts": 10.0, "bpm": 100, "note": "超过本局 90% 分位"}]


def test_pick_session_highlights_five_or_more_uses_p90_percentile():
    # 11 个正值时 np.percentile 的 90% 分位为排序后第 10 个值（110），而非最大值 130。
    samples = [
        (0.0, 110), (10.0, 90), (20.0, 100), (30.0, 80),
        (40.0, 95), (50.0, 85), (60.0, 105), (70.0, 80),
        (80.0, 90), (90.0, 85), (100.0, 130),
    ]
    result = pick_session_highlights(
        samples, {}, 7, delta_bpm=15.0, gap_s=10.0
    )
    assert result == [
        {"ts": 0.0, "bpm": 110, "note": "超过本局 90% 分位"},
        {"ts": 100.0, "bpm": 130, "note": "超过本局 90% 分位"},
    ]


def test_pick_session_highlights_ignores_non_positive_samples_as_candidates():
    samples = [(0.0, 0), (10.0, 80), (20.0, 0), (30.0, 100), (40.0, 0), (50.0, 90)]
    result = pick_session_highlights(
        samples, {}, 7, delta_bpm=15.0, gap_s=60.0
    )
    assert result == [{"ts": 30.0, "bpm": 100, "note": "超过本局 90% 分位"}]


def test_pick_session_highlights_gap_threshold_is_strict_less_than():
    samples = [(0.0, 100), (10.0, 50), (20.0, 100), (30.0, 50), (40.0, 100)]
    result = pick_session_highlights(
        samples, {}, 7, delta_bpm=15.0, gap_s=40.0
    )
    assert result == [
        {"ts": 0.0, "bpm": 100, "note": "超过本局 90% 分位"},
        {"ts": 40.0, "bpm": 100, "note": "超过本局 90% 分位"},
    ]


def test_pick_session_highlights_baseline_days_min_days_and_baseline_threshold():
    # 基准天数不足：即使 baseline.avg_bpm 很高也不抬高阈值
    samples = [(0.0, 70), (10.0, 90), (20.0, 80)]
    result = pick_session_highlights(
        samples, {"days": 3, "avg_bpm": 200.0}, 7, delta_bpm=20.0, gap_s=60.0
    )
    assert result == [{"ts": 10.0, "bpm": 90, "note": "超过本局 90% 分位"}]

    # 基准足够且 base_rest+delta 高于 p90 与全部样本：无局部峰值通过，回退本局峰值
    result = pick_session_highlights(
        samples, {"days": 10, "avg_bpm": 80.0}, 7, delta_bpm=20.0, gap_s=60.0
    )
    assert result == [{"ts": 10.0, "bpm": 90, "note": "本局峰值"}]


def test_pick_session_highlights_fallback_picks_first_maximum():
    samples = [(0.0, 70), (10.0, 95), (20.0, 95), (30.0, 60), (40.0, 95)]
    result = pick_session_highlights(
        samples, {"days": 10, "avg_bpm": 200.0}, 7, delta_bpm=20.0, gap_s=60.0
    )
    assert result == [{"ts": 10.0, "bpm": 95, "note": "本局峰值"}]


# ---------------------------------------------------------------------------
# 纯模块 AST 边界
# ---------------------------------------------------------------------------
def test_session_analysis_module_is_pure_and_dependency_narrow():
    tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module or "")
    assert imports == {"__future__", "numpy"}

    functions = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    assert functions == ["session_verdict", "pick_session_highlights"]
    assert not [n for n in tree.body if isinstance(n, ast.ClassDef)]
    forbidden = (ast.With, ast.Try, ast.Raise, ast.Global, ast.Nonlocal, ast.Await, ast.Yield)
    assert not [n for n in ast.walk(tree) if isinstance(n, forbidden)]

    calls = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert calls <= {
        "int", "float", "max", "len", "enumerate",
        "np.percentile",
        "baseline.get",
        "picked.append",
    }


# ---------------------------------------------------------------------------
# Runtime 薄包装：签名、参数读取时机、透传与异常传播
# ---------------------------------------------------------------------------
class _ParamSpy:
    def __init__(self, values=None, fail_key=None, error=None):
        self.values = dict(values or {})
        self.fail_key = fail_key
        self.error = error
        self.calls: list[tuple[int, str]] = []

    def _param(self, fid, key):
        self.calls.append((fid, key))
        if self.fail_key == key:
            raise self.error
        return self.values[(fid, key)]


def test_runtime_wrapper_signatures_are_unchanged():
    verdict_sig = inspect.signature(MonitorRuntime._verdict)
    assert list(verdict_sig.parameters) == ["avg_bpm", "baseline", "min_days"]
    assert all(
        p.default is inspect.Parameter.empty
        and p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        for p in verdict_sig.parameters.values()
    )
    assert [p.annotation for p in verdict_sig.parameters.values()] == ["float", "dict", "int"]
    assert verdict_sig.return_annotation == "str"

    pick_sig = inspect.signature(MonitorRuntime._pick_highlights)
    assert list(pick_sig.parameters) == ["self", "samples", "baseline", "min_days"]
    assert all(
        p.default is inspect.Parameter.empty
        and p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        for p in pick_sig.parameters.values()
    )
    assert [p.annotation for p in pick_sig.parameters.values()] == [
        inspect.Parameter.empty, "list[tuple[float, int]]", "dict", "int",
    ]
    assert pick_sig.return_annotation == "list[dict]"


def test_runtime_verdict_delegates_exact_arguments(monkeypatch):
    calls = []
    sentinel = object()

    def fake_session_verdict(avg_bpm, baseline, min_days):
        calls.append((avg_bpm, baseline, min_days))
        return sentinel

    monkeypatch.setattr(runtime_module, "session_verdict", fake_session_verdict)
    baseline = {"days": 7, "avg_bpm": 80.0}
    assert MonitorRuntime._verdict(90.5, baseline, 5) is sentinel
    assert calls == [(90.5, baseline, 5)]


def test_runtime_pick_highlights_reads_params_in_order_and_delegates(monkeypatch):
    calls = []
    sentinel = [{"ts": 1.0, "bpm": 88, "note": "sentinel"}]

    def fake_pick(samples, baseline, min_days, *, delta_bpm, gap_s):
        calls.append((samples, baseline, min_days, delta_bpm, gap_s))
        return sentinel

    monkeypatch.setattr(runtime_module, "pick_session_highlights", fake_pick)
    spy = _ParamSpy({(22, "delta_bpm"): 12.5, (22, "gap_min"): 0.5})
    samples = [(1.0, 88)]
    baseline = {"days": 8, "avg_bpm": 70.0}
    assert MonitorRuntime._pick_highlights(spy, samples, baseline, 7) is sentinel
    assert spy.calls == [(22, "delta_bpm"), (22, "gap_min")]
    assert calls == [(samples, baseline, 7, 12.5, 30.0)]


@pytest.mark.parametrize(
    "samples",
    [
        [],
        [(0.0, 0)],
        [(0.0, -5), (10.0, 0)],
    ],
)
def test_runtime_pick_highlights_no_positive_samples_reads_no_params(
    monkeypatch, samples
):
    def fail_pick(*_args, **_kwargs):
        raise AssertionError("无正样本时不应调用纯函数")

    monkeypatch.setattr(runtime_module, "pick_session_highlights", fail_pick)
    spy = _ParamSpy()
    assert MonitorRuntime._pick_highlights(spy, samples, {}, 7) == []
    assert spy.calls == []


def test_runtime_pick_highlights_param_exception_propagates_unchanged():
    error = RuntimeError("参数读取失败")
    spy = _ParamSpy({(22, "delta_bpm"): 15}, fail_key="gap_min", error=error)
    with pytest.raises(RuntimeError) as excinfo:
        MonitorRuntime._pick_highlights(spy, [(1.0, 88)], {}, 7)
    assert excinfo.value is error
    assert spy.calls == [(22, "delta_bpm"), (22, "gap_min")]

    error_first = ValueError("delta 失败")
    spy_first = _ParamSpy(fail_key="delta_bpm", error=error_first)
    with pytest.raises(ValueError) as excinfo:
        MonitorRuntime._pick_highlights(spy_first, [(1.0, 88)], {}, 7)
    assert excinfo.value is error_first
    assert spy_first.calls == [(22, "delta_bpm")]


def test_runtime_pick_highlights_pure_exception_propagates(monkeypatch):
    error = RuntimeError("纯函数失败")

    def fail_pick(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(runtime_module, "pick_session_highlights", fail_pick)
    spy = _ParamSpy({(22, "delta_bpm"): 15, (22, "gap_min"): 1})
    with pytest.raises(RuntimeError) as excinfo:
        MonitorRuntime._pick_highlights(spy, [(1.0, 88)], {}, 7)
    assert excinfo.value is error
    assert spy.calls == [(22, "delta_bpm"), (22, "gap_min")]