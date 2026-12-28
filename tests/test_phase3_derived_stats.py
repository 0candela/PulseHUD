"""阶段 3 第三步：DerivedStats 只读聚合器与 Runtime 查询迁移测试。"""

from __future__ import annotations

import ast
import logging
import time
from pathlib import Path

import pytest

from heartwidget import paths
from heartwidget.data.health_store import HealthStore
from heartwidget.features.activity_detect import NullProbe, SteamLibrary
from heartwidget.features.monitor.derived import DerivedStats
from heartwidget.features.runtime import MonitorRuntime
from heartwidget.features.sedentary import NullSedentaryProbe
from heartwidget.features.store import FeatureStore

ROOT = Path(__file__).resolve().parents[1]
DERIVED_PATH = ROOT / "heartwidget" / "features" / "monitor" / "derived.py"
RUNTIME_PATH = ROOT / "heartwidget" / "features" / "runtime.py"
READ_METHODS = {"baseline", "daily_stats", "trend", "hour_distribution", "series_since"}
WRITE_METHODS = {
    "insert_sample", "upsert_daily", "create_session", "finish_session",
    "add_highlight", "cleanup_before", "flush", "close", "delete_old_sessions",
}


def _day_ts() -> float:
    return time.mktime((2026, 12, 27, 12, 0, 0, 0, 0, -1))


class StoreFailure(RuntimeError):
    pass


class FakeReadStore:
    """只记录只读聚合调用并返回预设值的假 HealthStore；不访问 SQLite。"""

    def __init__(self, baseline=None, daily=None, trend=None, hourly=None, series=None) -> None:
        self.results = {
            "baseline": baseline if baseline is not None else {},
            "daily_stats": daily if daily is not None else {},
            "trend": trend if trend is not None else [],
            "hour_distribution": hourly if hourly is not None else [],
            "series_since": series if series is not None else [],
        }
        self.calls: list[tuple[str, tuple, dict]] = []
        self.fail: dict[str, Exception] = {}

    def _call(self, name: str, args: tuple, kwargs: dict):
        self.calls.append((name, args, kwargs))
        if name in self.fail:
            raise self.fail[name]
        return self.results[name]

    def baseline(self, before_day, days):
        return self._call("baseline", (before_day, days), {})

    def daily_stats(self, day, *, high_bpm=118, high_delta=30, resting_bpm=None):
        return self._call("daily_stats", (day,), {
            "high_bpm": high_bpm, "high_delta": high_delta, "resting_bpm": resting_bpm,
        })

    def trend(self, end_day, days):
        return self._call("trend", (end_day, days), {})

    def hour_distribution(self, day, period=False, *, high_bpm=None, high_delta=30,
                          resting_bpm=None):
        return self._call("hour_distribution", (day, period), {
            "high_bpm": high_bpm, "high_delta": high_delta, "resting_bpm": resting_bpm,
        })

    def series_since(self, day, since_ts, until_ts=None):
        return self._call("series_since", (day, since_ts, until_ts), {})


class TrapStore:
    """构造 DerivedStats 时一旦访问 store 的任何属性就立即失败。"""

    def __getattr__(self, name):
        raise AssertionError(f"DerivedStats 构造时不应访问 store.{name}")


# ----------------------------------------------------------------------
# 纯单元：接口、参数透传、查询顺序、异常原样传播
# ----------------------------------------------------------------------
def test_derived_stats_constructor_does_not_query_store_and_holds_only_store():
    store = TrapStore()
    stats = DerivedStats(store)
    assert vars(stats) == {"store": store}
    assert not hasattr(stats, "_state")
    assert not hasattr(stats, "_writer")


