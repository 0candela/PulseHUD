"""阶段 3 第二步：MonitorWriter 写入协调职责测试。"""

from __future__ import annotations

import ast
import inspect
import logging
import time
from pathlib import Path

import pytest

import heartwidget.features.monitor.writer as writer_module
from heartwidget import paths
from heartwidget.data.health_store import HealthStore
from heartwidget.features import runtime as runtime_module
from heartwidget.features.monitor.writer import MonitorWriter
from heartwidget.features.runtime import MonitorRuntime

ROOT = Path(__file__).resolve().parents[1]
WRITER_PATH = ROOT / "heartwidget" / "features" / "monitor" / "writer.py"
RUNTIME_PATH = ROOT / "heartwidget" / "features" / "runtime.py"

RUNTIME_STORE_READ_METHODS = {
    "baseline", "daily_stats", "hour_distribution", "trend", "series_since",
}
RUNTIME_STORE_WRITE_METHODS = {
    "insert_sample", "upsert_daily", "create_session", "finish_session",
    "add_highlight", "cleanup_before", "flush", "close", "delete_old_sessions",
}


class StoreError(RuntimeError):
    pass


class RecordingStore:
    """记录全部写方法调用的假 HealthStore；不访问文件系统或 SQLite。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []
        self.fail: set[str] = set()
        self.flush_hook = None
        self.results: dict[str, object] = {}

    def _record(self, name: str, args: tuple, kwargs: dict):
        self.calls.append((name, args, kwargs))
        if name in self.fail:
            raise StoreError(name)
        if name == "flush" and self.flush_hook is not None:
            self.flush_hook()
        if name in self.results:
            return self.results[name]
        return None

    def insert_sample(self, *args, **kwargs):
        return self._record("insert_sample", args, kwargs)

    def upsert_daily(self, *args, **kwargs):
        return self._record("upsert_daily", args, kwargs)

    def create_session(self, *args, **kwargs):
        return self._record("create_session", args, kwargs)

    def finish_session(self, *args, **kwargs):
        return self._record("finish_session", args, kwargs)

    def add_highlight(self, *args, **kwargs):
        return self._record("add_highlight", args, kwargs)

    def cleanup_before(self, *args, **kwargs):
        return self._record("cleanup_before", args, kwargs)

    def flush(self, *args, **kwargs):
        return self._record("flush", args, kwargs)

    def close(self, *args, **kwargs):
        return self._record("close", args, kwargs)


def test_writer_forwards_all_parameters_and_preserves_return_values():
    store = RecordingStore()
    writer = MonitorWriter(store)
    assert store.calls == []

    writer.record_sample(
        ts=123.5, day="2026-12-27", bpm=72, zone=2,
        rmssd=31.0, pnn50=12.5, sdnn=45.0, lf_hf=1.2,
        resp=14.0, focus=88.5, mode="work", rr_n=3,
    )
    assert store.calls[-1] == (
        "insert_sample",
        (),
        {
            "ts": 123.5, "day": "2026-12-27", "bpm": 72, "zone": 2,
            "rmssd": 31.0, "pnn50": 12.5, "sdnn": 45.0, "lf_hf": 1.2,
            "resp": 14.0, "focus": 88.5, "mode": "work", "rr_n": 3,
            "commit": False,
        },
    )

    sentinel_daily = {"day": "2026-12-27", "sample_count": 1}
    store.results["upsert_daily"] = sentinel_daily
    assert writer.upsert_daily(
        "2026-12-27", avg_bpm=70.5, unknown_extra="keep-me",
    ) is sentinel_daily
    assert store.calls[-1] == (
        "upsert_daily",
        ("2026-12-27",),
        {"avg_bpm": 70.5, "unknown_extra": "keep-me"},
    )

    store.results["create_session"] = 41
    assert writer.create_session(1000.0, "game") == 41
    assert store.calls[-1] == ("create_session", (1000.0, "game"), {})

    assert writer.finish_session(
        41, ended_at=2000.0, avg_bpm=72.0, min_bpm=60, max_bpm=88,
        range_bpm=28, verdict="投入", report_path="C:/tmp/session.html",
    ) is None
    assert store.calls[-1] == (
        "finish_session",
        (41,),
        {
            "ended_at": 2000.0, "avg_bpm": 72.0, "min_bpm": 60,
            "max_bpm": 88, "range_bpm": 28, "verdict": "投入",
            "report_path": "C:/tmp/session.html",
        },
    )

    assert writer.add_highlight(41, 1500.0, 95, "峰值") is None
    assert store.calls[-1] == ("add_highlight", (41, 1500.0, 95, "峰值"), {})

    store.results["cleanup_before"] = 17
    assert writer.cleanup_before("2026-01-01") == 17
    assert store.calls[-1] == ("cleanup_before", ("2026-01-01",), {})

    assert writer.flush() is None
    assert store.calls[-1] == ("flush", (), {})
    assert writer.close() is None
    assert store.calls[-1] == ("close", (), {})


def test_record_sample_signature_has_no_commit_override():
    params = inspect.signature(MonitorWriter.record_sample).parameters
    assert "commit" not in params
    assert "self" in params and "ts" in params and "rr_n" in params


def test_writer_initialization_uses_monotonic_without_database_write(monkeypatch):
    monkeypatch.setattr(writer_module.time, "monotonic", lambda: 4321.5)
    store = RecordingStore()
    writer = MonitorWriter(store)
    assert writer.store is store
    assert writer._last_flush_mono == 4321.5
    assert store.calls == []


def test_writer_has_no_locks_or_forbidden_dependencies():
    tree = ast.parse(WRITER_PATH.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            if node.module == "data.health_store":
                assert node.level == 3
    assert imported == {"__future__", "time", "data.health_store"}
    assert "threading" not in imported
    assert all("runtime" not in name and "monitor.state" not in name for name in imported)

    cls = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "MonitorWriter"
    )
    assert not any(isinstance(node, (ast.With, ast.AsyncWith)) for node in ast.walk(cls))
    assert not any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == "HealthStore"
        for node in ast.walk(cls)
    )

    store = RecordingStore()
    writer = MonitorWriter(store)
    assert set(vars(writer)) == {"store", "_last_flush_mono"}
    assert not any("lock" in key.lower() for key in vars(writer))


@pytest.mark.parametrize(
    ("store_method", "invoke"),
    [
        ("insert_sample", lambda w: w.record_sample(ts=1.0, day="2026-12-27", bpm=70)),
        ("upsert_daily", lambda w: w.upsert_daily("2026-12-27", avg_bpm=70)),
        ("create_session", lambda w: w.create_session(1.0)),
        ("finish_session", lambda w: w.finish_session(
            1, ended_at=2.0, avg_bpm=70.0, min_bpm=60, max_bpm=80,
            range_bpm=20, verdict="平稳",
        )),
        ("add_highlight", lambda w: w.add_highlight(1, 2.0, 80, "")),
        ("cleanup_before", lambda w: w.cleanup_before("2026-01-01")),
        ("flush", lambda w: w.flush()),
        ("close", lambda w: w.close()),
    ],
)
def test_writer_propagates_store_exceptions(store_method, invoke):
    store = RecordingStore()
    writer = MonitorWriter(store)
    store.fail.add(store_method)
    with pytest.raises(StoreError, match=store_method):
        invoke(writer)
    assert store.calls[-1][0] == store_method


def test_flush_if_due_throttles_and_updates_timestamp_before_flush():
    store = RecordingStore()
    writer = MonitorWriter(store)
    writer._last_flush_mono = 100.0
    seen: list[float] = []
    store.flush_hook = lambda: seen.append(writer._last_flush_mono)

    assert writer.flush_if_due(100.5) is False
    assert store.calls == []
    assert writer._last_flush_mono == 100.0

    assert writer.flush_if_due(100.999) is False
    assert store.calls == []

    assert writer.flush_if_due(101.0) is True
    assert [call[0] for call in store.calls] == ["flush"]
    assert writer._last_flush_mono == 101.0
    assert seen == [101.0]


def test_flush_if_due_propagates_failure_but_keeps_updated_timestamp():
    store = RecordingStore()
    writer = MonitorWriter(store)
    writer._last_flush_mono = 100.0
    store.fail.add("flush")

    with pytest.raises(StoreError, match="flush"):
        writer.flush_if_due(102.0)
    assert writer._last_flush_mono == 102.0
    assert [call[0] for call in store.calls] == ["flush"]

    # 时间戳已经更新：下一次未满 1 秒不会重试 flush，由后续正常节拍处理。
    assert writer.flush_if_due(102.5) is False
    assert [call[0] for call in store.calls] == ["flush"]


class RecordingHealthStore(HealthStore):
    """真实临时 HealthStore 子类，仅记录边界调用并可按需注入失败。"""

    def __init__(self, path: Path) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []
        self.flush_error: Exception | None = None
        self.insert_error: Exception | None = None
        self.cleanup_error: Exception | None = None
        super().__init__(path)

    def insert_sample(self, *args, **kwargs):
        self.calls.append(("insert_sample", args, dict(kwargs)))
        if self.insert_error is not None:
            raise self.insert_error
        return super().insert_sample(*args, **kwargs)

    def flush(self):
        self.calls.append(("flush", (), {}))
        if self.flush_error is not None:
            raise self.flush_error
        return super().flush()

    def close(self):
        self.calls.append(("close", (), {}))
        return super().close()

    def cleanup_before(self, cutoff_day: str):
        self.calls.append(("cleanup_before", (cutoff_day,), {}))
        if self.cleanup_error is not None:
            raise self.cleanup_error
        return super().cleanup_before(cutoff_day)


def _runtime_class() -> ast.ClassDef:
    tree = ast.parse(RUNTIME_PATH.read_text(encoding="utf-8"))
    return next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "MonitorRuntime"
    )


def _writer_class() -> ast.ClassDef:
    tree = ast.parse(WRITER_PATH.read_text(encoding="utf-8"))
    return next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "MonitorWriter"
    )


def _collect_writer_call_sites() -> list[dict]:
    """收集 Runtime 中所有 self._writer 调用及其锁、Try、外层 compute 语句位置。"""
    sites: list[dict] = []
    for func in _runtime_class().body:
        if not isinstance(func, ast.FunctionDef):
            continue
        state_withs: list[ast.With] = []

        def collect_state(node: ast.AST) -> None:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                return
            if (isinstance(node, ast.With) and len(node.items) == 1
                    and ast.unparse(node.items[0].context_expr) == "self._state.transaction()"):
                state_withs.append(node)
            for child in ast.iter_child_nodes(node):
                collect_state(child)

        for stmt in func.body:
            collect_state(stmt)
        state_ids = {id(node): index for index, node in enumerate(state_withs)}

        def walk(node: ast.AST, locks: tuple[str, ...] = (),
                 state_ord: tuple[int, ...] = (), try_depth: int = 0,
                 compute_body_index: int | None = None) -> None:
            if isinstance(node, ast.With):
                exprs = tuple(ast.unparse(item.context_expr) for item in node.items)
                new_locks = locks + exprs
                new_state = state_ord + ((state_ids[id(node)],) if id(node) in state_ids else ())
                if exprs == ("self._compute_lock",):
                    for index, stmt in enumerate(node.body):
                        walk(stmt, new_locks, new_state, try_depth, index)
                    return
                for stmt in node.body:
                    walk(stmt, new_locks, new_state, try_depth, compute_body_index)
                return
            if isinstance(node, ast.Try):
                for stmt in node.body:
                    walk(stmt, locks, state_ord, try_depth + 1, compute_body_index)
                for handler in node.handlers:
                    for stmt in handler.body:
                        walk(stmt, locks, state_ord, try_depth + 1, compute_body_index)
                for stmt in node.orelse:
                    walk(stmt, locks, state_ord, try_depth + 1, compute_body_index)
                for stmt in node.finalbody:
                    walk(stmt, locks, state_ord, try_depth + 1, compute_body_index)
                return
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                owner = node.func.value
                if (isinstance(owner, ast.Attribute) and isinstance(owner.value, ast.Name)
                        and owner.value.id == "self" and owner.attr == "_writer"):
                    sites.append({
                        "method": func.name,
                        "writer_method": node.func.attr,
                        "locks": locks,
                        "state_window": state_ord[-1] if state_ord else None,
                        "try_depth": try_depth,
                        "compute_body_index": compute_body_index,
                        "keywords": tuple(kw.arg for kw in node.keywords),
                        "lineno": node.lineno,
                    })
            for child in ast.iter_child_nodes(node):
                walk(child, locks, state_ord, try_depth, compute_body_index)

        for stmt in func.body:
            walk(stmt)
    return sites


def _runtime_store_call_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for node in ast.walk(_runtime_class()):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = node.func.value
            if (isinstance(owner, ast.Attribute) and isinstance(owner.value, ast.Name)
                    and owner.value.id == "self" and owner.attr == "store"):
                counts[node.func.attr] = counts.get(node.func.attr, 0) + 1
    return counts


def test_writer_runtime_ast_guard_preserves_write_sites_and_locks():
    sites = _collect_writer_call_sites()
    grouped: dict[tuple[str, str], list[tuple]] = {}
    for site in sites:
        key = (site["method"], site["writer_method"])
        grouped.setdefault(key, []).append((
            site["locks"], site["state_window"],
            site["try_depth"], site["compute_body_index"],
        ))
    S = "self._state.transaction()"
    C = "self._compute_lock"
    expected = {
        ("__init__", "cleanup_before"): [((), None, 1, None)],
        ("close", "flush"): [((C,), None, 1, 6)],
        ("close", "close"): [((C,), None, 0, 7)],
        ("start_game_session", "create_session"): [((S,), 0, 0, None)],
        ("end_game_session", "finish_session"): [((S,), 0, 0, None)],
        ("end_game_session", "add_highlight"): [((S,), 0, 0, None)],
        ("generate_daily_report", "upsert_daily"): [((S,), 0, 0, None)],
        ("add_sample", "upsert_daily"): [((C, S), 0, 0, 1)],
        ("add_sample", "record_sample"): [((C, S), 1, 0, 4)],
        ("add_sample", "flush_if_due"): [((C,), None, 1, 7)],
        ("add_sample", "cleanup_before"): [((C,), None, 1, 8)],
        ("_refresh_derived_locked", "upsert_daily"): [((), None, 1, None)],
    }
    assert grouped == expected
    assert len(sites) == 12

    record = next(site for site in sites if site["writer_method"] == "record_sample")
    assert record["locks"] == (C, S)
    assert record["state_window"] == 1
    assert record["keywords"] == (
        "ts", "day", "bpm", "zone", "rmssd", "pnn50",
        "sdnn", "lf_hf", "resp", "focus", "mode", "rr_n",
    )
    assert "commit" not in record["keywords"]

    store_counts = _runtime_store_call_counts()
    assert store_counts == {}
    assert not (set(store_counts) & RUNTIME_STORE_WRITE_METHODS)


def test_writer_runtime_ast_guard_init_and_writer_surface():
    writer_cls = _writer_class()
    writer_methods = {
        node.name for node in writer_cls.body if isinstance(node, ast.FunctionDef)
    }
    assert writer_methods == {
        "__init__", "record_sample", "upsert_daily", "create_session",
        "finish_session", "add_highlight", "cleanup_before", "flush",
        "flush_if_due", "close",
    }

    init = next(
        node for node in _runtime_class().body
        if isinstance(node, ast.FunctionDef) and node.name == "__init__"
    )
    assignments: dict[str, tuple[int, ast.Assign]] = {}
    for index, stmt in enumerate(init.body):
        if not isinstance(stmt, ast.Assign):
            continue
        for target in stmt.targets:
            if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                    and target.value.id == "self"
                    and target.attr in {
                        "store", "_compute_lock", "_writer", "_derived", "_formatter", "_state",
                    }):
                assignments[target.attr] = (index, stmt)
    assert set(assignments) == {
        "store", "_compute_lock", "_writer", "_derived", "_formatter", "_state",
    }
    assert assignments["_writer"][0] == assignments["_compute_lock"][0] + 1
    assert assignments["_derived"][0] == assignments["_writer"][0] + 1
    assert assignments["_formatter"][0] == assignments["_derived"][0] + 1
    assert assignments["_formatter"][0] < assignments["_state"][0]
    assert ast.unparse(assignments["_writer"][1].value) == "MonitorWriter(self.store)"
    assert ast.unparse(assignments["_derived"][1].value) == "DerivedStats(self.store)"
    assert ast.unparse(assignments["_formatter"][1].value) == "SnapshotFormatter()"
    assert ast.unparse(assignments["store"][1].value) == (
        "store or HealthStore(paths.health_db_file(self.root))"
    )
    assert not any(
        isinstance(node, ast.Attribute) and node.attr == "_last_flush_mono"
        for node in ast.walk(_runtime_class())
    )

    sig = inspect.signature(MonitorRuntime.__init__)
    assert "store" in sig.parameters
    assert sig.parameters["store"].kind is inspect.Parameter.KEYWORD_ONLY


def test_runtime_uses_injected_store_for_writer_and_reads(tmp_path, monkeypatch):
    wall = 1_800_000_000.0
    store = RecordingHealthStore(tmp_path / "custom_health.sqlite3")

    def forbidden_health_store(*args, **kwargs):
        raise AssertionError("runtime must not create a new HealthStore when store is injected")

    monkeypatch.setattr(runtime_module, "HealthStore", forbidden_health_store)
    rt = MonitorRuntime(root=tmp_path, store=store, clock=lambda: wall)
    try:
        assert rt.store is store
        assert rt._writer.store is store
        assert rt._derived.store is store
        assert rt.store is rt._writer.store is rt._derived.store
        assert not paths.health_db_file(tmp_path).exists()
        rt.add_sample(mono=10.0, bpm=74, wall=wall)
        assert [row["bpm"] for row in rt.store.recent_samples(5)] == [74]
        assert rt.daily_dashboard()["sample_count"] == 1
    finally:
        rt.close()


def test_add_sample_writes_commit_false_and_flushes_on_close(tmp_path):
    path = tmp_path / "health.sqlite3"
    store = RecordingHealthStore(path)
    wall = 1_800_000_000.0
    day = time.strftime("%Y-%m-%d", time.localtime(wall))
    rt = MonitorRuntime(root=tmp_path, store=store, clock=lambda: wall)
    try:
        rt.add_sample(mono=10.0, bpm=75, rr_intervals_ms=(800.0,), wall=wall)
        inserts = [call for call in store.calls if call[0] == "insert_sample"]
        assert len(inserts) == 1
        _, args, kwargs = inserts[0]
        assert args == ()
        assert set(kwargs) == {
            "ts", "day", "bpm", "zone", "rmssd", "pnn50",
            "sdnn", "lf_hf", "resp", "focus", "mode", "rr_n", "commit",
        }
        assert kwargs["ts"] == wall
        assert kwargs["day"] == day
        assert kwargs["bpm"] == 75
        assert kwargs["rr_n"] == 1
        assert kwargs["mode"] == "normal"
        assert kwargs["commit"] is False
        assert rt.store.recent_samples(1)[0]["bpm"] == 75
    finally:
        rt.close()

    reopened = HealthStore(path)
    try:
        rows = reopened.recent_samples(5)
        assert len(rows) == 1
        assert rows[0]["bpm"] == 75
        assert rows[0]["day"] == day
    finally:
        reopened.close()


def test_runtime_close_flushes_then_closes(tmp_path):
    store = RecordingHealthStore(tmp_path / "health.sqlite3")
    wall = 1_800_000_000.0
    rt = MonitorRuntime(root=tmp_path, store=store, clock=lambda: wall)
    rt.add_sample(mono=10.0, bpm=72, wall=wall)
    store.calls.clear()
    rt.close()
    assert [name for name, _, _ in store.calls] == ["flush", "close"]


def test_runtime_close_swallows_flush_failure_and_still_closes(tmp_path, caplog):
    store = RecordingHealthStore(tmp_path / "health.sqlite3")
    wall = 1_800_000_000.0
    rt = MonitorRuntime(root=tmp_path, store=store, clock=lambda: wall)
    try:
        rt.add_sample(mono=10.0, bpm=72, wall=wall)
        store.calls.clear()
        store.flush_error = StoreError("flush failed")
        with caplog.at_level(logging.ERROR, logger="heartwidget.features.runtime"):
            rt.close()
        assert [name for name, _, _ in store.calls] == ["flush", "close"]
        assert "退出时提交样本批次失败" in caplog.text
    finally:
        rt.close()


def test_runtime_add_sample_propagates_writer_exception(tmp_path):
    store = RecordingHealthStore(tmp_path / "health.sqlite3")
    wall = 1_800_000_000.0
    rt = MonitorRuntime(root=tmp_path, store=store, clock=lambda: wall)
    try:
        store.insert_error = StoreError("insert failed")
        with pytest.raises(StoreError, match="insert failed"):
            rt.add_sample(mono=10.0, bpm=72, wall=wall)
        assert any(name == "insert_sample" for name, _, _ in store.calls)
    finally:
        store.insert_error = None
        rt.close()


def test_runtime_constructor_cleanup_failure_boundary_unchanged(tmp_path, caplog):
    store = RecordingHealthStore(tmp_path / "health.sqlite3")
    store.cleanup_error = StoreError("cleanup failed")
    wall = 1_800_000_000.0
    with caplog.at_level(logging.ERROR, logger="heartwidget.features.runtime"):
        rt = MonitorRuntime(root=tmp_path, store=store, clock=lambda: wall)
    try:
        assert rt.store is store
        assert "清理过期健康数据失败" in caplog.text
    finally:
        rt.close()