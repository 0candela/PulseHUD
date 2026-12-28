"""实时 HRV 五项指标归类为单一入口、窗口内顶部切换与独立说明书回归。"""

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


def test_hrv_full_info_manual_contains_all_metrics_and_fits(qapp):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFontMetricsF
    from heartwidget.features import HRV_BUNDLE
    from heartwidget.ui.dialogs.hrv_info_dialog import (
        ALL_MANUAL_TEXT, DISCLAIMER_TEXT, METRIC_GUIDES, PAGE_GUIDES, USAGE_NOTES,
        HrvInfoDialog, disclaimer_rect, intro_rect, metric_rects, page_rects, usage_rect,
    )
    from heartwidget.ui.theme import make_font

    assert HRV_BUNDLE == (7, 8, 9, 10, 11)
    # 一页说明里必须同时包含全部 5 个指标与 4 个页面，不再按切换分别出说明
    for term in ("RMSSD", "pNN50", "SDNN", "LF/HF", "呼吸频率",
                 "实时指标页", "每日看板", "长期趋势", "时段分布",
                 "开关", "近似", "SQLite", "免责声明", "不是医疗器械"):
        assert term in ALL_MANUAL_TEXT
    assert "不构成医疗诊断" in DISCLAIMER_TEXT and "尽快就医" in DISCLAIMER_TEXT
    assert len(METRIC_GUIDES) == 5 and len(PAGE_GUIDES) == 4 and len(USAGE_NOTES) == 2

    dlg = HrvInfoDialog(None)
    assert "完整说明书" in dlg.windowTitle()
    assert dlg.set_spec("ignored") is None  # 固定单页：切换不再改写内容

    # 文字不裁切校验（按实际绘制字号与卡片内边距）
    fm_metric = QFontMetricsF(make_font(8.5, 0, bold=False))
    for i, (title, sub, body) in enumerate(METRIC_GUIDES):
        r = metric_rects()[i]
        if i < 4:
            inner = QRectF(0.0, 0.0, r.width() - 20.0, 1000.0)
            br = fm_metric.boundingRect(inner, int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), body)
            assert br.height() <= r.height() - 42.0, f"{title} 文字被裁切: {br.height():.1f}"
            assert len(sub) >= 8
        else:
            inner = QRectF(0.0, 0.0, r.width() - 20.0, 1000.0)
            br = fm_metric.boundingRect(inner, int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), body)
            assert br.height() <= r.height() - 30.0, f"{title} 文字被裁切: {br.height():.1f}"
        assert len(body) >= 35

    fm_page = QFontMetricsF(make_font(8.1, 0, bold=False))
    for i, (title, body) in enumerate(PAGE_GUIDES):
        r = page_rects()[i]
        br = fm_page.boundingRect(QRectF(0.0, 0.0, r.width() - 20.0, 1000.0),
                                  int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), body)
        assert br.height() <= r.height() - 24.0, f"{title} 页面说明被裁切: {br.height():.1f}"

    fm_intro = QFontMetricsF(make_font(8.9, 0, bold=False))
    ir = intro_rect()
    intro_text = ("HRV（心率变异性）反映逐跳 R-R 间期的变化，用来观察自主神经恢复、压力与放松状态；"
                  "全息展示窗包含实时指标、每日看板、长期趋势和时段分布。")
    br = fm_intro.boundingRect(QRectF(0.0, 0.0, ir.width() - 24.0, 1000.0),
                               int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), intro_text)
    assert br.height() <= ir.height() - 24.0

    # 底部开关/判读说明单行完整显示 + 免责声明卡片完整显示
    fm_note = QFontMetricsF(make_font(8.4, 0, bold=False))
    ur = usage_rect()
    for _title, body in USAGE_NOTES:
        assert fm_note.horizontalAdvance(body) <= ur.width() - 108.0 + 1.0
    fm_disc = QFontMetricsF(make_font(8.3, 0, bold=False))
    dr = disclaimer_rect()
    br = fm_disc.boundingRect(QRectF(0.0, 0.0, dr.width() - 24.0, 1000.0),
                              int(Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap), DISCLAIMER_TEXT)
    assert br.height() <= dr.height() - 28.0, f"免责声明被裁切: {br.height():.1f}"
    dlg.close()