def test_derived_stats_delegates_exact_queries_and_returns_store_results():
    baseline = {"days": 5, "avg_bpm": 70.0, "resting_bpm": 58.0}
    daily = {"sample_count": 12, "avg_bpm": 72.0}
    trend = [{"day": "2026-12-27", "avg_bpm": 72.0}]
    hourly = [{"label": "上午", "total": 3}]
    series = [(100.0, 70, None)]
    store = FakeReadStore(baseline=baseline, daily=daily, trend=trend,
                          hourly=hourly, series=series)
    stats = DerivedStats(store)

    assert stats.baseline("2026-12-27", "7") is baseline
    assert stats.daily_stats("2026-12-27", high_bpm=120, high_delta=25,
                             resting_bpm=60.0) is daily
    assert stats.daily_stats("2026-12-27", high_bpm=120, high_delta=25) is daily
    assert stats.trend("2026-12-27", "30") is trend
    assert stats.hour_distribution("2026-12-27", True, high_bpm=120,
                                   high_delta=25, resting_bpm=60.0) is hourly
    assert stats.hour_distribution("2026-12-27", False, high_bpm=None,
                                   high_delta=25) is hourly
    assert stats.series_since("2026-12-27", 10.0, 20.0) is series
    assert stats.series_since("2026-12-27", 10.0) is series

    assert store.calls == [
        ("baseline", ("2026-12-27", 7), {}),
        ("daily_stats", ("2026-12-27",), {
            "high_bpm": 120, "high_delta": 25, "resting_bpm": 60.0}),
        ("daily_stats", ("2026-12-27",), {
            "high_bpm": 120, "high_delta": 25, "resting_bpm": None}),
        ("trend", ("2026-12-27", 30), {}),
        ("hour_distribution", ("2026-12-27", True), {
            "high_bpm": 120, "high_delta": 25, "resting_bpm": 60.0}),
        ("hour_distribution", ("2026-12-27", False), {
            "high_bpm": None, "high_delta": 25, "resting_bpm": None}),
        ("series_since", ("2026-12-27", 10.0, 20.0), {}),
        ("series_since", ("2026-12-27", 10.0, None), {}),
    ]


def test_body_state_query_order_and_exact_four_field_formula():
    baseline = {"days": 7, "avg_bpm": 76.25, "resting_bpm": 61.0}
    daily = {"avg_bpm": 78.125, "sample_count": 9}
    store = FakeReadStore(baseline=baseline, daily=daily)
    stats = DerivedStats(store)

    result = stats.body_state("2026-12-27", baseline_days=7, min_days=3)

    assert store.calls == [
        ("baseline", ("2026-12-27", 7), {}),
        ("daily_stats", ("2026-12-27",), {
            "high_bpm": 118, "high_delta": 30, "resting_bpm": None}),
    ]
    assert list(result.keys()) == ["label", "days", "avg_bpm", "today_avg"]
    assert result == {
        "label": "正常", "days": 7, "avg_bpm": 76.25, "today_avg": 78.125,
    }


@pytest.mark.parametrize(
    ("baseline", "daily", "min_days", "expected"),
    [
        ({"days": 2, "avg_bpm": 70.0}, {"avg_bpm": 72.0}, 3, "基准积累中"),
        ({"days": 3, "avg_bpm": 0.0}, {"avg_bpm": 72.0}, 3, "基准积累中"),
        ({"days": 3, "avg_bpm": None}, {"avg_bpm": 72.0}, 3, "基准积累中"),
        ({"days": 3, "avg_bpm": 70.0}, {"avg_bpm": 0.0}, 3, "正常"),
        ({"days": 3, "avg_bpm": 70.0}, {"avg_bpm": None}, 3, "正常"),
        ({"days": 3, "avg_bpm": 70.0}, {"avg_bpm": -5.0}, 3, "正常"),
        ({"days": 3, "avg_bpm": 100.0}, {"avg_bpm": 97.0}, 3, "轻松"),
        ({"days": 3, "avg_bpm": 100.0}, {"avg_bpm": 96.0}, 3, "轻松"),
        ({"days": 3, "avg_bpm": 100.0}, {"avg_bpm": 97.01}, 3, "正常"),
        ({"days": 3, "avg_bpm": 100.0}, {"avg_bpm": 105.0}, 3, "正常"),
        ({"days": 3, "avg_bpm": 100.0}, {"avg_bpm": 105.01}, 3, "偏紧张"),
        ({"days": 3, "avg_bpm": 100.0}, {"avg_bpm": 112.0}, 3, "偏紧张"),
        ({"days": 3, "avg_bpm": 100.0}, {"avg_bpm": 112.01}, 3, "需休息"),
        ({"days": "4", "avg_bpm": "70.5"}, {"avg_bpm": "70.5"}, 3, "正常"),
    ],
)
def test_body_state_thresholds_and_none_handling(baseline, daily, min_days, expected):
    store = FakeReadStore(baseline=baseline, daily=daily)
    result = DerivedStats(store).body_state(
        "2026-12-27", baseline_days=7, min_days=min_days)
    assert result["label"] == expected
    assert set(result) == {"label", "days", "avg_bpm", "today_avg"}
    assert isinstance(result["days"], int)
    assert isinstance(result["avg_bpm"], float)
    assert isinstance(result["today_avg"], float)
    assert store.calls[0][0] == "baseline"
    assert store.calls[1][0] == "daily_stats"


