"""「人类测试」「教主降世」测试：目录、默认关闭、检测器、窗口与互斥。"""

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


def _midday_ts() -> float:
    import time
    lt = time.localtime()
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 12, 0, 0, 0, 0, -1))


# ======================================================================
# 目录 / 双面板 / 默认关闭
# ======================================================================
def test_features_37_38_catalog_defaults_and_dual_panels():
    from heartwidget.features import FEATURES_BY_ID, LISTED_FEATURES, SIMPLE_FEATURES
    from heartwidget.features.store import FeatureStore
    from heartwidget.ui.world_tree import WORLD_CATEGORIES_BY_KEY

    h = FEATURES_BY_ID[37]
    assert h.title == "人类测试" and h.action == "human_window" and h.listed
    assert "伪人" in h.what and "HRR1" in h.what and "娱乐" in h.what
    assert {p.key for p in h.params} >= {"min_change_bpm", "slow_speed", "reversal_bpm", "flat_s"}

    j = FEATURES_BY_ID[38]
    assert j.title == "教主降世" and j.action == "jiao_zhu_window" and j.listed
    assert "DesktopDance" in j.what and "非商业" in j.what
    assert "全息" in j.how and "默认处于关闭状态" in j.how
    assert {p.key for p in j.params} == {"mode", "speed_pct", "size_pct", "count"}

    listed_ids = [f.fid for f in LISTED_FEATURES]
    simple_ids = [f.fid for f in SIMPLE_FEATURES]
    assert listed_ids[-2:] == [37, 38]
    assert simple_ids[-3:] == [36, 37, 38]  # 反击 35 已实装，排在特色模式顺序中
    special = WORLD_CATEGORIES_BY_KEY["special"]
    assert 37 in special.fids and 38 in special.fids

    store = FeatureStore(None)
    # 新功能默认关闭
    assert store.enabled(37) is False and store.enabled(38) is False
    assert store.param(37, "min_change_bpm") == 15
    assert store.param(38, "mode") == "basketball"
    assert store.param(38, "speed_pct") == 100 and store.param(38, "count") == 28


# ======================================================================
# 人类测试检测器
# ======================================================================
def test_human_detector_classifies_human_and_fake():
    from heartwidget.features.human_test import HumanTestDetector

    # 正常升降：20 秒内 70→90（约 66.7 BPM/分），回落确认上升段 → 人类
    d = HumanTestDetector()
    d.start(mono=1000.0, wall=1000.0)
    d.prime_bpm(70)
    for t, bpm in ((1000.0, 70), (1010.0, 70), (1012.0, 78), (1018.0, 90), (1020.0, 80)):
        d.add_sample(t, 1000.0 + (t - 1000.0), bpm)
    snap = d.snapshot(now_mono=1020.0)
    assert snap.verdict == "人类" and snap.verdict_key == "human"
    assert snap.total_count == 1 and snap.normal_count == 1 and snap.slow_count == 0
    assert snap.events[-1].kind == "rise" and snap.events[-1].delta_bpm == 20
    assert snap.events[-1].speed_bpm_per_min > 12.0
    assert snap.summary_text() == "人类"

    # 缓慢变化：200 秒才升 16 BPM（4.8 BPM/分 < 6）→ 伪人（即使段未结束也实时判定）
    slow = HumanTestDetector()
    slow.start(mono=2000.0, wall=2000.0)
    slow.prime_bpm(70)
    for i in range(21):
        t = 2000.0 + i * 10.0
        slow.add_sample(t, t, 70 + round(i * 10.0 * 16.0 / 200.0))
    s2 = slow.snapshot(now_mono=2200.0)
    assert s2.live_slow is True and s2.verdict == "伪人" and s2.slow_count == 1
    assert s2.live_direction == "rise" and s2.live_delta_bpm == 16
    slow.stop(now_mono=2200.0)
    s3 = slow.snapshot(now_mono=2200.0)
    assert s3.verdict == "伪人" and s3.summary_text() == "伪人 · 已结束"

    # 节律机械：120 秒内始终 72 BPM，峰谷差 0 ≤ 2 → 伪人
    flat = HumanTestDetector()
    flat.start(mono=3000.0, wall=3000.0)
    flat.prime_bpm(72)
    for i in range(7):
        t = 3000.0 + i * 20.0
        flat.add_sample(t, 3000.0 + i * 20.0, 72)
    s4 = flat.snapshot(now_mono=3120.0)
    assert s4.rhythm_ready is True and s4.rhythm_flat is True and s4.rhythm_range_bpm == 0
    assert s4.verdict == "伪人"
    assert flat.tuning.min_change_bpm == 15
    tuned = flat.configure(min_change_bpm=20, slow_bpm_per_min=8, reversal_bpm=7, flat_s=60)
    assert tuned.min_change_bpm == 20 and tuned.slow_bpm_per_min == 8
    assert tuned.reversal_bpm == 7 and tuned.flat_s == 60


