"""工作模式 / 游戏模式合并后的入口、布局与整合窗口交互测试。"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from heartwidget.features import (
    FEATURES_BY_ID, LISTED_FEATURES, SIMPLE_FEATURES, FeatureStore,
    MonitorRuntime, bundle_members,
)
from heartwidget.features.runtime import MODE_GAME, MODE_NORMAL, MODE_WORK
from heartwidget.ui.world_tree import WORLD_CATEGORIES_BY_KEY


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


def test_bundle_catalog_and_panel_entries_are_single_merge():
    # 简洁模式列表只保留整合入口：实时 HRV 五项、任务模式（原工作 + 游戏 + 转场）各归为一个入口；
    # 每日看板 / 长期趋势 / 时段分布已并入「实时 HRV 计算」展示窗的左侧页面，不再单独占卡片
    listed_ids = [f.fid for f in LISTED_FEATURES]
    assert 7 in listed_ids and 12 in listed_ids and 17 not in listed_ids
    for internal in (8, 9, 10, 11, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 29, 30, 31):
        assert internal not in listed_ids
    assert {f.fid for f in SIMPLE_FEATURES} == set(listed_ids)
    assert SIMPLE_FEATURES[-1].fid == 38  # 反击已实装，全部功能按目录顺序展示
    # 世界树：工作 / 游戏已合并为「任务模式」单枝头，不再有单独的 game 分类
    assert WORLD_CATEGORIES_BY_KEY["hrv"].fids == (7,)
    assert WORLD_CATEGORIES_BY_KEY["work"].fids == (12,)
    assert "game" not in WORLD_CATEGORIES_BY_KEY
    assert WORLD_CATEGORIES_BY_KEY["data"].fids == (28,)
    # 27 转场已并入「任务模式」，不再单独占列表卡片与「智能与动效」枝头
    assert 27 not in listed_ids
    assert WORLD_CATEGORIES_BY_KEY["smart"].fids == (36,)
    assert bundle_members(7) == (7, 8, 9, 10, 11)
    assert bundle_members(12) == (12, 13, 14, 15, 16, 18, 19, 20, 21, 22)
    assert bundle_members(17) == ()


def test_bundle_layout_geometry_and_contents():
    from heartwidget.ui.dialogs.feature_bundle_dialog import (
        FH, bundle_layout, card_for, param_widgets,
    )

    work = bundle_layout(12)
    assert [c.fid for c in work] == [12, 13, 14, 15, 16]
    assert [c.title for c in work] == [
        "一键切换", "实时专注度评分", "有效专注时长统计", "分心状态智能提醒", "每日专注报表",
    ]
    assert card_for(12, 14).params and [p.key for p in card_for(12, 14).params] == [
        "min_hold_s", "good_score",
    ]
    assert [p.key for p in card_for(12, 15).params] == [
        "distract_score", "hold_s", "cooldown_min",
    ]
    assert card_for(12, 12).action == "toggle_work"
    assert card_for(12, 16).action == "daily_report"
    assert card_for(12, 16).full_width and card_for(12, 16).button_rect is not None

    game = bundle_layout(17)
    assert [c.fid for c in game] == [17, 18, 19, 20, 21, 22]
    assert [c.title for c in game] == [
        "一键切换", "高对比度大数字看板", "单局心率全量统计",
        "单局结束判定与报告", "当日身体状态判定", "高光时刻自动标记",
    ]
    assert [p.key for p in card_for(17, 18).params] == ["size"]
    assert [p.key for p in card_for(17, 21).params] == ["baseline_days", "min_days"]
    assert [p.key for p in card_for(17, 22).params] == ["delta_bpm", "gap_min"]
    assert card_for(17, 17).action == "toggle_game"
    assert card_for(17, 19).action == "game_session"

    # 所有卡片都在窗口内、互不重叠；参数控件落在卡片内部
    for layout in (work, game):
        for i, c in enumerate(layout):
            assert c.rect.left() >= 20 and c.rect.right() <= 600
            assert c.rect.top() >= 180 and c.rect.bottom() <= FH - 80
            if c.button_rect is not None:
                assert c.rect.contains(c.button_rect)
            for j in range(len(c.params)):
                row, minus_r, value_r, plus_r = param_widgets(c.rect, j)
                assert c.rect.contains(row) and row.contains(minus_r) and row.contains(plus_r)
                assert value_r.width() > 20
            for other in layout[i + 1:]:
                assert not c.rect.intersects(other.rect)


def test_work_bundle_dialog_params_save_info_and_actions(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.feature_bundle_dialog import (
        _BOOK_RECT, _SAVE_RECT, _SETTINGS_RECT, SAVE_LABEL, FeatureBundleDialog,
        card_for, param_widgets,
    )

    rt = MonitorRuntime(root=_root(tmp_path))
    saved: list[int] = []
    try:
        rt.set_mode(MODE_WORK)
        store = rt.features
        dlg = FeatureBundleDialog(None, FEATURES_BY_ID[12], store, runtime=rt,
                                  on_saved=lambda fid: saved.append(fid))
        dlg.show()
        qapp.processEvents()
        assert not dlg.grab().isNull()
        # 12 已改名「任务模式」（正式入口走 ModeCenterDialog，这里验证遗留整合窗本身仍可用）
        assert dlg.windowTitle() == "任务模式"
        assert SAVE_LABEL == "保存并关闭"
        assert dlg._hit_at(_SETTINGS_RECT.center()) == "settings"
        assert dlg._hit_at(_BOOK_RECT.center()) == "book"
        assert _SETTINGS_RECT.right() < _BOOK_RECT.left()
        assert dlg._action_label("toggle_work") == "退出工作模式"
        assert "工作中" == dlg._hero_status_text()

        # 有效专注时长：连续保持时长 +10 秒后保存；保存回调收到入口 fid 12
        card14 = card_for(12, 14)
        _row, _minus_r, _value_r, plus_r = param_widgets(card14.rect, 0)
        assert card14.rect.contains(plus_r)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, plus_r.center().toPoint())
        qapp.processEvents()
        assert dlg._params[(14, "min_hold_s")] == 70
        assert "保存" in dlg._status_msg
        assert store.param(14, "min_hold_s") == 60  # 保存前不落盘
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.param(14, "min_hold_s") == 70
        assert saved == [12]
        assert "已保存" in dlg._status_msg
        # 「保存并关闭」：保存完成后窗口关闭
        assert dlg.isVisible() is False
        dlg.show()
        qapp.processEvents()

        # 分心提醒三参数：distract_score 40 → 45；cooldown_min 5 → 6
        card15 = card_for(12, 15)
        for idx in (0, 2):
            _row, _minus_r, _value_r, plus_r = param_widgets(card15.rect, idx)
            QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, plus_r.center().toPoint())
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.param(15, "distract_score") == 45
        assert store.param(15, "cooldown_min") == 6
        assert dlg.isVisible() is False
        dlg.show()
        qapp.processEvents()

        # 模式切换按钮即时退出/进入
        btn = card_for(12, 12).button_rect
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, btn.center().toPoint())
        qapp.processEvents()
        assert rt.mode == MODE_NORMAL
        assert "已退出工作模式" in dlg._status_msg
        assert dlg._action_label("toggle_work") == "进入工作模式"
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, btn.center().toPoint())
        qapp.processEvents()
        assert rt.mode == MODE_WORK
        assert "已进入工作模式" in dlg._status_msg

        # 生成今日报表按钮
        rep_btn = card_for(12, 16).button_rect
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, rep_btn.center().toPoint())
        qapp.processEvents()
        assert "报表已生成" in dlg._status_msg

        # 书本按钮打开独立说明窗（不堆在设置窗本体里）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _BOOK_RECT.center().toPoint())
        qapp.processEvents()
        info = dlg._info_window
        assert info is not None and info.isVisible()
        assert FEATURES_BY_ID[12].what in info.spec.what
        info.close()
        dlg.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_game_bundle_dialog_session_params_and_actions(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.feature_bundle_dialog import (
        _SAVE_RECT, FeatureBundleDialog, card_for, param_widgets,
    )

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        store = rt.features
        dlg = FeatureBundleDialog(None, FEATURES_BY_ID[17], store, runtime=rt)
        dlg.show()
        qapp.processEvents()
        assert not dlg.grab().isNull()
        assert dlg.windowTitle() == "游戏模式"
        assert dlg._action_label("toggle_game") == "进入游戏模式"
        assert dlg._action_label("game_session") == "开始本局"

        # 看板字号：large → xl（+），再 - 回到 large
        _row, _m, _v, plus_r = param_widgets(card_for(17, 18).rect, 0)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, plus_r.center().toPoint())
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.param(18, "size") == "xl"
        assert dlg.isVisible() is False
        dlg.show()
        qapp.processEvents()

        # 身体状态两参数：baseline_days 14 → 15，min_days 3 → 4
        body = card_for(17, 21)
        for idx in (0, 1):
            _row, _m, _v, plus_r = param_widgets(body.rect, idx)
            QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, plus_r.center().toPoint())
        # 高光两参数：delta_bpm 40 → 45，gap_min 5 → 6
        hl = card_for(17, 22)
        for idx in (0, 1):
            _row, _m, _v, plus_r = param_widgets(hl.rect, idx)
            QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, plus_r.center().toPoint())
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert store.param(21, "baseline_days") == 15
        assert store.param(21, "min_days") == 4
        assert store.param(22, "delta_bpm") == 45
        assert store.param(22, "gap_min") == 6
        assert dlg.isVisible() is False
        dlg.show()
        qapp.processEvents()

        # 进入游戏模式
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                         card_for(17, 17).button_rect.center().toPoint())
        qapp.processEvents()
        assert rt.mode == MODE_GAME
        assert dlg._hero_status_text() == "游戏中"
        assert dlg._action_label("toggle_game") == "退出游戏模式"

        # 开始本局 → 采集样本 → 结束本局
        rt.add_sample(1000.0, 88, (), wall=time.time())
        sess_btn = card_for(17, 19).button_rect
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, sess_btn.center().toPoint())
        qapp.processEvents()
        assert rt.session_active is True
        assert dlg._action_label("game_session") == "结束本局"
        rt.add_sample(1001.0, 96, (), wall=time.time() + 1)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, sess_btn.center().toPoint())
        qapp.processEvents()
        assert rt.session_active is False
        assert "本局结束" in dlg._status_msg
        assert dlg._action_label("game_session") == "开始本局"
        dlg.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_world_tree_bundle_overlay_and_simple_grid_open_merged_dialog(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import (
        MODE_SIMPLE, MODE_WORLD_TREE, NODE_RECTS, WORLD_CATEGORIES_BY_KEY,
        bundle_subrows_rect, overlay_row_rect,
    )

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()
        # 简洁模式：「任务模式」卡片 → 任务模式窗口（单实例）
        idx_work = [f.fid for f in SIMPLE_FEATURES].index(12)
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier,
                         sp._tile_rect(idx_work).center().toPoint())
        qapp.processEvents()
        dlg = sp._mode_center_dialog
        assert dlg is not None and dlg.isVisible() and dlg.windowTitle() == "任务模式"
        assert sp._settings_dialog is None
        assert type(dlg).__name__ == "ModeCenterDialog"
        dlg.close()
        sp._set_mode(MODE_WORLD_TREE)
        qapp.processEvents()

        # 世界树「任务模式」枝头（原工作 / 游戏合并为一枝）：浮层为单入口行 + 下方明细区
        assert "game" not in NODE_RECTS and "game" not in WORLD_CATEGORIES_BY_KEY
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, NODE_RECTS["work"].center().toPoint())
        qapp.processEvents()
        assert sp._world_category == "work"
        cat = WORLD_CATEGORIES_BY_KEY["work"]
        assert len(cat.fids) == 1 and cat.title == "任务模式"
        assert not sp.grab().isNull()
        detail_pt = bundle_subrows_rect(cat).center().toPoint()
        assert not overlay_row_rect(0).contains(detail_pt)
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, detail_pt)
        qapp.processEvents()
        assert sp._world_category == ""
        dlg2 = sp._mode_center_dialog
        assert dlg2 is not None and dlg2.isVisible() and dlg2.windowTitle() == "任务模式"
        dlg2.close()
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()


def test_work_and_game_cards_follow_runtime_mode_not_saved_flag(qapp, tmp_path):
    """工作模式/游戏模式整组卡片只在真正进入对应模式时点亮；旧配置显式 enabled 不应常亮。"""
    from heartwidget.features import MonitorRuntime, SIMPLE_FEATURES
    from heartwidget.ui.spark_window import SparkWindow

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        store = rt.features
        # 模拟旧配置：store 里显式保存了 12/13/17 为启用
        for fid in (12, 13, 17, 18):
            store.set_enabled(fid, True)
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()
        assert rt.mode == MODE_NORMAL
        assert sp._feature_enabled(12) is False
        assert sp._feature_enabled(13) is False
        assert sp._feature_enabled(17) is False
        assert sp._feature_enabled(18) is False
        idx_work = [f.fid for f in SIMPLE_FEATURES].index(12)
        assert not sp.grab().isNull()

        # 进入工作模式：任务模式卡（12）与工作子卡点亮，游戏子卡仍暗
        rt.set_mode(MODE_WORK)
        assert sp._feature_enabled(12) is True
        assert sp._feature_enabled(13) is True
        assert sp._feature_enabled(17) is False
        assert sp._feature_enabled(18) is False
        sp.update()
        qapp.processEvents()
        assert not sp.grab().isNull()

        # 切到游戏模式：任务模式卡（12）仍亮，工作子卡恢复暗色，游戏子卡点亮
        rt.set_mode(MODE_GAME)
        assert sp._feature_enabled(12) is True
        assert sp._feature_enabled(13) is False
        assert sp._feature_enabled(17) is True
        assert sp._feature_enabled(18) is True
        sp.update()
        qapp.processEvents()
        assert not sp.grab().isNull()

        # 退出模式后全部恢复暗色（store 里仍保留旧 enabled=True）
        rt.set_mode(MODE_NORMAL)
        assert sp._feature_enabled(12) is False
        assert sp._feature_enabled(17) is False
        assert store.enabled(12) is True  # 视觉亮灭不依赖旧开关
        assert sp._tile_at(sp._tile_rect(idx_work).center()) == idx_work
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()