@pytest.mark.parametrize(
    ("method", "args", "kwargs", "failing_call"),
    [
        ("baseline", ("2026-12-27", 7), {}, "baseline"),
        ("body_state", ("2026-12-27",), {"baseline_days": 7, "min_days": 3}, "baseline"),
        ("body_state", ("2026-12-27",), {"baseline_days": 7, "min_days": 3}, "daily_stats"),
        ("daily_stats", ("2026-12-27",), {"high_bpm": 118, "high_delta": 30}, "daily_stats"),
        ("trend", ("2026-12-27", 7), {}, "trend"),
        ("hour_distribution", ("2026-12-27", False), {
            "high_bpm": 118, "high_delta": 30}, "hour_distribution"),
        ("series_since", ("2026-12-27", 1.0, 2.0), {}, "series_since"),
    ],
)
def test_derived_stats_propagates_store_exceptions_unchanged(
        method, args, kwargs, failing_call):
    error = StoreFailure(failing_call)
    store = FakeReadStore(baseline={"days": 3, "avg_bpm": 70.0},
                          daily={"avg_bpm": 70.0})
    store.fail[failing_call] = error
    stats = DerivedStats(store)

    with pytest.raises(StoreFailure) as excinfo:
        getattr(stats, method)(*args, **kwargs)

    assert excinfo.value is error
    assert [c[0] for c in store.calls] == (
        ["baseline", "daily_stats"] if method == "body_state" and failing_call == "daily_stats"
        else [failing_call]
    )


def test_derived_stats_ast_guard_is_read_only_and_dependency_narrow():
    tree = ast.parse(DERIVED_PATH.read_text(encoding="utf-8"))
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add((node.module or "", node.level))

    assert imports == {("__future__", 0), ("data.health_store", 3)}
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    assert [c.name for c in classes] == ["DerivedStats"]
    methods = {n.name for n in classes[0].body if isinstance(n, ast.FunctionDef)}
    assert methods == {
        "__init__", "baseline", "body_state", "daily_stats", "trend",
        "hour_distribution", "series_since",
    }

    forbidden_nodes = (
        ast.With, ast.AsyncWith, ast.Try, ast.ExceptHandler, ast.Lambda,
        ast.AsyncFunctionDef, ast.Global, ast.Nonlocal,
    )
    assert not any(isinstance(n, forbidden_nodes) for n in ast.walk(tree))

    store_attrs = set()
    owner_attrs = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        if (isinstance(node.value, ast.Name) and node.value.id == "self"):
            owner_attrs.add(node.attr)
        elif isinstance(node.value, ast.Attribute) and isinstance(node.value.value, ast.Name) \
                and node.value.value.id == "self" and node.value.attr == "store":
            store_attrs.add(node.attr)
        elif node.attr in (WRITE_METHODS | {
            "_state", "_writer", "_clock", "_values_cache", "_body_cache",
            "_dashboard_cache", "_trend_cache", "transaction", "connect", "lock",
        }):
            raise AssertionError(f"DerivedStats 不应访问 {node.attr}")

    assert owner_attrs <= {"store", "baseline", "daily_stats", "get", "body_state"}
    assert store_attrs == READ_METHODS
    assert not (store_attrs & WRITE_METHODS)