def test_hrv_bundle_showcase_top_tabs_and_separate_book_window(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.features import HRV_BUNDLE, MonitorRuntime
    from heartwidget.ui.dialogs.hrv_info_dialog import HrvInfoDialog, ALL_MANUAL_TEXT
    from heartwidget.ui.dialogs.feature_showcase_dialog import (
        HRV_METRIC_IDS, _BOOK_RECT,
    )
    from heartwidget.ui.spark_window import SparkWindow

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()

        # 简洁模式第一块卡片已是合并后的 HRV 入口
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, sp._tile_rect(0).center().toPoint())
        qapp.processEvents()
        dlg = sp._showcase_dialog
        assert dlg is not None and dlg.isVisible()
        assert dlg.fid == 7 and dlg.page_key == "hrv"
        assert dlg.spec.title == "实时 HRV 计算"

        # 顶部 5 个选项横向排布，位于原指标卡与走势图上方
        tabs = dlg.hrv_tab_rects()
        assert list(tabs) == list(HRV_BUNDLE) == list(HRV_METRIC_IDS)
        assert len(tabs) == 5
        ys = {round(r.y(), 2) for r in tabs.values()}
        assert len(ys) == 1
        assert max(r.right() for r in tabs.values()) <= dlg._content_rect().right() + 0.5
        metric_tops = [r.top() for r in dlg._hrv_metric_rects().values()]
        assert max(r.bottom() for r in tabs.values()) < min(metric_tops)
        # 原有四项指标卡仍保留
        assert len(dlg._hrv_metric_rects()) == 4

        # 点顶部选项切换当前指标
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, tabs[8].center().toPoint())
        qapp.processEvents()
        assert dlg._focus_fid == 8 and dlg.fid == 8
        assert "pNN50" in dlg.windowTitle()

        # 右上角书本按钮：打开包含全部 5 个指标与 4 个页面的完整说明书（固定单页）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _BOOK_RECT.center().toPoint())
        qapp.processEvents()
        info = dlg._info_window
        assert isinstance(info, HrvInfoDialog) and info.isVisible()
        assert info is not dlg
        assert "完整说明书" in info.windowTitle()
        assert all(name in ALL_MANUAL_TEXT for name in ("RMSSD", "pNN50", "SDNN", "LF/HF", "呼吸频率"))
        info_id = id(info)

        # 切换顶部指标/左侧页面：不重新弹窗、不替换说明书、同一个完整说明页保持不变
        spec_calls = []
        orig_set_spec = info.set_spec
        info.set_spec = lambda *a, **k: spec_calls.append(a) or orig_set_spec(*a, **k)
        for fid in (10, 7):
            QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, tabs[fid].center().toPoint())
            qapp.processEvents()
            assert dlg._info_window is info and id(dlg._info_window) == info_id
            assert spec_calls == []
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _BOOK_RECT.center().toPoint())
        qapp.processEvents()
        assert dlg._info_window is info and id(dlg._info_window) == info_id

        # 原有指标卡点选仍然有效，并与顶部选项同步
        tile = dlg._hrv_metric_rects()[9]
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, tile.center().toPoint())
        qapp.processEvents()
        assert dlg._focus_fid == 9 and dlg._info_window is info and spec_calls == []

        # 关闭展示窗同时关闭附带的说明书
        dlg.close()
        qapp.processEvents()
        assert not dlg.isVisible() and not info.isVisible()
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_hrv_showcase_contains_three_board_pages_and_has_master_switch(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.features import LISTED_FEATURES, MonitorRuntime, SIMPLE_FEATURES
    from heartwidget.ui.dialogs.feature_showcase_dialog import (
        _BOOK_RECT, _CLOSE_RECT, PAGE_KEYS, enable_rect, settings_rect,
    )
    from heartwidget.ui.spark_window import SparkWindow

    # 外部 3 张卡片已去掉，只在简洁模式/世界树保留「实时 HRV 计算」单入口
    listed_ids = [f.fid for f in LISTED_FEATURES]
    assert listed_ids == [7, 12, 28, 32, 33, 34, 35, 36, 37, 38]
    assert [f.fid for f in SIMPLE_FEATURES] == [7, 12, 28, 32, 33, 34, 35, 36, 37, 38]
    assert 17 not in listed_ids and 27 not in listed_ids  # 游戏模式已并入任务模式、转场并入任务模式窗口
    for fid in (29, 30, 31):
        assert fid not in listed_ids
    assert PAGE_KEYS == ("hrv", "daily", "trend", "hour")

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        # 展示窗开关：与齿轮/书本/关闭按钮不重叠，默认关闭
        er = enable_rect()
        sr = settings_rect()
        assert not er.intersects(sr) and not er.intersects(_BOOK_RECT) and not er.intersects(_CLOSE_RECT)
        assert er.right() < sr.left()
        assert sr.right() < _BOOK_RECT.left()
        assert rt.features.enabled(7) is False
        assert rt.features.enabled(29) is False and rt.features.enabled(30) is False
        assert rt.features.enabled(31) is False

        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, sp._tile_rect(0).center().toPoint())
        qapp.processEvents()
        dlg = sp._showcase_dialog
        assert dlg is not None and dlg.isVisible() and dlg.fid == 7
        assert dlg._hit_at(er.center()) == "enable"
        assert dlg._hit_at(sr.center()) == "settings"
        assert dlg.is_feature_enabled() is False

        # 点击开关 → 开启并持久化；展示窗内部三页子功能跟随入口开启
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, er.center().toPoint())
        qapp.processEvents()
        assert dlg.is_feature_enabled() is True
        assert rt.features.enabled(7) is True
        for fid in (8, 9, 10, 11, 29, 30, 31):
            assert rt.features.enabled(fid) is True
        # 切到其他左侧页面后仍是同一个模块开关（不会变成关闭）
        for key in ("daily", "trend", "hour", "hrv"):
            QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, dlg._nav_rect(key).center().toPoint())
            qapp.processEvents()
            assert dlg.page_key == key and dlg.is_feature_enabled() is True

        # 再点一次关闭
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, er.center().toPoint())
        qapp.processEvents()
        assert dlg.is_feature_enabled() is False
        assert rt.features.enabled(7) is False and rt.features.enabled(29) is False
        assert rt.features.enabled(30) is False and rt.features.enabled(31) is False
        dlg.close()
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_showcase_gear_opens_settings_and_respects_book_and_close(qapp, tmp_path):
    """展示窗书本左侧齿轮打开设置窗：与说明书互斥，保存并关闭，切标签/关窗一并收起。"""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog, _SAVE_RECT
    from heartwidget.ui.dialogs.feature_showcase_dialog import _BOOK_RECT, settings_rect
    from heartwidget.ui.dialogs.placement import beside_point
    from heartwidget.ui.spark_window import SparkWindow

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, sp._tile_rect(0).center().toPoint())
        qapp.processEvents()
        dlg = sp._showcase_dialog
        assert dlg is not None and dlg.isVisible()
        # 移到屏幕左侧之外，确保右侧有足够空间，验证设置窗落在展示窗右侧
        dlg.move(-500, 80)
        qapp.processEvents()

        # 点齿轮：在展示窗右侧打开当前指标的设置窗（无「· 设置」标题）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd = dlg._settings_window
        assert isinstance(sd, FeatureSettingsDialog) and sd.isVisible()
        assert sd.spec.fid == 7 and sd.windowTitle() == "实时 HRV 计算"
        # 落点遵循统一的右侧定位策略（屏幕放不下时按规则夹紧）
        assert sd.pos() == beside_point(dlg, sd, gap=10, align_top=True)

        # 再点书本：说明书打开，设置窗让位关闭
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _BOOK_RECT.center().toPoint())
        qapp.processEvents()
        info = dlg._info_window
        assert info is not None and info.isVisible()
        assert not sd.isVisible()
        info.close()
        qapp.processEvents()

        # 开着说明书时再点齿轮：说明书关闭，设置窗打开并可「保存并关闭」
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _BOOK_RECT.center().toPoint())
        qapp.processEvents()
        assert dlg._info_window is not None and dlg._info_window.isVisible()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd2 = dlg._settings_window
        assert isinstance(sd2, FeatureSettingsDialog) and sd2.isVisible()
        assert not dlg._info_window.isVisible() if dlg._info_window is not None else True
        QTest.mouseClick(sd2, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert not sd2.isVisible()

        # 切换顶部指标会收起旧设置窗；关闭展示窗也会一并关闭设置窗
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd3 = dlg._settings_window
        assert isinstance(sd3, FeatureSettingsDialog) and sd3.isVisible()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                         dlg.hrv_tab_rects()[9].center().toPoint())
        qapp.processEvents()
        assert not sd3.isVisible()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd4 = dlg._settings_window
        assert isinstance(sd4, FeatureSettingsDialog) and sd4.isVisible()
        assert sd4.spec.fid == 9
        dlg.close()
        qapp.processEvents()
        assert not sd4.isVisible()
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_world_tree_hrv_is_single_node_with_merged_overlay(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.features import MonitorRuntime
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import (
        MODE_WORLD_TREE, NODE_RECTS, WORLD_CATEGORIES_BY_KEY, bundle_subrows_rect,
        overlay_row_rect,
    )
    from heartwidget.ui.dialogs.feature_showcase_dialog import FeatureShowcaseDialog

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        cat = WORLD_CATEGORIES_BY_KEY["hrv"]
        assert cat.fids == (7,)
        sub_area = bundle_subrows_rect(cat)
        assert not sub_area.isEmpty()

        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp._set_mode(MODE_WORLD_TREE)
        sp.show()
        qapp.processEvents()
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, NODE_RECTS["hrv"].center().toPoint())
        qapp.processEvents()
        assert sp._world_category == "hrv"
        # 点主行 → 打开同一个全息展示窗
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, overlay_row_rect(0).center().toPoint())
        qapp.processEvents()
        dlg = sp._showcase_dialog
        assert isinstance(dlg, FeatureShowcaseDialog)
        assert dlg.isVisible() and dlg.fid == 7 and dlg.page_key == "hrv"
        dlg.close()
        qapp.processEvents()

        # 点子功能明细区同样进入统一的展示窗
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, NODE_RECTS["hrv"].center().toPoint())
        qapp.processEvents()
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, sub_area.center().toPoint())
        qapp.processEvents()
        dlg2 = sp._showcase_dialog
        assert dlg2 is not None and dlg2.isVisible() and dlg2.fid == 7
        dlg2.close()
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()