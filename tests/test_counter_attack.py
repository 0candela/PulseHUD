"""反击（fid 35）：目录/双面板、检测器、运行时、独立窗口与互斥测试。"""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from heartwidget.features.catalog import SIMPLE_FEATURES  # noqa: E402
from heartwidget.features.counter_attack import (  # noqa: E402
    SONG_TITLE, TAGLINE, CounterAttackDetector, counter_attack_music_path,
)
from heartwidget.features.runtime import MonitorRuntime  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _put_music(root: Path) -> Path:
    path = root / "用户数据" / "音乐" / "特色" / "反击(Counter Attack).mp3"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"ID3test")
    return path


# ======================================================================
# 目录 / 双面板 / 默认关闭 / 音乐文件定位
# ======================================================================
def test_counter_attack_catalog_dual_panels_defaults_and_music_path(tmp_path):
    from heartwidget.features import FEATURES_BY_ID, LISTED_FEATURES
    from heartwidget.features.store import FeatureStore
    from heartwidget.ui.world_tree import WORLD_CATEGORIES_BY_KEY

    spec = FEATURES_BY_ID[35]
    assert spec.title == "反击" and spec.action == "counter_attack_window" and spec.listed
    assert spec.status != "暂未实现" and "默认关闭" in spec.how
    assert TAGLINE in spec.what and SONG_TITLE in spec.what
    assert "Cynthia_祁言" in spec.what and "BUTON" in spec.what
    assert {p.key for p in spec.params} == {"deaths", "window_s", "hr_min", "hr_max"}
    assert 35 in [f.fid for f in LISTED_FEATURES]
    assert 35 in [f.fid for f in SIMPLE_FEATURES]
    special = WORLD_CATEGORIES_BY_KEY["special"]
    assert 35 in special.fids and "反击" in special.hint
    assert "挑战者" not in special.hint

    store = FeatureStore(None)
    assert store.enabled(35) is False
    assert store.param(35, "deaths") == 3
    assert store.param(35, "window_s") == 180
    assert store.param(35, "hr_min") == 50 and store.param(35, "hr_max") == 125

    root = _root(tmp_path)
    assert counter_attack_music_path(root) is None
    path = _put_music(root)
    assert counter_attack_music_path(root) == path


# ======================================================================
# 检测器：连续受挫 + 心率合理 + 冷却 / 窗口 / 手动触发 / 辅助识别
# ======================================================================
def test_detector_triggers_on_reasonable_defeats_and_rejects_bad_hr():
    d = CounterAttackDetector()
    d.start(mono=0.0, wall=1000.0, bpm=75)
    assert d.snapshot(now_mono=0.0, enabled=False).summary_text == "已关闭"

    # 心率偏高：记录事件但不计入连败
    assert d.record_defeat(5.0, 1005.0, 150) is False
    snap = d.snapshot(now_mono=5.0)
    assert snap.recent_count == 0 and snap.events[-1].kind == "rejected"
    assert snap.events[-1].hr_ok is False and snap.hr_ok is False
    # 心率偏低：同样不计数
    assert d.record_defeat(6.0, 1006.0, 42) is False
    snap = d.snapshot(now_mono=6.0)
    assert snap.recent_count == 0 and snap.events[-1].kind == "rejected"

    assert d.record_defeat(10.0, 1010.0, 78) is False
    assert d.record_defeat(20.0, 1020.0, 82) is False
    snap = d.snapshot(now_mono=20.0)
    assert snap.recent_count == 2 and snap.trigger_count == 0 and snap.events[-1].kind == "defeat"
    assert "连败 2/3" in snap.summary_text
    # 第三次达到阈值：触发
    assert d.record_defeat(30.0, 1030.0, 86) is True
    snap = d.snapshot(now_mono=30.0)
    assert snap.recent_count == 0 and snap.trigger_count == 1 and snap.trigger_serial == 1
    assert snap.events[-1].kind == "trigger" and "反击触发" in snap.events[-1].label
    assert "反击中" in snap.summary_text
    # 手动立即反击：不要求连败，直接触发
    d.force_trigger(31.0, 1031.0, 150)
    snap = d.snapshot(now_mono=31.0)
    assert snap.trigger_count == 2 and snap.trigger_serial == 2
    assert snap.events[-1].label == "手动反击"


