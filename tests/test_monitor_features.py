"""监测面板 36 项功能：目录、存储、运行时、动态识别、UI、GLB 解析与工作线程接入测试。"""

from __future__ import annotations

import json
import math
import os
import struct
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from heartwidget.config import BgCfg  # noqa: E402
from heartwidget.features.catalog import FEATURES, FEATURES_BY_ID, LISTED_FEATURES, display_number  # noqa: E402
from heartwidget.features.runtime import MODE_GAME, MODE_NORMAL, MODE_WORK, MonitorRuntime  # noqa: E402
from heartwidget.features.store import FeatureStore  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _feed_sinusoid(rt: MonitorRuntime, base: float = 1000.0, n: int = 200, wall_base: float | None = None) -> None:
    wb = wall_base if wall_base is not None else time.time() - n
    for i in range(n):
        bpm = 90 + int(4 * math.sin(i * 0.5))
        rr = (60000.0 / bpm + (25.0 if i % 2 else -25.0),)
        rt.add_sample(base + i, bpm, rr if i % 4 == 0 else (), wall=wb + i)


def _midday_ts() -> float:
    return time.mktime((2026, 12, 20, 12, 0, 0, 0, 0, -1))


# ======================================================================
# 目录 + 配置
# ======================================================================
def test_feature_catalog_has_38_complete_items():
    assert len(FEATURES) == 38
    assert sorted(FEATURES_BY_ID) == list(range(1, 39))
    # 1/2/4/5 主界面已实现，3/6 后台与主界面已自动实现，23~26 移到灵魂同步率 3D 心脏设置；
    # 8~11 实时指标与 29~31 看板/趋势/时段分布全部并入 7「实时 HRV 计算」展示窗，
    # 13~16 与 18~22 全部并入 12「任务模式」，17 也不再单独占卡片；
    # 12 任务模式 / 27 转场（并入任务模式窗口，列表隐藏），27 转场不再单独占列表卡片；
    # 其余 10 项连续排列并重新编号
    assert len(LISTED_FEATURES) == 10
    assert [f.fid for f in FEATURES if not f.listed] == [
        1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 13, 14, 15, 16, 17,
        18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 29, 30, 31,
    ]
    assert LISTED_FEATURES[0].fid == 7 and LISTED_FEATURES[-1].fid == 38
    assert [f.fid for f in LISTED_FEATURES] == [
        7, 12, 28, 32, 33, 34, 35, 36, 37, 38,
    ]
    assert display_number(7) == 1
    assert display_number(12) == 2 and display_number(17) == 17
    assert display_number(28) == 3
    assert display_number(32) == 4
    assert display_number(34) == 6
    assert display_number(35) == 7
    assert display_number(36) == 8
    assert display_number(37) == 9
    assert display_number(38) == 10
    from heartwidget.features.catalog import (
        FEATURE_BUNDLES, GAME_BUNDLE, HRV_BUNDLE, TASK_BUNDLE, WORK_BUNDLE, bundle_members,
        hrv_metric_spec,
    )
    assert HRV_BUNDLE == (7, 8, 9, 10, 11)
    assert WORK_BUNDLE == (12, 13, 14, 15, 16)
    assert GAME_BUNDLE == (17, 18, 19, 20, 21, 22)
    assert TASK_BUNDLE == (12, 13, 14, 15, 16, 18, 19, 20, 21, 22)
    assert FEATURE_BUNDLES == {7: HRV_BUNDLE, 12: TASK_BUNDLE}
    assert bundle_members(7) == HRV_BUNDLE
    assert bundle_members(12) == TASK_BUNDLE and bundle_members(17) == ()
    assert bundle_members(36) == ()
    assert FEATURES_BY_ID[7].title == "实时 HRV 计算"
    assert "RMSSD" in FEATURES_BY_ID[7].summary and "呼吸" in FEATURES_BY_ID[7].summary
    # 五项指标各自都有独立说明书文案（入口 fid 7 的说明书还原为 RMSSD 独立标题/说明）
    for fid in HRV_BUNDLE:
        info = hrv_metric_spec(fid)
        assert len(info.what) >= 12 and len(info.how) >= 12
    assert hrv_metric_spec(7).title == "实时 RMSSD 计算"
    assert "RMSSD" in hrv_metric_spec(7).what
    assert FEATURES_BY_ID[12].title == "任务模式"
    assert FEATURES_BY_ID[17].title == "游戏模式" and FEATURES_BY_ID[17].listed is False
    assert FEATURES_BY_ID[35].title == "反击"
    assert FEATURES_BY_ID[36].title == "动态识别" and FEATURES_BY_ID[36].listed
    for f in FEATURES:
        assert f.title and f.summary and f.what and f.how
        assert len(f.what) >= 12 and len(f.how) >= 12
        for p in f.params:
            assert p.label and p.key
            if p.kind == "choice":
                assert len(p.options) >= 2
                assert any(val == p.default for val, _ in p.options)
            if p.kind == "int":
                assert p.minimum is not None and p.maximum is not None
                assert p.minimum <= p.default <= p.maximum


