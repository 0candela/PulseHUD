"""实时 HRV 计算总开关实效测试：关闭后真正停止计算、停止刷新与显示数字。"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _feed_real(rt, start: float = 1000.0, n: int = 80, wall0: float = 1700000000.0):
    """输入带呼吸性心律不齐的真实 RR，确保窗口指标可算出。"""
    import math
    t = start
    for i in range(n):
        rr = 1000.0 + 90.0 * math.sin(i * 0.55) + 25.0 * math.sin(i * 0.17)
        rt.add_sample(t, int(round(60000.0 / rr)), (rr,), wall=wall0 + i * 0.8)
        t += 0.8


def test_runtime_hrv_switch_really_stops_computation(tmp_path, monkeypatch):
    from heartwidget.features import MonitorRuntime

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        calls = {"window": 0, "spectral": 0, "resp": 0}
        ow, os_, or_ = rt._window_indicator, rt._spectral_ratio, rt._respiration

        def cw(*a, **k):
            calls["window"] += 1
            return ow(*a, **k)

        def cs(*a, **k):
            calls["spectral"] += 1
            return os_(*a, **k)

        def cr(*a, **k):
            calls["resp"] += 1
            return or_(*a, **k)

        monkeypatch.setattr(rt, "_window_indicator", cw)
        monkeypatch.setattr(rt, "_spectral_ratio", cs)
        monkeypatch.setattr(rt, "_respiration", cr)
        assert rt.features.enabled(7) is False

        # 默认关闭：喂入 80 拍真实 RR，HRV 计算函数一次都不应被调用
        _feed_real(rt, n=80)
        assert calls == {"window": 0, "spectral": 0, "resp": 0}
        snap = rt.snapshot()
        assert snap.rmssd_30 is None and snap.pnn50_60 is None
        assert snap.sdnn_300 is None and snap.lf_hf is None and snap.resp_rate is None
        for fid in (7, 8, 9, 10, 11):
            assert snap.values[fid] == "已关闭"
        row = rt.store.recent_samples(1)[0]
        assert row["bpm"] > 0
        assert row["rmssd"] is None and row["pnn50"] is None and row["sdnn"] is None
        assert row["lf_hf"] is None and row["resp"] is None

        # 打开开关：继续采样后开始真正计算并写入数值
        rt.features.set_enabled(7, True)
        _feed_real(rt, start=2000.0, n=80, wall0=1800000000.0)
        assert calls["window"] >= 80 * 3
        assert calls["spectral"] >= 80 and calls["resp"] >= 80
        snap = rt.snapshot()
        assert snap.rmssd_30 is not None and snap.pnn50_60 is not None
        assert snap.sdnn_300 is not None and snap.lf_hf is not None and snap.resp_rate is not None
        for fid in (7, 8, 9, 10, 11):
            assert snap.values[fid] != "已关闭" and "采集中" not in snap.values[fid]
        row = rt.store.recent_samples(1)[0]
        assert row["rmssd"] is not None and row["sdnn"] is not None and row["lf_hf"] is not None

        # 再关闭：立刻清空实时缓存，后续采样完全停止计算并写 NULL
        rt.features.set_enabled(7, False)
        rt.reset_hrv_live()
        before = dict(calls)
        snap = rt.snapshot()
        assert snap.rmssd_30 is None and snap.lf_hf is None
        assert snap.values[7] == "已关闭" and snap.values[11] == "已关闭"
        _feed_real(rt, start=3000.0, n=80, wall0=1900000000.0)
        assert calls == before  # 没有新增任何 HRV 计算
        row = rt.store.recent_samples(1)[0]
        assert row["rmssd"] is None and row["pnn50"] is None and row["sdnn"] is None
        assert row["lf_hf"] is None and row["resp"] is None
    finally:
        rt.close()


def test_showcase_switch_freezes_refresh_animation_and_hides_numbers(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.dialogs.feature_showcase_dialog import (
        FeatureShowcaseDialog, _ENABLE_RECT,
    )

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        counts = {"snapshot": 0, "recent": 0, "daily": 0, "trend": 0, "hour": 0}
        orig_snap = rt.snapshot
        orig_recent = rt.store.recent_samples
        orig_daily = rt.daily_dashboard
        orig_trend = rt.trend
        orig_hour = rt.hour_distribution

        def wrap(name, fn):
            def inner(*a, **k):
                counts[name] += 1
                return fn(*a, **k)
            return inner

        monkeypatch.setattr(rt, "snapshot", wrap("snapshot", orig_snap))
        monkeypatch.setattr(rt.store, "recent_samples", wrap("recent", orig_recent))
        monkeypatch.setattr(rt, "daily_dashboard", wrap("daily", orig_daily))
        monkeypatch.setattr(rt, "trend", wrap("trend", orig_trend))
        monkeypatch.setattr(rt, "hour_distribution", wrap("hour", orig_hour))

        dlg = FeatureShowcaseDialog(None, __import__("heartwidget.features", fromlist=["feature_spec"]).feature_spec(7),
                                    rt.features, runtime=rt, recent_samples=rt.store.recent_samples)
        dlg.show()
        qapp.processEvents()
        assert dlg.is_feature_enabled() is False
        # 关闭状态：打开展示窗也不拉取任何实时快照 / SQLite 数据，动画定时器停住
        assert counts == {"snapshot": 0, "recent": 0, "daily": 0, "trend": 0, "hour": 0}
        assert dlg._anim_timer.isActive() is False
        for _ in range(3):
            dlg._refresh_data()
        assert counts == {"snapshot": 0, "recent": 0, "daily": 0, "trend": 0, "hour": 0}
        assert dlg._snap is None and dlg._recent == [] and dlg._daily == {}
        assert not dlg.grab().isNull()

        # 点击右上角开关 → 开启后立刻恢复数据查询与动画
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ENABLE_RECT.center().toPoint())
        qapp.processEvents()
        assert dlg.is_feature_enabled() is True
        assert counts["snapshot"] >= 1 and counts["recent"] >= 1 and counts["daily"] >= 1
        assert dlg._anim_timer.isActive() is True
        assert not dlg.grab().isNull()

        # 切到每日看板再关开关 → 清空缓存、停止刷新，后续 _refresh_data 不再调用任何数据源
        dlg._set_page("daily")
        qapp.processEvents()
        assert counts["trend"] >= 1 and counts["hour"] >= 2
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ENABLE_RECT.center().toPoint())
        qapp.processEvents()
        assert dlg.is_feature_enabled() is False
        assert dlg._anim_timer.isActive() is False
        assert dlg._snap is None and dlg._recent == [] and dlg._daily == {}
        frozen = dict(counts)
        for _ in range(4):
            dlg._refresh_data()
        qapp.processEvents()
        assert counts == frozen
        assert not dlg.grab().isNull()

        # 关闭状态下切换页面仍不触发数据刷新
        for key in ("hrv", "trend", "hour", "daily"):
            dlg._set_page(key)
        qapp.processEvents()
        assert counts == frozen
        assert not dlg.grab().isNull()
        # 重新打开即恢复
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ENABLE_RECT.center().toPoint())
        qapp.processEvents()
        assert dlg.is_feature_enabled() is True and counts["snapshot"] > frozen["snapshot"]
        assert dlg._anim_timer.isActive() is True
        dlg.close()
    finally:
        rt.close()