def test_detector_window_expiry_and_cooldown():
    d = CounterAttackDetector()
    d.configure(defeats_needed=3, window_s=60, hr_min=50, hr_max=125, cooldown_s=30)
    d.start(mono=0.0, wall=2000.0, bpm=70)
    assert d.record_defeat(10.0, 2010.0, 75) is False
    assert d.record_defeat(40.0, 2040.0, 76) is False
    # 80 秒时第一次已超出 60 秒窗口，不计入
    assert d.record_defeat(80.0, 2080.0, 77) is False
    snap = d.snapshot(now_mono=80.0)
    assert snap.recent_count == 2 and snap.trigger_count == 0
    assert d.record_defeat(90.0, 2090.0, 78) is True
    snap = d.snapshot(now_mono=90.0)
    assert snap.trigger_serial == 1 and snap.cooldown_remaining_s == pytest.approx(30.0, abs=0.1)
    # 冷却中继续记录：会累计但不立即重复触发
    for i, t in enumerate((95.0, 96.0, 97.0, 98.0)):
        assert d.record_defeat(t, 2100.0 + i, 80) is False
    snap = d.snapshot(now_mono=98.0)
    assert snap.trigger_count == 1 and snap.recent_count == 4
    assert d.record_defeat(121.0, 2131.0, 81) is True
    assert d.snapshot(now_mono=121.0).trigger_serial == 2


def test_detector_auto_tilt_auxiliary_and_hr_guard():
    d = CounterAttackDetector()
    d.configure(defeats_needed=2, window_s=180, hr_min=50, hr_max=125, cooldown_s=10)
    d.start(mono=0.0, wall=3000.0, bpm=70)
    # 8 秒内 70 → 86（+16 ≥ 14）记一次疑似破防
    assert d.add_sample(0.0, 3000.0, 70) is False
    assert d.add_sample(2.0, 3002.0, 70) is False
    assert d.add_sample(6.0, 3006.0, 86) is False
    snap = d.snapshot(now_mono=6.0)
    assert snap.recent_count == 1 and snap.events[-1].kind == "tilt"
    # 超出合理上限的骤升不计入
    assert d.add_sample(30.0, 3030.0, 70) is False
    assert d.add_sample(32.0, 3032.0, 150) is False
    snap = d.snapshot(now_mono=32.0)
    assert snap.recent_count == 1 and snap.events[-1].kind == "tilt"
    # 冷却结束后再急升 → 达到 2 次触发
    assert d.add_sample(40.0, 3040.0, 70) is False
    assert d.add_sample(42.0, 3042.0, 70) is False
    assert d.add_sample(45.0, 3045.0, 86) is True
    snap = d.snapshot(now_mono=45.0)
    assert snap.trigger_count == 1 and snap.trigger_serial == 1
    assert [e.kind for e in snap.events[-2:]] == ["tilt", "trigger"]