def test_feature_store_persistence_and_clamp(tmp_path):
    path = tmp_path / "monitor_features.json"
    store = FeatureStore(path)
    # 未配置过的功能默认全部关闭，需要时手动开启
    assert not any(store.enabled_map().values())
    assert store.enabled(7) is False
    assert store.enabled(12) is False and store.enabled(15) is False
    assert store.param(7, "window_s") == 30
    store.set_enabled(7, True)
    # 整合入口开启后，未单独设置的子功能跟随入口
    assert store.enabled(7) is True and store.enabled(8) is True
    store.set_param(7, "window_s", 999)  # 超过上限 → 保存后读取按上限钳制
    assert path.is_file()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["features"]["7"]["enabled"] is True
    reloaded = FeatureStore(path)
    assert reloaded.enabled(7) is True and reloaded.enabled(8) is True
    assert reloaded.param(7, "window_s") == 120
    # 单独关闭子功能会覆盖入口继承
    reloaded.set_enabled(8, False)
    assert reloaded.enabled(8) is False and reloaded.enabled(7) is True
    # 手动关闭入口后恢复默认关闭
    reloaded.set_enabled(7, False)
    assert reloaded.enabled(7) is False and reloaded.enabled(8) is False
    # 损坏文件安全回退默认值（关闭）
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert FeatureStore(bad).enabled(13) is False
    # 无路径（内存）不落盘也不报错，可手动开启
    mem = FeatureStore(None)
    assert mem.enabled(1) is False
    mem.set_enabled(1, True)
    assert mem.enabled(1) is True
    assert mem.enabled_map()[1] is True and mem.enabled_map()[7] is False


# ======================================================================
# 运行时指标 / 工作模式 / 游戏单局 / 报告
# ======================================================================
def test_runtime_metrics_pseudo_and_real_rr(tmp_path):
    rt = MonitorRuntime(root=_root(tmp_path / "real"))
    rt.features.set_enabled(7, True)
    try:
        _feed_sinusoid(rt, n=200)
        snap = rt.snapshot()
        assert snap.rmssd_30 is not None and snap.rmssd_approx is False
        assert snap.pnn50_60 is not None and snap.pnn50_approx is False
        assert snap.sdnn_300 is not None and snap.sdnn_approx is False
        assert snap.lf_hf is not None and snap.lf_hf > 0 and snap.lf_hf_approx is False
        assert snap.resp_rate is not None and 4.0 <= snap.resp_rate <= 40.0
        assert snap.values[1].endswith("BPM")
        assert "真实 RR" in snap.values[2]
        assert len(snap.values) == 38
        # 未手动开启的功能默认关闭（恐怖片模式等需要手动启用）
        assert rt.features.enabled(34) is False
        assert snap.values[34] == "已关闭"
        assert snap.values[36] == "已关闭"
        assert snap.values[35] == "已关闭"
        assert snap.values[36]
        assert all(v for v in snap.values.values())
        assert rt.trend() is not None
        assert len(rt.hour_distribution()) in (4, 24)
    finally:
        rt.close()

    rt2 = MonitorRuntime(root=_root(tmp_path / "pseudo"))
    rt2.features.set_enabled(7, True)
    try:
        for i in range(12):
            rt2.add_sample(1000.0 + i, 82, (), wall=time.time() - 12 + i)
        snap = rt2.snapshot()
        assert snap.rmssd_30 is not None and snap.rmssd_approx is True
        assert snap.values[2] == "设备无 RR"
        assert "近似" in snap.values[7]
    finally:
        rt2.close()