def test_human_detector_recovery_and_resting_range():
    from heartwidget.features.human_test import HumanTestDetector

    # 正常 HRR1：峰值 100 后 1 分钟回落到 86（下降 14 ≥ 12）→ 正常恢复
    d1 = HumanTestDetector()
    d1.start(mono=5000.0, wall=5000.0)
    d1.prime_bpm(80)
    for t, bpm in ((5000.0, 80), (5005.0, 100), (5006.0, 90), (5016.0, 90),
                   (5026.0, 90), (5036.0, 90), (5046.0, 90), (5056.0, 90), (5067.0, 86)):
        d1.add_sample(t, 5000.0 + (t - 5000.0), bpm)
    s1 = d1.snapshot(now_mono=5067.0)
    assert s1.hrr_status == "normal" and s1.hrr_drop_bpm == 14
    assert s1.verdict == "人类"

    # HRR1 迟缓：峰值 100 后 1 分钟仅回落 2 BPM（<6）→ 伪人
    d2 = HumanTestDetector()
    d2.start(mono=6000.0, wall=6000.0)
    d2.prime_bpm(80)
    for t, bpm in ((6000.0, 80), (6005.0, 100), (6006.0, 93), (6016.0, 93),
                   (6026.0, 93), (6036.0, 93), (6046.0, 93), (6056.0, 93), (6067.0, 98)):
        d2.add_sample(t, 6000.0 + (t - 6000.0), bpm)
    s2 = d2.snapshot(now_mono=6067.0)
    assert s2.hrr_status == "slow" and s2.hrr_drop_bpm == 2
    assert s2.verdict == "伪人"

    # 静息心率对照：110 > 100 显示 high，但不单独判伪人
    d3 = HumanTestDetector()
    d3.start(mono=7000.0, wall=7000.0)
    d3.prime_bpm(110)
    d3.add_sample(7000.0, 7000.0, 110)
    s3 = d3.snapshot(now_mono=7000.0)
    assert s3.resting_state == "high" and s3.resting_bpm == 110
    assert s3.verdict == "待测" and s3.verdict_key == "waiting"


# ======================================================================
# 运行时接入
# ======================================================================
def test_human_runtime_sync_and_disable_stops_session(tmp_path):
    from heartwidget.features import MonitorRuntime

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        # 默认关闭：卡片显示已关闭，不进行任何检测
        assert rt.snapshot().values[37] == "已关闭"
        rt.add_sample(1000.0, 70, (), wall=_midday_ts())
        assert rt.human_snapshot().active is False

        rt.add_sample(1000.0, 70, (), wall=_midday_ts())
        s = rt.start_human_test()
        assert s.active is True and rt.features.enabled(37) is True
        assert rt.snapshot().values[37] == "检测中…"

        for t, bpm in ((1010.0, 70), (1012.0, 78), (1018.0, 90), (1020.0, 80)):
            rt.add_sample(t, bpm, (), wall=_midday_ts() + (t - 1000.0))
        assert rt.snapshot().values[37] == "人类"
        # 关闭开关：立即结束检测、状态归零且不再接收样本
        rt.set_human_enabled(False)
        snap = rt.human_snapshot()
        assert snap.active is False and snap.verdict == "人类"
        assert rt.snapshot().values[37] == "已关闭"
        rt.add_sample(1030.0, 140, (), wall=_midday_ts() + 30.0)
        assert rt.human_snapshot().total_count == 1

        # 重新开启 + 重置：可开始下一场
        rt.set_human_enabled(True)
        rt.reset_human_test()
        assert rt.human_snapshot().verdict == "未开始"
        assert rt.snapshot().values[37].startswith("未开始")
    finally:
        rt.close()


def test_jiao_zhu_runtime_state_labels(tmp_path):
    from heartwidget.features import MonitorRuntime

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        assert rt.snapshot().values[38] == "已关闭"
        rt.set_jiao_zhu_enabled(True)
        assert rt.snapshot().values[38] == "待命 · 手动开始"
        rt.set_jiao_zhu_state(True, "打篮球")
        assert rt.snapshot().values[38] == "降世中 · 打篮球"
        assert rt.jiao_zhu_state() == (True, "打篮球")
        rt.set_jiao_zhu_enabled(False)
        assert rt.jiao_zhu_state() == (False, "")
        assert rt.snapshot().values[38] == "已关闭"
    finally:
        rt.close()