# ======================================================================
# 运行时接入
# ======================================================================
def test_runtime_counter_attack_enable_defeat_value_and_controls(tmp_path):
    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        assert rt.features.enabled(35) is False
        assert rt.snapshot().values[35] == "已关闭"

        snap = rt.start_counter_attack()
        assert rt.features.enabled(35) is True and snap.active is True
        rt.add_sample(10.0, 76, (), wall=1000.0)
        assert rt.snapshot().values[35] == "守护中 · 待命"

        # 心率合理下连续 3 次被击杀
        for i, bpm in enumerate((78, 82, 85)):
            rt.add_sample(20.0 + i * 5.0, bpm, (), wall=1020.0 + i * 5.0)
            snap = rt.record_counter_attack_defeat()
            if i < 2:
                assert snap.trigger_serial == 0 and snap.recent_count == i + 1
        assert snap.trigger_serial == 1 and snap.trigger_count == 1
        assert snap.events[-1].kind == "trigger"

        rt.set_counter_attack_music_playing(True)
        assert rt.snapshot().values[35] == "反击中 · 播放音乐"
        rt.set_counter_attack_music_playing(False)
        assert rt.snapshot().values[35] != "反击中 · 播放音乐"

        # 手动立即反击
        snap = rt.force_counter_attack()
        assert snap.trigger_count == 2 and snap.trigger_serial == 2

        # 心率过高：不计入连败，给出拒绝事件
        rt.add_sample(60.0, 150, (), wall=1100.0)
        before = rt.counter_attack_snapshot().recent_count
        snap = rt.record_counter_attack_defeat()
        assert snap.recent_count == before and snap.events[-1].kind == "rejected"

        # 清空记录：保持启用但事件清零
        snap = rt.reset_counter_attack()
        assert snap.events == () and snap.trigger_count == 0 and snap.enabled is True
        # 暂停守护：关闭开关并停止检测
        snap = rt.stop_counter_attack()
        assert snap.enabled is False and snap.active is False
        assert rt.snapshot().values[35] == "已关闭"
        # 设置窗开关也能启用/关闭
        rt.set_counter_attack_enabled(True)
        assert rt.features.enabled(35) is True and rt.counter_attack_snapshot().active is True
        rt.set_counter_attack_enabled(False)
        assert rt.features.enabled(35) is False and rt.snapshot().values[35] == "已关闭"
    finally:
        rt.close()


# ======================================================================
# 独立窗口：样式/交互/触发播放/设置窗与说明窗/互斥
# ======================================================================
def test_counter_attack_dialog_controls_music_and_aux(qapp, tmp_path, monkeypatch):
    from heartwidget.audio.mci import MciPlayer
    from heartwidget.ui.dialogs.counter_attack_dialog import (
        CounterAttackDialog, book_rect, defeat_rect, force_rect, reset_rect,
        settings_rect, start_rect,
    )
    from heartwidget.ui.dialogs.feature_info_dialog import FeatureInfoDialog
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog

    monkeypatch.setattr(MciPlayer, "play", lambda self, path, loop=True: True)
    monkeypatch.setattr(MciPlayer, "stop", lambda self: None)
    root = _root(tmp_path)
    _put_music(root)
    rt = MonitorRuntime(root=root)
    try:
        rt.add_sample(1.0, 76, (), wall=1000.0)
        dlg = CounterAttackDialog(None, runtime=rt, store=rt.features)
        dlg.show()
        qapp.processEvents()
        assert not dlg.grab().isNull()
        assert dlg.windowTitle() == "反击"

        # 点「开始反击守护」
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, start_rect().center().toPoint())
        qapp.processEvents()
        assert rt.features.enabled(35) is True and dlg._snap.active is True

        # 两次击杀不触发，第三次触发并开始播放
        for i in range(2):
            rt.add_sample(2.0 + i, 82, (), wall=1002.0 + i)
            QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, defeat_rect().center().toPoint())
            qapp.processEvents()
        assert dlg._snap.recent_count == 2 and dlg._music_playing is False
        rt.add_sample(5.0, 84, (), wall=1005.0)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, defeat_rect().center().toPoint())
        qapp.processEvents()
        assert dlg._snap.trigger_count == 1 and dlg._music_playing is True
        assert rt.snapshot().values[35] == "反击中 · 播放音乐"
        assert "反击" in dlg._status

        # 「立即反击」手动触发
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, force_rect().center().toPoint())
        qapp.processEvents()
        assert dlg._snap.trigger_count == 2 and dlg._music_playing is True

        # 「清空」记录并停止音乐
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, reset_rect().center().toPoint())
        qapp.processEvents()
        assert dlg._snap.events == () and dlg._music_playing is False
        assert rt.snapshot().values[35] != "反击中 · 播放音乐"

        # 右上角齿轮 → 独立设置窗（右侧弹出，不显示「打开反击窗」快捷按钮）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd = dlg._aux.settings_window
        assert isinstance(sd, FeatureSettingsDialog) and sd.isVisible()
        assert sd.spec.fid == 35 and sd._show_action is False
        # 书本 → 独立说明窗，与设置窗互斥
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, book_rect().center().toPoint())
        qapp.processEvents()
        info = dlg._aux.info_window
        assert isinstance(info, FeatureInfoDialog) and info.isVisible() and info.spec.fid == 35
        assert not sd.isVisible()
        # 重新播放后关闭窗口：音乐停止且计时器停止
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, force_rect().center().toPoint())
        qapp.processEvents()
        assert dlg._music_playing is True
        dlg.close()
        qapp.processEvents()
        assert dlg._music_playing is False and not dlg._timer.isActive()
    finally:
        rt.close()