def test_runtime_work_mode_focus_duration_and_distraction_alert(tmp_path):
    rt = MonitorRuntime(root=_root(tmp_path), notify=lambda t, m: notices.append((t, m)))
    notices: list[tuple[str, str]] = []
    try:
        rt.set_mode(MODE_WORK)
        wall = _midday_ts()
        for i in range(70):
            rt.add_sample(1000.0 + i, 78, (), wall=wall + i)
        snap = rt.snapshot()
        assert snap.focus_score is not None and snap.focus_score >= 60
        assert snap.focus_seconds >= 60.0
        assert snap.mode == MODE_WORK
        assert snap.values[12] == "已开启"
    finally:
        rt.close()

    notices2: list[tuple[str, str]] = []
    rt2 = MonitorRuntime(root=_root(tmp_path / "distract"), notify=lambda t, m: notices2.append((t, m)))
    try:
        # 分心提醒默认关闭，需手动开启
        assert rt2.features.enabled(15) is False
        rt2.features.set_enabled(15, True)
        rt2.set_mode(MODE_WORK)
        wall = _midday_ts()
        for i in range(45):
            bpm = 70 if i % 2 == 0 else 132
            rt2.add_sample(2000.0 + i, bpm, (), wall=wall + i)
        snap = rt2.snapshot()
        assert snap.distracting is True
        assert snap.distract_count >= 1
        assert any("专注度提醒" in t for t, _ in notices2)
        before = snap.distract_count
        # 冷却期内继续分心不会重复提醒
        for i in range(45, 55):
            bpm = 70 if i % 2 == 0 else 132
            rt2.add_sample(2000.0 + i, bpm, (), wall=wall + i)
        assert rt2.snapshot().distract_count == before
    finally:
        rt2.close()


class _FakeIdleProbe:
    """可控的键鼠空闲探针：read_idle() 返回距最后一次键鼠操作的秒数。"""

    def __init__(self, idle: float = 0.0) -> None:
        self.idle = float(idle)

    def read_idle(self):
        return self.idle


def test_runtime_sedentary_reminder_and_snooze(tmp_path):
    notices: list[tuple[str, str]] = []
    probe = _FakeIdleProbe(0.0)
    now = [_midday_ts()]
    rt = MonitorRuntime(root=_root(tmp_path), notify=lambda t, m: notices.append((t, m)),
                        sedentary_probe=probe, clock=lambda: now[0])
    try:
        # 久坐提醒默认关闭，手动开启后才提醒
        assert rt.features.enabled(32) is False
        rt.features.set_enabled(32, True)
        t0 = now[0]
        # 连续键鼠操作（空闲 0 秒）44 分 30 秒：还没到 45 分钟阈值，不提醒
        rt._poll_sedentary(t0)
        now[0] = t0 + 20 * 60
        rt._poll_sedentary(now[0])
        now[0] = t0 + 45 * 60 - 30
        rt._poll_sedentary(now[0])
        assert not any("久坐提醒" in t for t, _ in notices)
        snap = rt.sedentary_snapshot()
        assert snap.sitting is True and snap.available is True
        # 第 45 分钟：连续使用 45 分钟 → 提醒一次
        now[0] = t0 + 45 * 60
        rt._poll_sedentary(now[0])
        assert any("久坐提醒" in t for t, _ in notices)
        assert rt.sedentary_snapshot().alerts == 1
        first = len(notices)
        rt.snooze_sedentary()
        now[0] = t0 + 46 * 60
        rt._poll_sedentary(now[0])
        assert len(notices) == first  # 延迟期内不重复提醒
        # 连续 5 分钟没有任何键鼠操作 → 判定起身，这一段收尾在最后一次操作时间
        probe.idle = 5 * 60.0 + 1.0
        now[0] = t0 + 46 * 60 + 5 * 60 + 1
        rt._poll_sedentary(now[0])
        snap = rt.sedentary_snapshot()
        assert snap.sitting is False and snap.breaks_count == 1
        assert snap.total_seconds == pytest.approx(46 * 60.0, abs=1.0)
        rt.ignore_sedentary_today()
        assert "已忽略" in rt.snapshot().values[32]
    finally:
        rt.close()


