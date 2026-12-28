"""监测面板：简洁/世界树双模式、模式持久化、展示类功能的全息展示窗测试。"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from heartwidget.features.catalog import LISTED_FEATURES, feature_spec
from heartwidget.features.runtime import MonitorRuntime
from heartwidget.features.store import FeatureStore


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _feed(rt: MonitorRuntime, n: int = 60) -> None:
    now = time.time()
    for i in range(n):
        bpm = 86 + int(5 * __import__("math").sin(i / 6.0))
        rr_avg = 60000.0 / bpm
        rt.add_sample(10000.0 + i * 2.0, bpm,
                      (rr_avg * 0.97, rr_avg * 1.03, rr_avg * 0.99, rr_avg * 1.01),
                      wall=now - (n - i) * 2.0)


# ======================================================================
# 模式持久化 / 分类
# ======================================================================
def test_panel_mode_store_roundtrip_and_corrupt_fallback(tmp_path):
    from heartwidget.ui.world_tree import MODE_SIMPLE, MODE_WORLD_TREE, PanelModeStore

    p = tmp_path / "用户数据" / "monitor_panel.json"
    store = PanelModeStore(p)
    assert store.mode == MODE_SIMPLE
    store.set_mode(MODE_WORLD_TREE)
    assert p.exists()
    assert json.loads(p.read_text(encoding="utf-8")) == {"mode": MODE_WORLD_TREE}
    assert PanelModeStore(p).mode == MODE_WORLD_TREE
    store.set_mode("nonsense")
    assert store.mode == MODE_SIMPLE
    p.write_text("{broken", encoding="utf-8")
    assert PanelModeStore(p).mode == MODE_SIMPLE


def test_world_tree_categories_cover_all_listed_features_once(tmp_path):
    from heartwidget.ui.world_tree import (
        NODE_RECTS, OVERLAY_BACK_RECT, WORLD_CATEGORIES, WORLD_CATEGORIES_BY_KEY, node_at,
        overlay_row_at, world_all_fids,
    )
    from PySide6.QtCore import QPointF

    listed = {f.fid for f in LISTED_FEATURES}
    all_fids = world_all_fids()
    assert len(all_fids) == len(set(all_fids))
    assert set(all_fids) == listed
    # 工作 / 游戏合并为「任务模式」后世界树为 6 个分类
    assert len(WORLD_CATEGORIES) == 6
    assert "game" not in WORLD_CATEGORIES_BY_KEY and "game" not in NODE_RECTS
    assert WORLD_CATEGORIES_BY_KEY["work"].title == "任务模式"
    assert set(NODE_RECTS) == set(WORLD_CATEGORIES_BY_KEY)
    # 所有枝头节点都在 520×600 面板内且互不重叠
    rects = list(NODE_RECTS.values())
    for r in rects:
        assert r.left() >= 0 and r.right() <= 520 and r.top() >= 50 and r.bottom() <= 600
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not a.intersects(b)
    # 节点与浮层行命中
    for key, rect in NODE_RECTS.items():
        assert node_at(rect.center()) == key
    assert node_at(QPointF(260.0, 320.0)) == ""
    cat = WORLD_CATEGORIES_BY_KEY["work"]
    first_row = QPointF(OVERLAY_BACK_RECT.x() + 10.0, OVERLAY_BACK_RECT.bottom() + 60.0)
    assert overlay_row_at(first_row, len(cat.fids)) == 0


# ======================================================================
# SparkWindow 双模式交互
# ======================================================================
def test_spark_mode_toggle_persist_and_render(qapp, tmp_path):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_SIMPLE, MODE_WORLD_TREE

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        _feed(rt, 20)
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()
        assert sp._mode == MODE_SIMPLE
        # 切换键位于关闭按钮左侧
        assert sp._mode_rect().right() < sp.width() - 34 + 1
        assert sp._mode_rect().center().x() < sp.width() - 20
        assert not sp.grab().isNull()

        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, sp._mode_rect().center().toPoint())
        qapp.processEvents()
        assert sp._mode == MODE_WORLD_TREE
        mode_file = rt.root / "用户数据" / "monitor_panel.json"
        assert json.loads(mode_file.read_text(encoding="utf-8"))["mode"] == MODE_WORLD_TREE
        assert not sp.grab().isNull()

        # 悬停节点 & 点击节点展开分类浮层
        work_pt = sp._world_renderer  # 仅确认渲染器存在
        assert work_pt is not None
        from heartwidget.ui.world_tree import (
            NODE_RECTS, OVERLAY_BACK_RECT, OVERLAY_RECT, WORLD_CATEGORIES_BY_KEY,
            overlay_row_rect,
        )
        QTest.mouseMove(sp, NODE_RECTS["work"].center().toPoint())
        qapp.processEvents()
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, NODE_RECTS["work"].center().toPoint())
        qapp.processEvents()
        assert sp._world_category == "work"
        assert not sp.grab().isNull()
        # 浮层返回
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, OVERLAY_BACK_RECT.center().toPoint())
        qapp.processEvents()
        assert sp._world_category == ""
        # 再开工作模式分类（已合并为单入口 fid 12），点击行 0 → 打开整合窗口
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, NODE_RECTS["work"].center().toPoint())
        qapp.processEvents()
        assert sp._world_category == "work"
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, overlay_row_rect(0).center().toPoint())
        qapp.processEvents()
        assert sp._world_category == ""
        dlg = sp._mode_center_dialog
        assert dlg is not None and dlg.isVisible() and dlg.windowTitle() == "任务模式"
        assert type(dlg).__name__ == "ModeCenterDialog"
        dlg.close()
        qapp.processEvents()
        # 数据类别只剩 fid 28（本地数据持久化存储）→ 点击行打开设置窗
        # 每日看板 / 长期趋势 / 时段分布已并入 hrv 分类的全息展示窗，不再单独占节点行
        from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog
        assert WORLD_CATEGORIES_BY_KEY["data"].fids == (28,)
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, NODE_RECTS["data"].center().toPoint())
        qapp.processEvents()
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, overlay_row_rect(0).center().toPoint())
        qapp.processEvents()
        assert sp._world_category == ""
        dlg28 = sp._settings_dialog
        assert isinstance(dlg28, FeatureSettingsDialog) and dlg28.isVisible() and dlg28.spec.fid == 28
        dlg28.close()
        qapp.processEvents()

        # Esc 在浮层中先返回，再按关闭面板
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, NODE_RECTS["hrv"].center().toPoint())
        qapp.processEvents()
        assert sp._world_category == "hrv"
        QTest.keyClick(sp, Qt.Key_Escape)
        qapp.processEvents()
        assert sp._world_category == "" and sp.isVisible()
        # 左右方向键切换模式
        QTest.keyClick(sp, Qt.Key_Left)
        qapp.processEvents()
        assert sp._mode == MODE_SIMPLE

        # 重新创建面板时沿用上次保存的模式
        sp._set_mode(MODE_WORLD_TREE)
        sp.close()
        qapp.processEvents()
        sp2 = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        assert sp2._mode == MODE_WORLD_TREE
        sp2._set_mode(MODE_SIMPLE)
        sp2.close()
    finally:
        rt.close()


def test_mode_button_hover_never_blanks_panel_or_toggles(qapp, tmp_path):
    """回归：鼠标悬停在模式切换键上不产生任何效果，面板不能变黑，只有点击才切换。"""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_SIMPLE, MODE_WORLD_TREE

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        _feed(rt, 20)
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()
        pt = sp._mode_rect().center().toPoint()

        for mode in (MODE_SIMPLE, MODE_WORLD_TREE):
            sp._set_mode(mode)
            qapp.processEvents()
            assert sp._hit_key(sp._mode_rect().center()) == ""
            QTest.mouseMove(sp, pt)
            qapp.processEvents()
            assert sp._hover_key == ""
            assert sp._mode == mode
            # 悬停状态下绘制不能抛异常，抓图不是空白黑屏
            img = sp.grab().toImage()
            assert not img.isNull()
            total = 0
            for x in range(60, sp.width() - 60, 24):
                for y in range(100, sp.height() - 80, 24):
                    c = img.pixelColor(x, y)
                    total += c.red() + c.green() + c.blue()
            assert total > 800, f"panel appears blank/black in mode={mode}, brightness={total}"

        # 即使内部悬停键残留为 mode，重绘也必须安全
        sp._hover_key = "mode"
        sp.update()
        qapp.processEvents()
        assert not sp.grab().isNull()
        sp._hover_key = ""

        # 只有点击才切换
        before = sp._mode
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, pt)
        qapp.processEvents()
        assert sp._mode == (MODE_SIMPLE if before == MODE_WORLD_TREE else MODE_WORLD_TREE)
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()


# ======================================================================
# 展示类功能展示窗
# ======================================================================
def test_showcase_routes_pages_and_live_data(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.feature_showcase_dialog import (
        FEATURE_PAGE_MAP, SHOWCASE_FEATURE_IDS, FeatureShowcaseDialog, is_showcase_feature,
    )
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.dialogs.feature_settings_dialog import FeatureSettingsDialog

    assert SHOWCASE_FEATURE_IDS == {7, 8, 9, 10, 11, 29, 30, 31}
    for fid in SHOWCASE_FEATURE_IDS:
        assert is_showcase_feature(fid)
    for fid in (12, 13, 16, 20, 28, 32, 33, 36):
        assert not is_showcase_feature(fid)
    assert FEATURE_PAGE_MAP[7] == "hrv" and FEATURE_PAGE_MAP[29] == "daily"
    assert FEATURE_PAGE_MAP[30] == "trend" and FEATURE_PAGE_MAP[31] == "hour"

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        rt.features.set_enabled(7, True)  # 展示窗总开关默认关闭；此用例验证开启后的实时数据
        _feed(rt, 80)
        today = time.strftime("%Y-%m-%d")
        rt.store.upsert_daily(today, avg_bpm=84.0, avg_rmssd=42.0, avg_sdnn=58.0,
                              high_pct=9.0, focus_seconds=1800.0, sample_count=80)
        for i in range(1, 5):
            day = time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400))
            rt.store.upsert_daily(day, avg_bpm=80.0 + i, avg_rmssd=40.0 + i,
                                  avg_sdnn=55.0, high_pct=8.0 + i, sample_count=50)
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()

        # 点击展示类卡片（fid 7）→ 全息展示窗，而不是设置表单
        sp._open_feature(7)
        qapp.processEvents()
        dlg = sp._showcase_dialog
        assert isinstance(dlg, FeatureShowcaseDialog) and dlg.isVisible()
        assert dlg.fid == 7 and dlg.page_key == "hrv"
        assert not dlg.grab().isNull()
        # HRV 页主指标卡 + 其余 4 张指标卡
        assert len(dlg._hrv_metric_rects()) == 4
        assert dlg._focus_fid not in dlg._hrv_metric_rects()
        assert dlg._snap is not None
        assert len(dlg._recent) >= 10
        assert int(dlg._daily.get("sample_count") or 0) > 0

        # 同窗切换其他展示功能
        for fid, page in ((8, "hrv"), (9, "hrv"), (10, "hrv"), (11, "hrv"),
                          (29, "daily"), (30, "trend"), (31, "hour")):
            sp._open_feature(fid)
            qapp.processEvents()
            assert sp._showcase_dialog is dlg and dlg.fid == fid and dlg.page_key == page
            assert not dlg.grab().isNull()
        # 时段页切换粒度按钮
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, dlg._hour_mode_rect("period").center().toPoint())
        qapp.processEvents()
        assert dlg._hour_period is True
        assert len(dlg._hourly_period) == 4
        assert not dlg.grab().isNull()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, dlg._hour_mode_rect("hour").center().toPoint())
        qapp.processEvents()
        assert dlg._hour_period is False
        assert len(dlg._hourly) == 24

        # 导航到趋势页，切换 7/30 天
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, dlg._nav_rect("trend").center().toPoint())
        qapp.processEvents()
        assert dlg.page_key == "trend"
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, dlg._range_rect("30d").center().toPoint())
        qapp.processEvents()
        assert dlg._trend_days == 30
        assert not dlg.grab().isNull()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, dlg._range_rect("7d").center().toPoint())
        qapp.processEvents()
        assert dlg._trend_days == 7

        # 导航回生命体征并切换主指标卡
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, dlg._nav_rect("hrv").center().toPoint())
        qapp.processEvents()
        assert dlg.page_key == "hrv"
        rects = dlg._hrv_metric_rects()
        other_fid = next(iter(rects))
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, rects[other_fid].center().toPoint())
        qapp.processEvents()
        assert dlg._focus_fid == other_fid

        # Esc 关闭展示窗
        QTest.keyClick(dlg, Qt.Key_Escape)
        qapp.processEvents()
        assert dlg.isVisible() is False
        assert sp._showcase_dialog is None

        # 功能类仍走 FeatureSettingsDialog，并关闭展示窗
        sp._open_feature(29)
        qapp.processEvents()
        assert sp._showcase_dialog is not None
        sp._open_feature(13)
        qapp.processEvents()
        assert sp._showcase_dialog is None
        assert isinstance(sp._settings_dialog, FeatureSettingsDialog)
        assert sp._settings_dialog.spec.fid == 13
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_showcase_without_runtime_renders_all_pages(qapp):
    from heartwidget.ui.dialogs.feature_showcase_dialog import FeatureShowcaseDialog, PAGE_KEYS

    dlg = FeatureShowcaseDialog(None, feature_spec(30), FeatureStore(None), runtime=None)
    dlg.show()
    qapp.processEvents()
    for key in PAGE_KEYS:
        dlg.page_key = key
        dlg._page_t = 1.0
        dlg.update()
        qapp.processEvents()
        assert not dlg.grab().isNull()
    dlg.close()


def test_world_tree_renderer_draws_overlay_without_accent_fill_bug(qapp):
    """回归：分类浮层不能整块被节点强调色填满（应保持深色玻璃底）。"""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from heartwidget.ui.world_tree import OVERLAY_RECT, WORLD_CATEGORIES_BY_KEY, WorldTreeRenderer

    img = QImage(520, 600, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    r = WorldTreeRenderer()
    r.paint_scene(p, 520, 600, time_s=1.0)
    cat = WORLD_CATEGORIES_BY_KEY["work"]
    r.paint_overlay(p, 520, 600, cat, hover_key="", is_enabled=lambda _f: True,
                    value_for=lambda _f: "示例值")
    p.end()
    # 卡片中部（避免文字/边框）应仍然是深色，而不是 salmon/薄荷强调色
    c = img.pixelColor(int(OVERLAY_RECT.center().x()), int(OVERLAY_RECT.y() + 70))
    assert c.blue() < 80, f"overlay card unexpectedly bright: {c.getRgb()}"


def test_world_tree_header_has_style_button_and_hides_panel_title(qapp, monkeypatch):
    """世界树模式左上角不再显示「监测面板」标题，改为「树样式」设置按钮；简洁模式保持原标题。"""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from heartwidget.ui import spark_window as sw
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_SIMPLE, MODE_WORLD_TREE, PanelModeStore

    sp = SparkWindow(None, mode_store=PanelModeStore(None))
    calls: list[str] = []

    def fake_draw_text(p, rect, text, *args, **kwargs):
        calls.append(str(text))

    monkeypatch.setattr(sw, "draw_text", fake_draw_text)
    for mode in (MODE_SIMPLE, MODE_WORLD_TREE):
        calls.clear()
        img = QImage(520, 600, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor(0, 0, 0, 0))
        p = QPainter(img)
        sp._mode = mode
        sp._paint_header(p, 520, 600, world=(mode == MODE_WORLD_TREE))
        p.end()
        if mode == MODE_WORLD_TREE:
            assert "监测面板" not in calls
            assert not any(t.startswith("MONITOR //") for t in calls)
            assert "树样式" in calls
        else:
            assert "监测面板" in calls
            assert any(t.startswith("MONITOR //") for t in calls)
            assert "树样式" not in calls
    sp.close()


def test_world_tree_grow_animation_and_reopen_reuse_cached_static_pixmap(qapp, tmp_path):
    """回归：世界树模式关闭后再拖拽打开不能卡顿——展开动画每帧不能重建静态底图。"""
    from PySide6.QtWidgets import QWidget
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import (
        MODE_WORLD_TREE, PanelModeStore, get_world_tree_renderer,
    )

    rt = MonitorRuntime(root=_root(tmp_path))
    renderer = get_world_tree_renderer()
    old_back = renderer._paint_back_layer
    old_tree = renderer._paint_trunk_layer
    old_base_cache = dict(renderer._base_layer_cache)
    old_style_cache = dict(renderer._style_layer_cache)
    old_static_cache = dict(renderer._static_cache)
    old_glow = dict(renderer._glow_sprites)
    back_calls: list[tuple[int, int]] = []
    tree_calls: list[tuple[int, int]] = []

    def spy_back(p, w, h):
        back_calls.append((w, h))
        return old_back(p, w, h)

    def spy_tree(p, w, h):
        tree_calls.append((w, h))
        return old_tree(p, w, h)

    anchor = QWidget()
    anchor.resize(300, 160)
    anchor.move(240, 120)
    anchor.show()
    qapp.processEvents()
    sp = sp2 = None
    try:
        renderer._base_layer_cache.clear()
        renderer._style_layer_cache.clear()
        renderer._static_cache.clear()
        renderer._paint_back_layer = spy_back
        renderer._paint_trunk_layer = spy_tree
        store = PanelModeStore(None, default=MODE_WORLD_TREE)
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=store)
        sp.show_below(anchor)
        qapp.processEvents()
        for i in range(1, 17):
            sp._on_grow_step(i / 16)
            qapp.processEvents()
        sp._on_grow_done()
        qapp.processEvents()
        # 整段展开动画（高度 10→600 逐帧变化）只允许绘制一次完整背景层 + 一次完整树体层
        assert back_calls == [(520, 600)], f"grow animation repainted static back: {back_calls}"
        assert tree_calls == [(520, 600)], f"grow animation repainted static tree: {tree_calls}"
        assert len(renderer._base_layer_cache) == 1
        assert any(k[0] == 520 and k[1] == 600 and k[3] == "silver"
                   for k in renderer._style_layer_cache)
        assert not sp.grab().isNull()

        # 关闭面板后再次从左→右滑动打开（新窗口实例，渲染器单例缓存复用）
        sp.close()
        qapp.processEvents()
        sp2 = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=store)
        assert sp2._mode == MODE_WORLD_TREE
        sp2.show_below(anchor)
        qapp.processEvents()
        for i in range(1, 17):
            sp2._on_grow_step(i / 16)
            qapp.processEvents()
        sp2._on_grow_done()
        qapp.processEvents()
        assert back_calls == [(520, 600)], f"reopen repainted static back: {back_calls}"
        assert tree_calls == [(520, 600)], f"reopen repainted static tree: {tree_calls}"
        assert not sp2.grab().isNull()
    finally:
        renderer._paint_back_layer = old_back
        renderer._paint_trunk_layer = old_tree
        renderer._base_layer_cache.clear()
        renderer._base_layer_cache.update(old_base_cache)
        renderer._style_layer_cache.clear()
        renderer._style_layer_cache.update(old_style_cache)
        renderer._static_cache.clear()
        renderer._static_cache.update(old_static_cache)
        renderer._glow_sprites.clear()
        renderer._glow_sprites.update(old_glow)
        for w in (sp, sp2):
            if w is not None:
                w.close()
        anchor.close()
        rt.close()


def test_simple_mode_puts_implemented_features_before_placeholders(qapp, tmp_path):
    """简洁模式：所有 12 项功能均已实装，卡片按目录顺序展示。"""
    from heartwidget.features.catalog import SIMPLE_FEATURES
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import PanelModeStore

    assert len(SIMPLE_FEATURES) == len(LISTED_FEATURES)
    assert {f.fid for f in SIMPLE_FEATURES} == {f.fid for f in LISTED_FEATURES}
    impl = [f for f in SIMPLE_FEATURES if f.status != "暂未实现"]
    placeholders = [f for f in SIMPLE_FEATURES if f.status == "暂未实现"]
    assert not placeholders  # 反击（35）实装后不再有占位功能
    assert SIMPLE_FEATURES == tuple(impl)
    assert SIMPLE_FEATURES == LISTED_FEATURES
    # 同组内保持原有目录顺序，不破坏已有分类/编号
    assert [f.fid for f in impl] == [f.fid for f in LISTED_FEATURES if f.status != "暂未实现"]
    # 原 LISTED_FEATURES 与世界树分类保持兼容
    assert LISTED_FEATURES[-1].fid == 38
    from heartwidget.ui.world_tree import WORLD_CATEGORIES

    tree_fids = [fid for c in WORLD_CATEGORIES for fid in c.fids]
    assert sorted(tree_fids) == sorted(f.fid for f in LISTED_FEATURES)

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None))
        sp.show()
        qapp.processEvents()
        last = len(SIMPLE_FEATURES) - 1
        sp._scroll_y = sp._max_scroll()
        qapp.processEvents()
        assert sp._tile_at(sp._tile_rect(last).center()) == last
        assert sp._tile_at(sp._tile_rect(last - 1).center()) == last - 1
        # 第一块仍然是有内容的 fid 7，最后一块是教主降世 38
        assert SIMPLE_FEATURES[0].fid == 7
        assert SIMPLE_FEATURES[last].fid == 38
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()