def test_spark_window_counter_exclusivity_settings_action_and_zone_duck(qapp, tmp_path, monkeypatch):
    from heartwidget.audio.mci import MciPlayer
    from heartwidget.features import FEATURES_BY_ID
    from heartwidget.ui.dialogs.counter_attack_dialog import CounterAttackDialog
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog
    from heartwidget.ui.spark_window import SparkWindow

    monkeypatch.setattr(MciPlayer, "play", lambda self, path, loop=True: True)
    monkeypatch.setattr(MciPlayer, "stop", lambda self: None)
    root = _root(tmp_path)
    _put_music(root)

    class FakeZone:
        paused = False
        is_playing = True
        toggles = 0

        def toggle_pause(self):
            self.paused = not self.paused
            self.toggles += 1
            return self.paused

    zone = FakeZone()
    rt = MonitorRuntime(root=root)
    sp = None
    try:
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=None, zone_music=zone)
        sp.show()
        qapp.processEvents()
        sp._open_feature(35)
        qapp.processEvents()
        dlg = sp._counter_attack_dialog
        assert isinstance(dlg, CounterAttackDialog) and dlg.isVisible()
        # 与人类测试 / 动态识别等其他功能窗口互斥
        sp._open_feature(37)
        qapp.processEvents()
        assert sp._human_dialog is not None and sp._human_dialog.isVisible()
        assert sp._counter_attack_dialog is None and not dlg.isVisible()
        sp._open_feature(35)
        qapp.processEvents()
        dlg2 = sp._counter_attack_dialog
        assert isinstance(dlg2, CounterAttackDialog) and dlg2.isVisible()
        assert sp._human_dialog is None
        # 同一卡片重复点击只复用单实例
        sp._open_feature(35)
        qapp.processEvents()
        assert sp._counter_attack_dialog is dlg2

        # 触发音乐时暂时暂停背景区间音乐，关闭窗口后恢复
        rt.add_sample(1.0, 76, (), wall=1000.0)
        dlg2._do_action("force")
        qapp.processEvents()
        assert dlg2._music_playing is True
        assert zone.paused is True and zone.toggles == 1
        dlg2.close()
        qapp.processEvents()
        assert zone.paused is False and zone.toggles == 2
        assert sp._counter_attack_dialog is None

        # 设置窗快捷动作「打开反击窗」+ 开关同步
        sd = FeatureSettingsDialog(None, FEATURES_BY_ID[35], rt.features, runtime=rt)
        sd.show()
        qapp.processEvents()
        assert sd._action_label() == "打开反击窗"
        sd._enabled = True
        sd._run_action()
        qapp.processEvents()
        win = sd._counter_attack_window
        assert isinstance(win, CounterAttackDialog) and win.isVisible()
        assert rt.features.enabled(35) is True and rt.counter_attack_snapshot().active is True
        sd.close()
        qapp.processEvents()
        assert win.isVisible() is False
    finally:
        if sp is not None:
            sp.close()
            qapp.processEvents()
        rt.close()