def test_runtime_game_session_baseline_dashboard_and_reports(tmp_path):
    root = _root(tmp_path)
    rt = MonitorRuntime(root=root)
    try:
        for day in ("2026-12-17", "2026-12-18", "2026-12-19"):
            rt.store.upsert_daily(day, avg_bpm=80.0, avg_rmssd=48.0, avg_sdnn=55.0,
                                  high_pct=5.0, sample_count=120, focus_seconds=0.0)
        wall = _midday_ts()
        for i in range(20):
            rt.add_sample(1000.0 + i, 92, (), wall=wall + i)
        body = rt.body_state()
        assert body["label"] != "基准积累中"
        assert body["days"] == 3 and abs(body["avg_bpm"] - 80.0) < 0.1

        assert rt.start_game_session() is True
        assert rt.start_game_session() is False
        for j in range(40):
            rt.add_sample(1100.0 + j, 120 + (j % 8), (), wall=wall + 100 + j)
        snap = rt.snapshot()
        assert snap.session_active is True
        assert "局中" in snap.values[19]
        result = rt.end_game_session()
        assert result is not None
        assert result["max_bpm"] == 127 and result["range_bpm"] >= 7
        assert result["avg_bpm"] > 120
        assert result["verdict"]
        assert result["highlights"]
        assert Path(result["report_path"]).is_file()
        # 高光写入 SQLite
        hl = rt.store.session_highlights(result["id"])
        assert len(hl) == len(result["highlights"])
        assert rt.store.latest_session()["id"] == result["id"]

        dash = rt.daily_dashboard()
        assert dash["sample_count"] == 60
        assert dash["avg_bpm"] > 0
        assert rt.trend(7)  # 已刷新日汇总
        report = rt.generate_daily_report()
        html = Path(report).read_text(encoding="utf-8")
        assert "每日健康与专注报表" in html and "平均心率" in html and "时段状态分布" in html
        assert Path(report).parent == root / "用户数据" / "报告" / "每日"
    finally:
        rt.close()


def test_runtime_breathing_and_modes(tmp_path):
    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        assert rt.mode == MODE_NORMAL
        assert rt.toggle_work_mode() == MODE_WORK
        assert rt.toggle_game_mode() == MODE_GAME
        assert rt.toggle_game_mode() == MODE_NORMAL
        rt.start_breathing()
        rt.add_sample(1000.0, 60, (), wall=_midday_ts())
        val = rt.snapshot().values[33]
        assert val.startswith("吸气") or val.startswith("呼气")
        rt.stop_breathing()
        assert rt.snapshot().values[33] == "未开始"
        assert rt.snooze_sedentary() is None
        rt.features.set_enabled(32, True)
        rt.ignore_sedentary_today()
        assert "已忽略" in rt.snapshot().values[32]
    finally:
        rt.close()


# ======================================================================
# SQLite 仓库
# ======================================================================
def test_health_store_crud_baseline_trend_cleanup(tmp_path):
    from heartwidget.data.health_store import HealthStore

    store = HealthStore(tmp_path / "health.sqlite3")
    try:
        store.insert_sample(ts=1700000000.0, day="2026-12-19", bpm=88, zone=1,
                            rmssd=40.0, pnn50=20.0, sdnn=50.0, lf_hf=1.2, resp=14.0,
                            focus=75.0, mode="work", rr_n=2)
        store.insert_sample(ts=1700000001.0, day="2026-12-19", bpm=128, zone=2)
        stats = store.daily_stats("2026-12-19", high_bpm=118)
        assert stats["sample_count"] == 2 and stats["avg_bpm"] == 108.0
        assert stats["high_pct"] > 0
        assert stats["avg_rmssd"] == 40.0
        # 旧数据清理
        store.insert_sample(ts=1.0, day="2020-01-01", bpm=70, zone=0)
        assert store.cleanup_before("2021-01-01") >= 1
        assert store.samples_for_day("2020-01-01") == []
        # 基准只取早于当天的日汇总
        store.upsert_daily("2026-12-18", avg_bpm=82.0, avg_rmssd=44.0, avg_sdnn=52.0,
                           high_pct=3.0, sample_count=50)
        base = store.baseline("2026-12-19", 14)
        assert base["days"] == 1 and base["avg_bpm"] == 82.0
        # 单局 + 高光
        sid = store.create_session(1700000100.0)
        store.add_highlight(sid, 1700000105.0, 140, "峰值")
        store.finish_session(sid, ended_at=1700000200.0, avg_bpm=120.0, min_bpm=90,
                             max_bpm=150, range_bpm=60, verdict="高负荷", report_path="x.html")
        assert store.latest_session()["verdict"] == "高负荷"
        assert len(store.session_highlights(sid)) == 1
        dist = store.hour_distribution("2026-12-19", period=True)
        assert len(dist) == 4
    finally:
        store.close()


