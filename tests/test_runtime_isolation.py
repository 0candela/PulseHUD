"""代码自检回归：线程安全、停机收尾、跨模式状态隔离与窗口定时器生命周期。"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from heartwidget.compute.worker import ComputeWorker
from heartwidget.features import FEATURES, FeatureStore, MonitorRuntime
from heartwidget.features.runtime import MODE_GAME, MODE_WORK


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


# ======================================================================
# FeatureStore：并发读写 / 参数索引语义保持不变
# ======================================================================
def test_feature_store_concurrent_param_and_enabled_access(tmp_path):
    path = _root(tmp_path) / "用户数据" / "monitor_features.json"
    store = FeatureStore(path)
    errors: list[BaseException] = []
    stop = threading.Event()

    def writer() -> None:
        try:
            for i in range(80):
                store.set_param(36, "idle_s", 30 if i % 2 == 0 else 40)
                store.set_enabled(36, i % 2 == 0)
        except BaseException as exc:  # pragma: no cover - 失败时由断言暴露
            errors.append(exc)

    def reader() -> None:
        try:
            while not stop.is_set():
                val = store.param(36, "idle_s")
                assert isinstance(val, int) and val in (30, 40)
                assert isinstance(store.enabled(36), bool)
                emap = store.enabled_map()
                assert 36 in emap and 12 in emap
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=writer), threading.Thread(target=reader)]
    for t in threads:
        t.start()
    threads[0].join(timeout=10)
    stop.set()
    threads[1].join(timeout=10)
    assert not errors
    assert not threads[0].is_alive() and not threads[1].is_alive()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert "features" in payload
    assert int(store.param(36, "idle_s")) in (30, 40)


def test_feature_store_param_cache_preserves_normalization():
    store = FeatureStore(None)
    # 所有目录参数：未配置时返回默认值
    for feature in FEATURES:
        for p in feature.params:
            assert store.param(feature.fid, p.key) == p.default
    # 未登记 key 透传调用方默认值
    assert store.param(36, "no_such_param", 123) == 123
    # int：坏值回退默认并夹紧上下限
    p36 = {p.key: p for p in next(f for f in FEATURES if f.fid == 36).params}["idle_s"]
    store.set_param(36, "idle_s", "oops")
    assert store.param(36, "idle_s") == int(p36.default)
    store.set_param(36, "idle_s", 99999)
    assert store.param(36, "idle_s") == int(p36.maximum)
    # choice：非法选项回退默认；合法选项始终以字符串返回
    store.set_param(36, "rollover_time", "bogus")
    assert store.param(36, "rollover_time") == "24:00"
    store.set_param(36, "rollover_time", "01:30")
    assert store.param(36, "rollover_time") == "01:30"


# ======================================================================
# ComputeWorker：stop() 等待线程收尾
# ======================================================================
class _CountingMonitor:
    def __init__(self) -> None:
        self.samples: list[int] = []

    def add_sample(self, mono, bpm, rr, wall=None) -> None:
        self.samples.append(int(bpm))
        time.sleep(0.002)


def test_compute_worker_stop_joins_thread():
    mon = _CountingMonitor()
    worker = ComputeWorker(monitor=mon)
    worker.start()

    class _Sample:
        def __init__(self, mono: float, bpm: int) -> None:
            self.mono = mono
            self.bpm = bpm
            self.rr_intervals_ms = ()
            self.timestamp = time.time()

    for i in range(40):
        worker.submit(_Sample(1000.0 + i * 0.5, 70 + i % 5))
    worker.stop(timeout=3.0)
    assert not worker.is_alive()
    worker.stop()  # 幂等
    assert not worker.is_alive()


# ======================================================================
# MonitorRuntime：跨模式状态隔离 / close 幂等
# ======================================================================
def test_start_game_session_clears_stale_work_tracking(tmp_path):
    now = [1_800_000_000.0]
    rt = MonitorRuntime(root=_root(tmp_path), clock=lambda: now[0])
    try:
        rt.set_mode(MODE_WORK)
        # 高波动心率让专注分跌到分心阈值下方，先制造一个进行中的分心状态
        for i in range(10):
            now[0] += 1.0
            bpm = 60 if i % 2 else 155
            rt.add_sample(1000.0 + i, bpm, (), wall=now[0])
        before = rt.snapshot()
        assert before.mode == MODE_WORK
        assert before.distracting is True

        assert rt.start_game_session() is True
        after = rt.snapshot()
        assert after.mode == MODE_GAME
        assert after.session_active is True
        assert after.distracting is False
        assert rt.start_game_session() is False
        rt.end_game_session()
    finally:
        rt.close()


def test_runtime_close_is_idempotent_and_reports_once(tmp_path):
    rt = MonitorRuntime(root=_root(tmp_path))
    reports: list[str] = []
    original_report = rt.generate_daily_report

    def counted_report(day=None):
        reports.append(str(day))
        return original_report(day)

    rt.generate_daily_report = counted_report  # type: ignore[method-assign]
    rt.add_sample(1000.0, 72, (), wall=rt._clock())
    rt.close()
    rt.close()
    assert len(reports) == 1


# ======================================================================
# 窗口定时器：显示才运行，隐藏/关闭即停止
# ======================================================================
def test_feature_dialog_timers_follow_visibility(qapp, tmp_path):
    from heartwidget.features import FEATURES_BY_ID
    from heartwidget.ui.dialogs.feature_bundle_dialog import FeatureBundleDialog
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog
    from heartwidget.ui.dialogs.mode_center_dialog import ModeCenterDialog

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        for dlg in (
            FeatureBundleDialog(None, FEATURES_BY_ID[12], rt.features, runtime=rt),
            ModeCenterDialog(None, store=rt.features, runtime=rt, initial_fid=12),
            FeatureSettingsDialog(None, FEATURES_BY_ID[34], rt.features, runtime=rt),
        ):
            assert not dlg._timer.isActive()
            dlg.show()
            qapp.processEvents()
            assert dlg._timer.isActive()
            dlg.hide()
            qapp.processEvents()
            assert not dlg._timer.isActive()
            dlg.show()
            qapp.processEvents()
            assert dlg._timer.isActive()
            dlg.close()
            qapp.processEvents()
            assert not dlg._timer.isActive()
    finally:
        rt.close()


def test_spark_window_timers_follow_visibility(qapp):
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_WORLD_TREE, PanelModeStore

    sp = SparkWindow(runtime=None, mode_store=PanelModeStore(None, default=MODE_WORLD_TREE))
    try:
        sp.show()
        qapp.processEvents()
        assert sp._timer.isActive()
        assert sp._anim_timer.isActive()
        sp.hide()
        qapp.processEvents()
        assert not sp._timer.isActive()
        assert not sp._anim_timer.isActive()
        sp.show()
        qapp.processEvents()
        assert sp._timer.isActive()
        assert sp._anim_timer.isActive()
    finally:
        sp.close()