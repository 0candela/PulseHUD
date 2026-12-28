"""恐怖片模式：惊吓刺激计数、承受能力评估、独立窗口；圆球五连点已分离到世界树核心窗口。"""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from heartwidget.features.catalog import FEATURES_BY_ID  # noqa: E402
from heartwidget.features.horror_mode import HorrorDetector, tolerance_for_count  # noqa: E402
from heartwidget.features.runtime import MonitorRuntime  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _feed(rt: MonitorRuntime, mono: float, bpm: int, wall: float, *, rr=()) -> None:
    rt.add_sample(mono, int(bpm), tuple(rr), wall=wall)


def test_horror_tolerance_is_strictly_weaker_as_scare_count_grows():
    assert tolerance_for_count(0)[0] == "极强"
    assert tolerance_for_count(1)[0] == "较强"
    assert tolerance_for_count(2)[0] == "较强"
    assert tolerance_for_count(3)[0] == "一般"
    assert tolerance_for_count(5)[0] == "一般"
    assert tolerance_for_count(6)[0] == "较弱"
    assert tolerance_for_count(9)[0] == "较弱"
    assert tolerance_for_count(10)[0] == "弱"
    assert tolerance_for_count(25)[0] == "弱"
    levels = [tolerance_for_count(c)[2] for c in (0, 1, 2, 3, 5, 6, 9, 10)]
    assert levels == sorted(levels, reverse=True)
    assert levels[0] == 5 and levels[-1] == 1
    assert len(set(tolerance_for_count(c)[1] for c in (0, 1, 3, 6, 10))) == 5


def test_horror_detector_counts_abrupt_rises_merges_one_scare_and_rearms():
    det = HorrorDetector()
    det.start(mono=100.0, wall=1000.0)
    # 平稳基线：不产生惊吓
    for i in range(6):
        det.add_sample(100.0 + i, 1000.0 + i, 70)
    snap = det.snapshot(now_mono=105.0)
    assert snap.count == 0 and snap.tolerance_label == "极强"
    # 6 秒窗口内 70 → 96（+26 ≥ 15）触发第 1 次惊吓
    ev = None
    for i, bpm in ((6, 76), (7, 88), (8, 96)):
        ev = det.add_sample(100.0 + i, 1000.0 + i, bpm) or ev
    snap = det.snapshot(now_mono=108.0)
    assert ev is not None and ev.index == 1
    assert ev.from_bpm == 70 and ev.peak_bpm == 88 and ev.delta_bpm == 18
    snap = det.snapshot(now_mono=108.0)
    assert snap.count == 1 and snap.tolerance_label == "较强"
    assert snap.peak_bpm == 96
    assert snap.events[-1].from_bpm == 70 and snap.events[-1].peak_bpm == 96
    assert snap.events[-1].delta_bpm == 26
    # 冷却内继续升高：只更新同一次峰值，不重复计数
    det.add_sample(110.0, 1010.0, 108)
    det.add_sample(111.0, 1011.0, 102)
    snap = det.snapshot(now_mono=111.0)
    assert snap.count == 1 and snap.peak_bpm == 108
    assert snap.events[-1].peak_bpm == 108
    assert snap.events[-1].peak_bpm == 108
    # 冷却结束且心率回落后，再次骤升 → 第 2 次
    for i, bpm in ((29, 82), (30, 82), (31, 100)):
        det.add_sample(100.0 + i, 1000.0 + i, bpm)
    snap = det.snapshot(now_mono=131.0)
    assert snap.count == 2 and snap.tolerance_label == "较强"
    # 缓缓上升（超阈值但超 6 秒窗口）不触发
    det.reset(mono=200.0, wall=2000.0)
    det.add_sample(200.0, 2000.0, 70)
    for i, bpm in enumerate((73, 78, 84, 90, 96)):
        det.add_sample(201.0 + i, 2001.0 + i, bpm)
    # 近期最低仍为 70，5 秒内 +26 会触发——改用每 2 秒采样、窗口内最高幅度不足阈值
    det.reset(mono=300.0, wall=3000.0)
    det.add_sample(300.0, 3000.0, 70)
    for i, bpm in enumerate((78, 86, 94, 102, 110)):
        det.add_sample(300.0 + (i + 1) * 2.0, 3002.0 + i * 2.0, bpm)
    # 每一步只比 2 秒前 +8，但 6 秒内累计从 86→110 达 24，仍可能触发；用 1 秒 +2 的缓升确认不触发
    det.reset(mono=400.0, wall=4000.0)
    for i in range(30):
        det.add_sample(400.0 + i, 4000.0 + i, 70 + i * 2)  # 1 秒 +2，6 秒 +12 < 15
    assert det.snapshot(now_mono=430.0).count == 0