# ======================================================================
# UI：监测面板 / 设置窗 / 3D 预览 / GLB 解析
# ======================================================================
def test_spark_window_rows_scroll_single_settings_dialog_and_close(qapp, tmp_path):
    """监测面板：无框全息单列分组清单、无序号、无单独「设置」键，点整行直接进入模块。"""
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtTest import QTest
    from heartwidget.ui.spark_window import SparkWindow

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        for i in range(10):
            rt.add_sample(1000.0 + i, 96, (60000.0 / 96,), wall=time.time() - 10 + i)
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.resize(520, 600)
        sp.show()
        qapp.processEvents()
        assert sp.width() >= 500 and sp.height() >= 600
        assert not sp.grab().isNull()

        # 单列无框分组清单：10 项全部在视口内，按「监测与存储 / 提醒与模式 / 交互与事件」顺序排布
        assert not hasattr(sp, "_settings_rect")
        by_fid = {s.fid: i for i, s in enumerate(LISTED_FEATURES)}
        r0 = sp._tile_rect(by_fid[7])
        r1 = sp._tile_rect(by_fid[28])
        r2 = sp._tile_rect(by_fid[12])
        assert r0.x() == pytest.approx(r1.x()) == pytest.approx(r2.x())
        assert r1.y() > r0.bottom()
        assert r2.y() > r1.bottom() + 18.0  # 组间留出分组标题高度
        assert sp._max_scroll() == pytest.approx(0.0)
        ordered_fids = [LISTED_FEATURES[i].fid for i in
                       sorted(range(len(LISTED_FEATURES)), key=lambda i: sp._tile_rect(i).y())]
        assert ordered_fids == [7, 28, 12, 32, 33, 34, 35, 36, 37, 38]
        for i in range(10):
            assert sp._tile_at(sp._tile_rect(i).center()) == i
        # 行间 2px 空隙不命中；分组标题区域不命中
        gap_pt = QPoint(int(r0.center().x()), int(r0.bottom() + 1.2))
        assert sp._tile_at(gap_pt) == -1
        head_pt = QPoint(int(r0.center().x()), int(r0.top() - 12.0))
        assert sp._tile_at(head_pt) == -1

        # 点击第一行（fid 7 实时 HRV 计算归类入口，属于展示类）→ 打开全息数据展示窗
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, sp._tile_rect(0).center().toPoint())
        qapp.processEvents()
        showcase = sp._showcase_dialog
        assert showcase is not None and showcase.isVisible() and showcase.fid == LISTED_FEATURES[0].fid
        assert "全息展示" in showcase.windowTitle()
        assert sp._settings_dialog is None

        # 点另一块卡片（索引 3，fid 32 智能久坐提醒）：展示窗关闭，直接打开独立久坐窗口
        tile5_idx = 3
        tile5 = sp._tile_rect(tile5_idx)
        assert tile5.top() >= 50 and tile5.bottom() <= sp.height()
        assert sp._tile_at(tile5.center()) == tile5_idx
        assert LISTED_FEATURES[tile5_idx].fid == 32
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, tile5.center().toPoint())
        qapp.processEvents()
        assert showcase.isVisible() is False
        assert sp._settings_dialog is None
        sed = sp._sedentary_dialog
        assert sed is not None and sed.isVisible()
        assert sed.windowTitle() == "智能久坐提醒"
        assert not sed.grab().isNull()

        # 10 块卡片（5 行）在 600 高度内能放下（或仅小幅滚动）；PageDown / End / Home 不越界
        sp._scroll_y = 0.0
        sp.update()
        max_scroll = sp._max_scroll()
        assert max_scroll >= 0.0
        if max_scroll > 0.0:
            QTest.keyClick(sp, Qt.Key_PageDown)
            assert 0.0 < sp._scroll_y <= max_scroll
            sp.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_End, Qt.NoModifier))
            assert sp._scroll_y == pytest.approx(sp._max_scroll())
        else:
            QTest.keyClick(sp, Qt.Key_PageDown)
            assert sp._scroll_y == 0.0
        sp.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Home, Qt.NoModifier))
        assert sp._scroll_y == 0.0

        # 点击另一块卡片中心同样直接进入其模块，且始终只有一个设置窗
        sp._scroll_y = 0.0
        tile3 = sp._tile_rect(2)
        assert sp._tile_at(tile3.center()) == 2
        assert LISTED_FEATURES[2].fid == 28
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, tile3.center().toPoint())
        qapp.processEvents()
        assert sp._settings_dialog.spec.fid == 28
        assert sed.isVisible() is False
        assert sp._sedentary_dialog is None

        # 右上角 × 关闭
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, QPoint(sp.width() - 16, 16))
        qapp.processEvents()
        assert sp.isVisible() is False
    finally:
        rt.close()