# ----------------------------------------------------------------------
# Runtime 接入：真实临时 SQLite + 仅用于记录读取调用的子类
# ----------------------------------------------------------------------
class RecordingHealthStore(HealthStore):
    """真实临时 SQLite，仅记录查询/刷新写入调用，供合成数据测试使用。"""

    def __init__(self, path: str | Path) -> None:
        self.calls: list[str] = []
        self.call_args: list[tuple[str, tuple, dict]] = []
        self.fail_once: dict[str, int] = {}
        self.constructor_calls: list[str] = []
        super().__init__(path)

    def _record(self, name: str, args: tuple, kwargs: dict) -> None:
        self.calls.append(name)
        self.call_args.append((name, args, kwargs))
        remaining = self.fail_once.get(name, 0)
        if remaining > 0:
            self.fail_once[name] = remaining - 1
            raise StoreFailure(name)

    def baseline(self, before_day, days):
        self._record("baseline", (before_day, days), {})
        return super().baseline(before_day, days)

    def daily_stats(self, day, *, high_bpm=118, high_delta=30, resting_bpm=None):
        self._record("daily_stats", (day,), {
            "high_bpm": high_bpm, "high_delta": high_delta, "resting_bpm": resting_bpm})
        return super().daily_stats(day, high_bpm=high_bpm, high_delta=high_delta,
                                   resting_bpm=resting_bpm)

    def trend(self, end_day, days):
        self._record("trend", (end_day, days), {})
        return super().trend(end_day, days)

    def hour_distribution(self, day, period=False, *, high_bpm=None, high_delta=30,
                          resting_bpm=None):
        self._record("hour_distribution", (day, period), {
            "high_bpm": high_bpm, "high_delta": high_delta, "resting_bpm": resting_bpm})
        return super().hour_distribution(day, period, high_bpm=high_bpm,
                                         high_delta=high_delta, resting_bpm=resting_bpm)

    def series_since(self, day, since_ts, until_ts=None):
        self._record("series_since", (day, since_ts, until_ts), {})
        return super().series_since(day, since_ts, until_ts)

    def upsert_daily(self, day, **fields):
        self._record("upsert_daily", (day,), dict(fields))
        return super().upsert_daily(day, **fields)

    def insert_sample(self, **kwargs):
        self._record("insert_sample", (), dict(kwargs))
        return super().insert_sample(**kwargs)


def _build_runtime(tmp_path: Path):
    root = tmp_path / "runtime"
    (root / "用户数据").mkdir(parents=True, exist_ok=True)
    store = RecordingHealthStore(paths.health_db_file(root))
    rt = MonitorRuntime(
        root=root,
        store=store,
        feature_store=FeatureStore(None),
        notify=lambda *_args, **_kwargs: None,
        clock=_day_ts,
        activity_probe=NullProbe(),
        activity_library=SteamLibrary([]),
        sedentary_probe=NullSedentaryProbe(),
    )
    store.constructor_calls = list(store.calls)
    store.calls.clear()
    store.call_args.clear()
    return rt, store


def _reads(store: RecordingHealthStore, calls: list[str] | None = None) -> list[str]:
    source = store.calls if calls is None else calls
    return [name for name in source if name in READ_METHODS]


def _clear(store: RecordingHealthStore) -> None:
    store.calls.clear()
    store.call_args.clear()