def test_horror_runtime_lifecycle_values_and_persistence_of_settings(tmp_path):
    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        spec = FEATURES_BY_ID[34]
        assert spec.title == "恐怖片模式" and spec.status == "可用"
        assert spec.action == "horror_window"
        snap = rt.snapshot()
        # 默认关闭；手动开始统计时自动启用
        assert rt.features.enabled(34) is False
        assert snap.values[34] == "已关闭"
        assert rt.horror_snapshot().active is False

        started = rt.start_horror_mode()
        assert rt.features.enabled(34) is True
        assert started.active is True and started.count == 0
        base = time.monotonic() + 1.0
        wb = time.time()
        for i in range(6):
            _feed(rt, base + i, 70, wb + i)
        snap = rt.horror_snapshot()
        assert snap.active and snap.count == 0
        assert snap.summary_text == "0 次惊吓 · 承受力极强"
        assert rt.snapshot().values[34] == "0 次惊吓 · 承受力极强"

        for i, bpm in ((6, 77), (7, 88), (8, 97)):
            _feed(rt, base + i, bpm, wb + i)
        snap = rt.horror_snapshot()
        assert snap.count == 1 and snap.tolerance_label == "较强"
        assert snap.events[-1].from_bpm == 70 and snap.events[-1].peak_bpm == 97
        assert rt.snapshot().values[34] == "1 次惊吓 · 承受力较强"

        # 修改阈值写入配置后立即生效（冷却窗口调短）
        rt.features.set_param(34, "cooldown_s", 5)
        rt.features.set_param(34, "delta_bpm", 12)
        snap = rt.horror_snapshot()
        assert snap.delta_bpm == 12 and snap.cooldown_s == 5.0

        stopped = rt.stop_horror_mode()
        assert stopped.active is False and stopped.count == 1
        assert rt.snapshot().values[34].endswith("（已结束）")
        reset = rt.reset_horror_mode()
        assert reset.active is False and reset.count == 0
        assert rt.snapshot().values[34] == "未开始"

        # 关闭功能后停止统计并显示已关闭
        rt.start_horror_mode()
        rt.set_horror_enabled(False)
        assert rt.horror_snapshot().active is False
        assert rt.snapshot().values[34] == "已关闭"
        rt.set_horror_enabled(True)
        assert rt.snapshot().values[34] == "未开始"
    finally:
        rt.close()


def test_horror_dialog_start_reset_stop_and_offscreen_render(qapp, tmp_path):
    from heartwidget.ui.dialogs.horror_mode_dialog import (
        HorrorModeDialog, close_rect, start_rect, reset_rect,
    )

    # 无 runtime 也能安全绘制
    idle = HorrorModeDialog(None)
    idle.show()
    qapp.processEvents()
    pix = idle.grab()
    assert not pix.isNull() and pix.width() == 620 and pix.height() == 650
    idle.close()
    qapp.processEvents()

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        dlg = HorrorModeDialog(None, runtime=rt, store=rt.features)
        dlg.show()
        qapp.processEvents()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, start_rect().center().toPoint())
        qapp.processEvents()
        assert rt.horror_snapshot().active is True
        base = time.monotonic() + 1.0
        wb = time.time()
        for i in range(6):
            _feed(rt, base + i, 72, wb + i)
        for i, bpm in ((6, 80), (7, 92), (8, 101)):
            _feed(rt, base + i, bpm, wb + i)
        dlg._refresh()
        qapp.processEvents()
        assert dlg._snap.count == 1
        assert not dlg.grab().isNull()
        # 重置统计（保持本场进行中，计数归零）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, reset_rect().center().toPoint())
        qapp.processEvents()
        assert dlg._snap.count == 0 and rt.horror_snapshot().active is True
        # 再次点击开始键 = 结束本场
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, start_rect().center().toPoint())
        qapp.processEvents()
        assert rt.horror_snapshot().active is False
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, close_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.isVisible() is False
        rt.close()
    finally:
        try:
            rt.close()
        except Exception:
            pass