def test_feature_settings_dialog_descriptions_toggle_params_and_actions(qapp, tmp_path):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.feature_settings_dialog import (
        FeatureSettingsDialog, _ACTION_RECT, _ENABLE_RECT, _SAVE_RECT, _SNOOZE_RECT,
    )

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        store = rt.features
        spec7 = FEATURES_BY_ID[7]
        dlg = FeatureSettingsDialog(None, spec7, store, runtime=rt)
        dlg.show()
        qapp.processEvents()
        assert not dlg.grab().isNull()
        assert dlg.spec.what in spec7.what and dlg.spec.how in spec7.how
        # 默认关闭 → 手动点启用开关并保存
        assert dlg._enabled is False and store.enabled(7) is False
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ENABLE_RECT.center().toPoint())
        assert dlg._enabled is True
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.enabled(7) is True
        assert "已保存" in dlg._status_msg
        # 「保存并关闭」：保存成功后设置窗自动关闭
        assert dlg.isVisible() is False
        dlg.show()
        qapp.processEvents()
        # 参数 +：window_s 30 → 35，再保存后生效并再次关闭
        cr = dlg._param_control_rect(0)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(int(cr.right() - 10), int(cr.center().y())))
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.param(7, "window_s") == 35
        assert dlg.isVisible() is False

        # 工作模式动作按钮
        dlg12 = FeatureSettingsDialog(None, FEATURES_BY_ID[12], store, runtime=rt)
        dlg12.show(); qapp.processEvents()
        assert "切换到工作模式" in dlg12._action_label()
        QTest.mouseClick(dlg12, Qt.LeftButton, Qt.NoModifier, _ACTION_RECT.center().toPoint())
        qapp.processEvents()
        assert rt.mode == MODE_WORK
        assert "退出工作模式" in dlg12._action_label()
        # 快捷动作内部静默保存，不能把设置窗自己关掉
        assert dlg12.isVisible()
        dlg12.close()

        # 功能 33「引导呼吸放松」不再走设置窗：无参数/无动作按钮，点击卡片直接打开独立引导页
        assert FEATURES_BY_ID[33].title == "引导呼吸放松"
        assert FEATURES_BY_ID[33].params == () and FEATURES_BY_ID[33].action == ""
        from heartwidget.ui.spark_window import SparkWindow
        from heartwidget.features import SIMPLE_FEATURES
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()
        idx33 = next(i for i, f in enumerate(SIMPLE_FEATURES) if f.fid == 33)
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, sp._tile_rect(idx33).center().toPoint())
        qapp.processEvents()
        breath = sp._breathing_dialog
        assert breath is not None and breath.isVisible()
        assert sp._settings_dialog is None
        # 引导页开始后写入运行时呼吸状态，暂停/重置/关闭会同步
        breath.toggle_primary()
        qapp.processEvents()
        assert rt.breathing is True
        assert rt.snapshot().values[33].startswith(("吸气", "屏息", "呼气", "停顿"))
        breath.toggle_primary()
        qapp.processEvents()
        assert rt.snapshot().values[33] == "已暂停"
        breath.reset()
        qapp.processEvents()
        assert rt.breathing is False and rt.snapshot().values[33] == "未开始"
        breath.close()
        sp.close()
        qapp.processEvents()

        # 久坐设置窗的“延迟/忽略”按钮
        dlg32 = FeatureSettingsDialog(None, FEATURES_BY_ID[32], store, runtime=rt)
        dlg32.show(); qapp.processEvents()
        QTest.mouseClick(dlg32, Qt.LeftButton, Qt.NoModifier, _SNOOZE_RECT.center().toPoint())
        assert "延迟" in dlg32._status_msg
        dlg32.close()
    finally:
        rt.close()