# ======================================================================
# 人类测试窗口
# ======================================================================
def test_human_dialog_start_finish_and_aux_windows(qapp, tmp_path):
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.dialogs.human_test_dialog import HumanTestDialog

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        rt.add_sample(1000.0, 70, (), wall=_midday_ts())
        dlg = HumanTestDialog(None, runtime=rt, store=rt.features)
        dlg.show()
        qapp.processEvents()
        assert dlg.windowTitle() == "人类测试"
        assert rt.features.enabled(37) is False  # 打开窗口不自动开启

        dlg._do_action("start")
        assert rt.human_snapshot().active is True and rt.features.enabled(37) is True
        for t, bpm in ((1010.0, 70), (1012.0, 78), (1018.0, 90), (1020.0, 80)):
            rt.add_sample(t, bpm, (), wall=_midday_ts() + (t - 1000.0))
        dlg._refresh()
        assert dlg._snap.verdict == "人类"

        # 右上角齿轮 → 右侧独立设置窗；书本 → 独立说明窗（同一时刻各一）
        dlg._do_action("settings")
        qapp.processEvents()
        sd = dlg._aux.settings_window
        assert sd is not None and sd.isVisible() and sd.spec.fid == 37 and sd._show_action is False
        dlg._do_action("book")
        qapp.processEvents()
        info = dlg._aux.info_window
        assert info is not None and info.isVisible() and info.spec.fid == 37
        # 设置窗关闭保存后同步运行时并保持单实例
        sd._enabled = False
        sd.save_changes()
        qapp.processEvents()
        assert rt.features.enabled(37) is False
        assert rt.human_snapshot().active is False  # 关闭开关后会话结束
        assert not sd.isVisible()

        dlg._do_action("reset")
        assert rt.human_snapshot().total_count == 0
        dlg._do_action("close")
        qapp.processEvents()
        assert not dlg.isVisible()
    finally:
        rt.close()


# ======================================================================
# 教主降世（编舞核心 + 控制窗口）
# ======================================================================
def test_desktop_dance_core_modes_and_geometry():
    from heartwidget.features.desktop_dance import (
        AUTO_BEATS, MODES, BeatClock, Choreographer, DanceConfig, grid_homes, normalize_config,
    )

    assert list(MODES) == ["basketball", "snake", "groove", "free"]
    cfg = normalize_config({"mode": "bogus", "speed_pct": 999, "size_pct": 10, "count": 999,
                            "ball_index": -3})
    assert cfg.mode == "basketball"
    assert cfg.speed_pct == 160 and cfg.size_pct == 60 and cfg.count == 60
    assert cfg.ball_index == 0 and cfg.follow_beat is True and cfg.auto_switch is False
    assert AUTO_BEATS["basketball"] == 32.0

    W, H = 1920.0, 1080.0
    homes = grid_homes(28, W, H, 52.0)
    assert len(homes) == 28
    assert all(4.0 <= h.x <= W - 4.0 and 4.0 <= h.y <= H - 4.0 for h in homes)

    clock = BeatClock()
    tempo = clock.update(0.1, speed=1.0, follow_beat=True)
    assert clock.base_bpm == pytest.approx(120.0)
    assert tempo.beat == pytest.approx(0.2, abs=1e-6) and tempo.dbeat > 0.0
    for mode in MODES:
        chor = Choreographer(W, H, 52.0, homes, ball_index=1, mode=mode)
        poses = chor.poses(28, tempo)
        assert len(poses) == 28
        assert all(abs(p.x) < 5000 and abs(p.y) < 5000 for p in poses)
        # 切换模式有过渡混合且不崩溃
        chor.set_mode(MODES[(MODES.index(mode) + 1) % 4], clock.beat)
        assert len(chor.poses(28, tempo)) == 28
    assert len(chor.next_mode()) > 0


