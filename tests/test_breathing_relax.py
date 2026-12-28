"""「引导呼吸放松」独立窗口测试：页面切换、节律状态机、运行时同步与安全停止。"""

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


def test_breathing_catalog_removes_settings_and_uses_new_title():
    from heartwidget.features import FEATURES_BY_ID, LISTED_FEATURES, SIMPLE_FEATURES
    from heartwidget.ui.world_tree import WORLD_CATEGORIES_BY_KEY

    spec = FEATURES_BY_ID[33]
    assert spec.title == "引导呼吸放松"
    assert spec.params == () and spec.action == ""
    assert "4-7-8" in spec.what and "箱式呼吸" in spec.what and "共振呼吸" in spec.what
    # 两个面板都必须保留该功能（简洁模式卡片网格 + 世界树分类）
    assert 33 in [f.fid for f in LISTED_FEATURES]
    assert 33 in [f.fid for f in SIMPLE_FEATURES]
    assert 33 in [fid for cat in WORLD_CATEGORIES_BY_KEY.values() for fid in cat.fids]


def test_breathing_techniques_patterns_match_references():
    from heartwidget.ui.dialogs.breathing_relax_dialog import TECHNIQUES

    by_key = {t.key: t for t in TECHNIQUES}
    assert list(by_key) == ["478", "box", "coherent"]
    t478 = by_key["478"]
    assert [(p.kind, p.seconds) for p in t478.phases] == [("inhale", 4.0), ("hold_in", 7.0), ("exhale", 8.0)]
    assert t478.cycle_seconds == 19.0
    box = by_key["box"]
    assert [(p.kind, p.seconds) for p in box.phases] == [
        ("inhale", 4.0), ("hold_in", 4.0), ("exhale", 4.0), ("hold_out", 4.0),
    ]
    coh = by_key["coherent"]
    assert [(p.kind, p.seconds) for p in coh.phases] == [("inhale", 5.0), ("exhale", 5.0)]
    assert coh.breaths_per_min == pytest.approx(6.0)
    assert "安全提示" in __import__(
        "heartwidget.ui.dialogs.breathing_relax_dialog", fromlist=["SAFETY_NOTE"]
    ).SAFETY_NOTE


def test_breathing_dialog_state_machine_pause_reset_and_runtime_sync(qapp, tmp_path):
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.dialogs.breathing_relax_dialog import BreathingRelaxDialog

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        rt.add_sample(1000.0, 72, (), wall=_midday_ts())
        dlg = BreathingRelaxDialog(None, runtime=rt, store=rt.features)
        dlg.show()
        qapp.processEvents()
        assert dlg.windowTitle() == "引导呼吸放松"
        assert dlg.state == "idle" and rt.breathing is False

        # 开始 4-7-8：吸气 4 → 屏息 7 → 呼气 8，并同步阶段文本给运行时
        dlg.toggle_primary()
        assert dlg.state == "running" and rt.breathing is True
        rt.add_sample(1001.0, 72, (), wall=_midday_ts() + 1)
        assert rt.snapshot().values[33].startswith("吸气")
        dlg._advance(2.0)
        assert dlg.phase.kind == "inhale" and dlg.phase_remain == pytest.approx(2.0)
        dlg._advance(2.0)
        assert dlg.phase.kind == "hold_in" and dlg.phase_remain == pytest.approx(7.0)
        dlg._advance(7.0)
        assert dlg.phase.kind == "exhale" and dlg.phase_remain == pytest.approx(8.0)
        dlg._advance(8.0)
        assert dlg.phase.kind == "inhale" and dlg.rounds_done == 1
        assert dlg.total_elapsed == pytest.approx(19.0)

        # 暂停：倒计时冻结，运行时显示已暂停；继续后按剩余时间接着走
        dlg._advance(1.2)
        dlg.toggle_primary()
        assert dlg.state == "paused"
        remain_before = dlg.phase_remain
        assert remain_before == pytest.approx(2.8, abs=0.02)
        assert rt.snapshot().values[33] == "已暂停"
        dlg._advance(5.0)
        assert dlg.phase_remain == pytest.approx(remain_before)
        dlg.toggle_primary()
        assert dlg.state == "running"

        # 切换呼吸法会重置本次练习并停止运行时呼吸状态
        dlg.select_technique(2)
        assert dlg.technique.key == "coherent" and dlg.state == "idle"
        assert dlg.rounds_done == 0 and rt.breathing is False

        # 共振呼吸 5-5：18 轮（180 秒）完成后进入 done 并停止呼吸引导
        dlg.toggle_primary()
        assert dlg.phase.kind == "inhale" and dlg.phase_remain == pytest.approx(5.0)
        dlg._advance(5.0)
        assert dlg.phase.kind == "exhale" and dlg.phase_remain == pytest.approx(5.0)
        dlg._advance(175.0)
        assert dlg.state == "done" and dlg.rounds_done == 18
        assert dlg.total_elapsed == pytest.approx(180.0)
        assert rt.breathing is False
        rt.add_sample(1002.0, 72, (), wall=_midday_ts() + 2)
        assert rt.snapshot().values[33].startswith("已完成 18 轮")

        # 重置与关闭
        dlg.reset()
        assert dlg.state == "idle" and dlg.rounds_done == 0
        dlg.toggle_primary()
        assert rt.breathing is True
        dlg.close()
        qapp.processEvents()
        assert rt.breathing is False
    finally:
        rt.close()