def test_glb_parser_and_preview_widget(qapp, tmp_path):
    from heartwidget.ui.glb_preview import GlbPreviewWidget, load_glb_model

    builtin = load_glb_model()
    assert builtin.triangles > 0 and builtin.positions.shape[1] == 3

    # 最小 GLB：单个三角形（POSITION float32 * 3 + indices uint16 * 3）
    pos = struct.pack("<9f", 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 4.0, 0.0)
    idx = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"  # 4 字节对齐
    bin_data = pos + idx
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
            {"buffer": 0, "byteOffset": len(pos), "byteLength": 6},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    j = json.dumps(gltf).encode("utf-8")
    j += b" " * ((4 - len(j) % 4) % 4)
    total = 12 + 8 + len(j) + 8 + len(bin_data)
    glb = (b"glTF" + struct.pack("<II", 2, total)
           + struct.pack("<II", len(j), 0x4E4F534A) + j
           + struct.pack("<II", len(bin_data), 0x004E4942) + bin_data)
    path = tmp_path / "tri.glb"
    path.write_bytes(glb)
    model = load_glb_model(path)
    assert model.triangles == 1 and model.source == "tri.glb"
    assert model.positions.shape == (3, 3)
    assert abs(float(model.positions.max())) <= 1.0 + 1e-6
    bad = tmp_path / "bad.glb"
    bad.write_bytes(b"not a glb")
    with pytest.raises(ValueError):
        load_glb_model(bad)

    rt = MonitorRuntime(root=_root(tmp_path / "preview"))
    try:
        dlg = GlbPreviewWidget(None, runtime=rt, store=rt.features, model_path=str(path))
        dlg.show()
        qapp.processEvents()
        assert not dlg.grab().isNull()
        assert dlg._timer.isActive()
        dlg._tick()
        qapp.processEvents()
        dlg.close()
        assert dlg._timer.isActive() is False
    finally:
        rt.close()


def test_compute_worker_feeds_monitor_runtime(tmp_path):
    from heartwidget.compute.worker import ComputeWorker

    rt = MonitorRuntime(root=_root(tmp_path))
    worker = ComputeWorker(monitor=rt)
    worker.start()
    try:
        sample = SimpleNamespace(mono=1234.5, bpm=97, rr_intervals_ms=(620.0, 610.0), timestamp=time.time())
        worker.submit(sample)
        deadline = time.time() + 3.0
        while time.time() < deadline:
            if rt.store.recent_samples(1):
                break
            time.sleep(0.03)
        rows = rt.store.recent_samples(1)
        assert len(rows) == 1 and rows[0]["bpm"] == 97 and rows[0]["rr_n"] == 2
        assert rt.snapshot().hr == 97
    finally:
        worker.stop()
        worker.join(timeout=2.0)
        rt.close()