def test_horror_dialog_top_controls_settings_info_close_and_right_popup(qapp, tmp_path):
    """恐怖片模式：右上角齿轮弹右侧独立设置窗、书本说明书、关闭窗口；关闭主窗一并收起辅助窗。"""
    from heartwidget.ui.dialogs.feature_info_dialog import FeatureInfoDialog
    from heartwidget.ui.dialogs.feature_settings_dialog import (
        FeatureSettingsDialog, _ACTION_RECT, _SAVE_RECT,
    )
    from heartwidget.ui.dialogs.horror_mode_dialog import (
        HorrorModeDialog, book_rect, close_rect, settings_rect, top_close_rect,
    )
    from heartwidget.ui.dialogs.placement import beside_point

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        dlg = HorrorModeDialog(None, runtime=rt, store=rt.features)
        dlg.move(-500, 80)
        dlg.show()
        qapp.processEvents()
        assert not dlg.grab().isNull()
        # 右上角三键不与拖拽区冲突，底部关闭键仍保留
        assert dlg._hit_at(QPointF(120.0, 24.0)) == ""
        for r, key in ((settings_rect(), "settings"), (book_rect(), "book"),
                       (top_close_rect(), "top_close")):
            assert dlg._hit_at(r.center()) == key
            assert dlg._in_top_controls(r.center())
        assert not dlg._in_top_controls(close_rect().center())

        # 点齿轮：弹出右侧独立设置窗（不是本窗口自己，且不显示「打开恐怖片窗」动作避免套娃）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd = dlg._aux.settings_window
        assert isinstance(sd, FeatureSettingsDialog) and sd.isVisible()
        assert sd.spec.fid == 34 and sd.windowTitle() == "恐怖片模式"
        assert sd.pos() == beside_point(dlg, sd, gap=10, align_top=True)
        assert sd._show_action is False
        assert sd._hit_at(_ACTION_RECT.center()) != "action"
        assert not sd.grab().isNull()

        # 修改阈值并保存并关闭：设置窗关闭，主窗保留，阈值写入存储
        before = int(rt.features.param(34, "delta_bpm"))
        cr = sd._param_control_rect(0)
        QTest.mouseClick(sd, Qt.LeftButton, Qt.NoModifier,
                         QPoint(int(cr.right() - 10), int(cr.center().y())))
        QTest.mouseClick(sd, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert int(rt.features.param(34, "delta_bpm")) == before + 1
        assert not sd.isVisible() and dlg.isVisible()

        # 点书本：打开独立说明书，设置窗与说明书互斥
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd2 = dlg._aux.settings_window
        assert isinstance(sd2, FeatureSettingsDialog) and sd2.isVisible()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, book_rect().center().toPoint())
        qapp.processEvents()
        info = dlg._aux.info_window
        assert isinstance(info, FeatureInfoDialog) and info.isVisible()
        assert info.spec.fid == 34
        assert not sd2.isVisible()
        assert info.pos() == beside_point(dlg, info, gap=10, align_top=True)

        # 开着说明书再点齿轮：说明书关闭，新设置窗打开
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd3 = dlg._aux.settings_window
        assert isinstance(sd3, FeatureSettingsDialog) and sd3.isVisible()
        assert not info.isVisible()

        # 右上角关闭按钮直接关闭窗口，并收起设置窗
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, top_close_rect().center().toPoint())
        qapp.processEvents()
        assert not dlg.isVisible()
        assert not sd3.isVisible() and not info.isVisible()
    finally:
        rt.close()


def test_spark_core_five_rapid_clicks_open_core_window_not_horror(qapp, tmp_path):
    from PySide6.QtWidgets import QApplication
    from heartwidget.features.runtime import MonitorRuntime
    from heartwidget.ui.dialogs.horror_mode_dialog import HorrorModeDialog
    from heartwidget.ui.dialogs.world_tree_core_dialog import WorldTreeCoreDialog
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_WORLD_TREE, PanelModeStore, WORLD_CORE_CENTER, core_at

    assert core_at(WORLD_CORE_CENTER)
    assert not core_at(QPointF(260.0, 400.0))
    assert not core_at(QPointF(100.0, 452.0))

    rt = MonitorRuntime(root=_root(tmp_path))
    sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None))
    try:
        sp.show()
        qapp.processEvents()
        sp._set_mode(MODE_WORLD_TREE, persist=False)
        qapp.processEvents()
        pt = WORLD_CORE_CENTER.toPoint()
        # 只点 4 次不会弹出
        for _ in range(4):
            QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, pt)
            qapp.processEvents()
        assert sp._core_dialog is None and sp._horror_dialog is None
        # 第 5 次快速点击 → 打开独立的「世界树核心」窗口，绝不能打开恐怖片模式
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, pt)
        qapp.processEvents()
        dlg = sp._core_dialog
        assert isinstance(dlg, WorldTreeCoreDialog) and dlg.isVisible()
        assert sp._horror_dialog is None
        # 窗口位于监测面板右侧（屏幕右侧空间不足时 place_beside 会回退，检查位置符合该规则）
        from heartwidget.ui.dialogs.placement import beside_point
        assert dlg.pos() == beside_point(sp, dlg, gap=10, align_top=True)
        dlg.close()
        qapp.processEvents()
        # 间隔太久不累计：旧点击清空后重新计数
        sp._core_click_times = [time.monotonic() - 5.0]
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, pt)
        qapp.processEvents()
        assert sp._core_dialog is None and len(sp._core_click_times) == 1
        for _ in range(4):
            QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, pt)
            qapp.processEvents()
        assert isinstance(sp._core_dialog, WorldTreeCoreDialog) and sp._core_dialog.isVisible()
        assert sp._horror_dialog is None
        sp.close()
        qapp.processEvents()
        assert sp._core_dialog is None

        # 恐怖片模式仍保留在原来的功能入口（fid 34），与圆球连点彻底分离
        sp2 = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None))
        try:
            sp2._open_feature(34)
            qapp.processEvents()
            assert isinstance(sp2._horror_dialog, HorrorModeDialog) and sp2._horror_dialog.isVisible()
            assert sp2._core_dialog is None
        finally:
            sp2.close()
    finally:
        sp.close()
        rt.close()