def test_breathing_dialog_clicks_paint_and_no_settings_entry(qapp, tmp_path):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtTest import QTest
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.dialogs.breathing_relax_dialog import (
        BreathingRelaxDialog, MW, MH, close_rect, primary_rect, reset_rect, technique_rect,
    )

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        dlg = BreathingRelaxDialog(None, runtime=rt, store=rt.features)
        dlg.show()
        qapp.processEvents()
        assert dlg.width() == int(MW) and dlg.height() == int(MH)
        assert not dlg.grab().isNull()
        # 三种呼吸法标签均可点击切换
        for i in (1, 2, 0):
            QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, technique_rect(i).center().toPoint())
            qapp.processEvents()
            assert dlg._tech_index == i and dlg.state == "idle"
        # 主按钮开始/暂停、重置按钮
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, primary_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.state == "running" and rt.breathing is True
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, primary_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.state == "paused"
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, reset_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.state == "idle" and rt.breathing is False
        assert not dlg.grab().isNull()
        # 关闭按钮
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, close_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.isVisible() is False
        # 主按钮与重置、关闭不重叠
        assert not primary_rect().intersects(reset_rect())
        assert not reset_rect().intersects(close_rect())
        assert isinstance(dlg.rect(), object) and dlg.contentsRect().contains(QRectF(0, 0, 1, 1).toRect())
    finally:
        rt.close()


def test_breathing_top_controls_settings_info_close_and_runtime_stop(qapp, tmp_path):
    """引导呼吸放松主流程无参数配置，右上角统一补齐齿轮（设置窗）、书本（说明）与关闭按钮。"""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    from heartwidget.features.runtime import MonitorRuntime
    from heartwidget.ui.dialogs.breathing_relax_dialog import (
        BreathingRelaxDialog, book_rect, settings_rect, top_close_rect,
    )
    from heartwidget.ui.dialogs.feature_info_dialog import FeatureInfoDialog
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog
    from heartwidget.ui.dialogs.placement import beside_point

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        dlg = BreathingRelaxDialog(None, runtime=rt, store=rt.features)
        dlg.move(-500, 80)
        dlg.show()
        qapp.processEvents()
        for r, key in ((settings_rect(), "settings"), (book_rect(), "book"),
                       (top_close_rect(), "top_close")):
            assert dlg._hit_at(r.center()) == key
            assert dlg._in_top_controls(r.center())
        assert dlg._hit_at(QPointF(120.0, 24.0)) == ""
        assert not dlg.grab().isNull()

        # 齿轮：右侧弹独立设置窗（无参数说明，不显示动作按钮）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd = dlg._aux.settings_window
        assert isinstance(sd, FeatureSettingsDialog) and sd.isVisible()
        assert sd.spec.fid == 33 and sd._show_action is False
        assert sd.pos() == beside_point(dlg, sd, gap=10, align_top=True)

        # 书本说明与设置窗互斥
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, book_rect().center().toPoint())
        qapp.processEvents()
        info = dlg._aux.info_window
        assert isinstance(info, FeatureInfoDialog) and info.isVisible() and info.spec.fid == 33
        assert not sd.isVisible()

        # 开始练习后点右上角关闭：窗口关闭、运行时呼吸状态停止、说明窗一并关闭
        dlg.toggle_primary()
        qapp.processEvents()
        assert dlg.state == "running" and rt.breathing is True
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, top_close_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.isVisible() is False and info.isVisible() is False
        assert rt.breathing is False
    finally:
        rt.close()