def test_runtime_constructor_and_add_sample_query_baseline(tmp_path):
    rt, store = _build_runtime(tmp_path)
    try:
        # 构造期: body_state(baseline+daily_stats) + 看板刷新(baseline+daily_stats+trend)
        # + Writer.upsert_daily；没有额外查询。
        assert store.constructor_calls.count("baseline") == 2
        assert store.constructor_calls.count("daily_stats") == 2
        assert store.constructor_calls.count("trend") == 1
        assert store.constructor_calls.count("upsert_daily") == 1
        assert _reads(store, store.constructor_calls) == [
            "baseline", "daily_stats", "baseline", "daily_stats", "trend",
        ]

        _clear(store)
        rt.add_sample(1000.0, 72, (), wall=_day_ts() + 31.0)
        reads = _reads(store)
        assert reads == ["baseline", "daily_stats", "baseline", "daily_stats", "trend"]
        assert reads.count("baseline") == 2
        assert reads.count("daily_stats") == 2
        assert reads.count("trend") == 1
        assert store.calls.count("insert_sample") == 1
        assert store.calls.count("upsert_daily") == 1
        assert rt.store is rt._writer.store is rt._derived.store
    finally:
        rt.close()


def test_runtime_read_endpoints_call_derived_with_expected_query_order(tmp_path):
    rt, store = _build_runtime(tmp_path)
    try:
        _clear(store)
        rt._compute_body_state(rt._day)
        assert _reads(store) == ["baseline", "daily_stats"]

        _clear(store)
        rt.body_state()
        assert _reads(store) == ["baseline", "daily_stats"]

        _clear(store)
        rt._pressure_kwargs(rt._day)
        assert _reads(store) == ["baseline"]

        _clear(store)
        rt.daily_dashboard()
        assert _reads(store) == ["baseline", "daily_stats"]

        _clear(store)
        rt.hour_distribution()
        assert _reads(store) == ["baseline", "hour_distribution"]

        _clear(store)
        rt.trend(5)
        assert _reads(store) == ["trend"]

        _clear(store)
        rt._sample_series(_day_ts(), _day_ts() + 60.0)
        assert _reads(store) == ["series_since"]

        _clear(store)
        rt.focus_series(120.0)
        assert _reads(store) == ["series_since"]

        _clear(store)
        rt.bpm_series(180.0)
        assert _reads(store) == ["series_since"]
    finally:
        rt.close()


def test_runtime_generate_daily_report_and_end_game_session_query_order(tmp_path):
    rt, store = _build_runtime(tmp_path)
    try:
        _clear(store)
        report = rt.generate_daily_report()
        assert Path(report).name == f"{rt._day}.html"
        assert _reads(store) == [
            "baseline",                          # line 959 baseline
            "baseline", "daily_stats",          # _pressure_kwargs + stats
            "baseline", "daily_stats",          # _compute_body_state
            "baseline", "hour_distribution",    # _pressure_kwargs + hourly
            "trend",                            # 趋势
        ]
        assert _reads(store).count("baseline") == 4
        assert _reads(store).count("daily_stats") == 2
        assert store.calls.count("hour_distribution") == 1
        assert store.calls.count("trend") == 1
        assert store.calls.count("upsert_daily") == 1

        assert rt.start_game_session() is True
        _clear(store)
        stats = rt.end_game_session()
        assert stats is not None
        assert _reads(store) == ["baseline", "baseline", "daily_stats"]
        assert _reads(store).count("baseline") == 2
        assert _reads(store).count("daily_stats") == 1
    finally:
        rt.close()


def test_runtime_refresh_records_exact_query_order_and_writer_upsert(tmp_path):
    rt, store = _build_runtime(tmp_path)
    try:
        _clear(store)
        rt._refresh_derived_locked(_day_ts(), force=True)
        assert _reads(store) == [
            "baseline", "daily_stats", "baseline", "daily_stats", "trend",
        ]
        assert store.calls.count("upsert_daily") == 1
    finally:
        rt.close()