def test_jiao_zhu_dialog_default_off_start_stop_and_aux(qapp, tmp_path):
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.dialogs.jiao_zhu_dialog import JiaoZhuDialog, book_rect, settings_rect

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        dlg = JiaoZhuDialog(None, runtime=rt, store=rt.features)
        dlg.show()
        qapp.processEvents()
        assert dlg.windowTitle() == "教主降世"
        assert rt.features.enabled(38) is False
        assert dlg._stage is None and rt.snapshot().values[38] == "已关闭"

        # 模式切换与参数调整：写回功能配置
        dlg._do_action("mode:groove")
        assert rt.features.param(38, "mode") == "groove"
        dlg._do_action("toggle:auto_switch")
        assert rt.features.param(38, "auto_switch") is True
        dlg._do_action("param:speed_pct:+")
        assert rt.features.param(38, "speed_pct") == 105
        dlg._do_action("param:size_pct:-")
        assert rt.features.param(38, "size_pct") == 95
        dlg._do_action("param:count:-")
        assert rt.features.param(38, "count") == 26
        dlg._do_action("ball:next")
        assert rt.features.param(38, "ball_index") == 1
        dlg._do_action("ball:prev")
        assert rt.features.param(38, "ball_index") == 0

        # 开始降世：自动启用功能、启动舞台并同步运行时
        dlg._do_action("start")
        qapp.processEvents()
        assert dlg._stage is not None and dlg._stage.isVisible()
        assert rt.features.enabled(38) is True
        assert rt.snapshot().values[38] == "降世中 · 律动"

        # 运行中切换模式热更新
        dlg._do_action("mode:basketball")
        assert rt.snapshot().values[38] == "降世中 · 打篮球"
        assert dlg._stage._chor.mode == "basketball"

        # 右侧独立设置窗与说明窗
        dlg._do_action("settings")
        qapp.processEvents()
        sd = dlg._aux.settings_window
        assert sd is not None and sd.isVisible() and sd.spec.fid == 38 and sd._show_action is False
        dlg._do_action("book")
        qapp.processEvents()
        info = dlg._aux.info_window
        assert info is not None and info.isVisible() and info.spec.fid == 38
        # 设置窗把开关关掉 → 立即停止舞台恢复桌面
        sd._enabled = False
        sd.save_changes()
        qapp.processEvents()
        assert dlg._stage is None and rt.features.enabled(38) is False
        assert rt.snapshot().values[38] == "已关闭"

        # 再开始，然后关闭窗口：必须恢复桌面并停掉舞台
        dlg._do_action("start")
        qapp.processEvents()
        assert dlg._stage is not None
        dlg._do_action("reset")
        assert rt.features.param(38, "mode") == "basketball"
        assert rt.features.param(38, "speed_pct") == 100
        assert rt.features.param(38, "count") == 28
        stage = dlg._stage
        dlg.close()
        assert dlg._stage is None
        assert not stage.isVisible()
        qapp.processEvents()
        assert rt.jiao_zhu_state() == (False, "")
    finally:
        rt.close()


# ======================================================================
# 面板入口互斥 + 功能设置窗联动
# ======================================================================
def test_spark_window_exclusivity_for_new_feature_windows(qapp, tmp_path):
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.spark_window import SparkWindow

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()
        sp._open_feature(37)
        qapp.processEvents()
        assert sp._human_dialog is not None and sp._human_dialog.isVisible()
        sp._open_feature(38)
        qapp.processEvents()
        assert sp._jiao_zhu_dialog is not None and sp._jiao_zhu_dialog.isVisible()
        assert sp._human_dialog is None
        # 功能 36 动态识别仍可打开，并会关闭教主降世窗口（同时恢复桌面）
        jz = sp._jiao_zhu_dialog
        sp._open_feature(36)
        qapp.processEvents()
        assert sp._jiao_zhu_dialog is None
        assert jz._stage is None
        assert rt.jiao_zhu_state()[0] is False
        assert sp._activity_dialog is not None and sp._activity_dialog.isVisible()
        # 同一卡片重复点只复用单实例
        sp._open_feature(36)
        qapp.processEvents()
        assert sp._activity_dialog.isVisible()
        sp._activity_dialog.close()
        qapp.processEvents()
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_feature_settings_dialog_actions_for_37_38(qapp, tmp_path):
    from heartwidget.features import FEATURES_BY_ID, MonitorRuntime
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        for fid in (37, 38):
            sd = FeatureSettingsDialog(None, FEATURES_BY_ID[fid], rt.features, runtime=rt)
            sd.show()
            qapp.processEvents()
            assert sd._action_label() != ""
            sd._enabled = True
            sd.save_changes()
            qapp.processEvents()
            assert rt.features.enabled(fid) is True
            assert not sd.isVisible()  # 保存并关闭
        assert rt.snapshot().values[37] != "已关闭"
        assert rt.snapshot().values[38] == "待命 · 手动开始"
        # 37/38 设置窗均不提供内嵌动作按钮（由独立窗口右上齿轮/书本进入）
        sd37 = FeatureSettingsDialog(None, FEATURES_BY_ID[37], rt.features, runtime=rt, show_action=False)
        assert sd37._show_action is False
        sd37.close()
    finally:
        rt.close()