def test_horror_mode_feature_settings_action_opens_window(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.feature_settings_dialog import (
        FeatureSettingsDialog, _ACTION_RECT, _ENABLE_RECT, _SAVE_RECT,
    )
    from heartwidget.ui.dialogs.horror_mode_dialog import HorrorModeDialog

    spec = FEATURES_BY_ID[34]
    assert spec.title == "恐怖片模式"
    assert spec.status == "可用"
    assert {p.key for p in spec.params} == {"delta_bpm", "rise_s", "cooldown_s"}
    assert spec.action == "horror_window"
    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        # 默认关闭，手动开启后才进入“未开始”状态
        assert rt.features.enabled(34) is False
        snap = rt.snapshot()
        assert snap.values[34] == "已关闭"
        dlg = FeatureSettingsDialog(None, spec, rt.features, runtime=rt)
        dlg.show()
        qapp.processEvents()
        assert dlg._available is True and dlg._enabled is False
        assert not dlg.grab().isNull()
        # 手动启用并保存 → 窗口自动关闭，监测面板显示未开始
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ENABLE_RECT.center().toPoint())
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert dlg._enabled is True and rt.features.enabled(34) is True
        assert dlg.isVisible() is False
        assert rt.snapshot().values[34] == "未开始"
        # 再关闭并保存 → 监测面板显示已关闭
        dlg.show(); qapp.processEvents()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ENABLE_RECT.center().toPoint())
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert dlg._enabled is False and rt.features.enabled(34) is False
        assert dlg.isVisible() is False
        assert rt.snapshot().values[34] == "已关闭"
        dlg.show(); qapp.processEvents()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ENABLE_RECT.center().toPoint())
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert rt.features.enabled(34) is True
        assert dlg.isVisible() is False
        # 快捷操作按钮打开独立恐怖片模式窗口
        dlg.show(); qapp.processEvents()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ACTION_RECT.center().toPoint())
        qapp.processEvents()
        assert isinstance(dlg._horror_window, HorrorModeDialog)
        assert dlg._horror_window.isVisible()
        dlg.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_counter_attack_feature_available_and_settings(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.feature_settings_dialog import (
        FeatureSettingsDialog, _ENABLE_RECT, _SAVE_RECT,
    )

    spec = FEATURES_BY_ID[35]
    assert spec.title == "反击"
    assert spec.status != "暂未实现"
    assert spec.action == "counter_attack_window"
    assert {p.key for p in spec.params} == {"deaths", "window_s", "hr_min", "hr_max"}
    assert "一股强劲的音乐响起，你才是挑战者" in spec.what
    assert "反击(Counter Attack)" in spec.what
    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        assert rt.features.enabled(35) is False
        snap = rt.snapshot()
        assert snap.values[35] == "已关闭"
        dlg = FeatureSettingsDialog(None, spec, rt.features, runtime=rt)
        dlg.show()
        qapp.processEvents()
        assert dlg._available is True and dlg._enabled is False
        assert not dlg.grab().isNull()
        assert dlg._action_label() == "打开反击窗"
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ENABLE_RECT.center().toPoint())
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert rt.features.enabled(35) is True
        assert rt.counter_attack_snapshot().active is True
        assert dlg.isVisible() is False
        assert rt.snapshot().values[35] == "守护中 · 待命"
        # 再次打开并关闭开关：立即停止守护
        dlg.show(); qapp.processEvents()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _ENABLE_RECT.center().toPoint())
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert rt.features.enabled(35) is False
        assert rt.snapshot().values[35] == "已关闭"
        dlg.close()
    finally:
        rt.close()


def test_long_feature_title_fits_row_without_ellipsis(qapp):
    from PySide6.QtGui import QFontMetricsF
    from heartwidget.ui.spark_window import _FAM, _fit_title_px
    from heartwidget.ui.painters.primitives import make_text_font

    title = FEATURES_BY_ID[35].title
    px = _fit_title_px(title, 172.0)
    assert px >= 8.0
    assert QFontMetricsF(make_text_font(px, bold=True, families=_FAM)).horizontalAdvance(title) <= 172.0


def test_main_window_original_ui_untouched():
    """主悬浮窗不因监测面板功能而改动尺寸/核心布局常量。"""
    from heartwidget.ui import constants

    assert constants.WIDTH == 320 and constants.HEIGHT_MAIN == 140
    assert constants.HEIGHT_PANEL == 292
    from heartwidget.config import BgCfg as _Bg
    assert _Bg().clone().mode == "color"