def test_runtime_sample_series_same_day_and_cross_day_order(tmp_path):
    rt, store = _build_runtime(tmp_path)
    try:
        _clear(store)
        rt._sample_series(_day_ts(), _day_ts() + 10.0)
        assert _reads(store) == ["series_since"]

        _clear(store)
        start = _day_ts() - 20.0 * 3600.0
        end = _day_ts() + 60.0
        rt._sample_series(start, end)
        assert _reads(store) == ["series_since", "series_since"]
        assert [c[1][0] for c in store.call_args if c[0] == "series_since"] == sorted({
            time.strftime("%Y-%m-%d", time.localtime(start)),
            time.strftime("%Y-%m-%d", time.localtime(end)),
        })
        for _, args, _kwargs in store.call_args:
            assert args[1:] == (start, end)
    finally:
        rt.close()


def test_runtime_refresh_failure_keeps_original_partial_backfill_rules(tmp_path, caplog):
    rt, store = _build_runtime(tmp_path)
    try:
        # 1) 第二段 trend 失败：身体状态、日看板已算出仍回填，趋势回填 []。
        rt._body_cache = {"label": "old"}
        rt._dashboard_cache = {"sample_count": 999}
        rt._trend_cache = [{"day": "old"}]
        rt._last_wall = _day_ts() + 123.0
        store.fail_once["trend"] = 1
        _clear(store)
        caplog.clear()
        with caplog.at_level(logging.ERROR):
            rt._refresh_derived_locked(_day_ts(), force=True)
        assert rt._last_derived_wall == _day_ts() + 123.0
        assert rt._body_cache.get("label") != "old"
        assert rt._dashboard_cache.get("sample_count") == 0
        assert rt._trend_cache == []
        assert "刷新每日看板失败" in caplog.text
        assert "刷新身体状态失败" not in caplog.text

        # 2) 第一段身体状态失败：旧 _body_cache 保留；第二段看板/趋势照常回填。
        rt._body_cache = {"label": "old-body"}
        rt._dashboard_cache = {"sample_count": 888}
        rt._trend_cache = [{"day": "old-trend"}]
        rt._last_wall = _day_ts() + 456.0
        store.fail_once["baseline"] = 1
        _clear(store)
        caplog.clear()
        with caplog.at_level(logging.ERROR):
            rt._refresh_derived_locked(_day_ts(), force=True)
        assert rt._body_cache == {"label": "old-body"}
        assert rt._dashboard_cache.get("sample_count") == 0
        assert rt._trend_cache != [{"day": "old-trend"}]
        assert "刷新身体状态失败" in caplog.text
        assert "刷新每日看板失败" not in caplog.text

        # 3) 看板已算出但 Writer.upsert_daily 失败：已计算的三项缓存仍回填。
        rt._body_cache = {"label": "old-body-2"}
        rt._dashboard_cache = {"sample_count": 777}
        rt._trend_cache = [{"day": "old-trend-2"}]
        rt._last_wall = _day_ts() + 789.0
        store.fail_once["upsert_daily"] = 1
        _clear(store)
        caplog.clear()
        with caplog.at_level(logging.ERROR):
            rt._refresh_derived_locked(_day_ts(), force=True)
        assert rt._body_cache.get("label") != "old-body-2"
        assert rt._dashboard_cache.get("sample_count") == 0
        assert rt._trend_cache != [{"day": "old-trend-2"}]
        assert "刷新每日看板失败" in caplog.text
        assert "刷新身体状态失败" not in caplog.text
    finally:
        rt.close()


def test_runtime_has_no_direct_health_store_read_calls_and_shares_writer_store():
    tree = ast.parse(RUNTIME_PATH.read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef)
               and n.name == "MonitorRuntime")
    direct_store_calls = []
    all_store_refs = []
    for node in ast.walk(cls):
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id == "self" and node.attr == "store"):
            all_store_refs.append(node.lineno)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Attribute)
                and isinstance(node.func.value.value, ast.Name)
                and node.func.value.value.id == "self"
                and node.func.value.attr == "store"):
            direct_store_calls.append(node.func.attr)

    assert direct_store_calls == []
    # self.store 仅保留：构造函数赋值、交给 Writer、交给 DerivedStats。
    assert len(all_store_refs) == 3