"""任务模式（原工作模式 12 / 游戏模式 17 / 3D 转场 27 合并）测试。"""

from __future__ import annotations

import datetime
import time
from pathlib import Path

import pytest

from heartwidget.features import FEATURES_BY_ID, LISTED_FEATURES, MonitorRuntime
from heartwidget.features.catalog import feature_spec
from heartwidget.features.runtime import MODE_GAME, MODE_NORMAL, MODE_WORK


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _make_dialog(rt, **kw):
    from heartwidget.ui.dialogs.mode_center_dialog import ModeCenterDialog

    return ModeCenterDialog(None, store=rt.features, runtime=rt, **kw)


def test_task_mode_catalog_and_transition_params():
    from heartwidget.ui.dialogs.mode_center_dialog import TRANSITION_STYLES
    from heartwidget.ui.world_tree import WORLD_CATEGORIES_BY_KEY

    assert [f.fid for f in LISTED_FEATURES] == [7, 12, 28, 32, 33, 34, 35, 36, 37, 38]
    assert WORLD_CATEGORIES_BY_KEY["smart"].fids == (36,)
    # 工作 / 游戏合并为「任务模式」，世界树不再有单独的 game 枝头
    assert "game" not in WORLD_CATEGORIES_BY_KEY
    work = WORLD_CATEGORIES_BY_KEY["work"]
    assert work.title == "任务模式" and work.fids == (12,)
    assert FEATURES_BY_ID[12].title == "任务模式" and FEATURES_BY_ID[12].listed is True
    assert "三态切换条" in FEATURES_BY_ID[12].how
    assert FEATURES_BY_ID[17].listed is False and "任务模式" in FEATURES_BY_ID[17].how
    assert "任务模式" in FEATURES_BY_ID[27].how
    s27 = feature_spec(27)
    assert s27.listed is False
    assert [p.key for p in s27.params] == ["style", "duration_ms", "enabled"]
    style = next(p for p in s27.params if p.key == "style")
    assert style.kind == "choice" and style.default == "pulse"
    assert [k for k, _ in style.options] == ["pulse", "assemble", "glitch"]
    assert [k for k, _ in TRANSITION_STYLES] == ["pulse", "assemble", "glitch"]
    dur = next(p for p in s27.params if p.key == "duration_ms")
    assert dur.default == 320 and (dur.minimum, dur.maximum) == (120, 900)
    enabled = next(p for p in s27.params if p.key == "enabled")
    assert enabled.kind == "bool" and enabled.default is True


def test_task_mode_layout_geometry(qapp):
    from heartwidget.ui.dialogs import mode_center_dialog as mcd
    from heartwidget.ui.dialogs.mode_center_dialog import (
        MH, MW, _BOOK_RECT, _FOOTER_CLOSE_RECT, _HERO_RECT, _SAVE_RECT, _SETTINGS_RECT,
        _STAGE_INNER, _STAGE_RECT, _TOP_CLOSE_RECT, legend_rect, seg_rect, stat_panel_rect,
        task_param_widgets, transition_styles,
    )
    from heartwidget.ui.dialogs.mode_center_dialog import ModeCenterDialog
    from heartwidget.features.store import FeatureStore

    # 旧的两个页签 / tab_rect 已移除
    assert not hasattr(mcd, "tab_rect") and not hasattr(mcd, "_TAB_RECTS")

    segs = [seg_rect(i) for i in range(3)]
    for a, b in zip(segs, segs[1:]):
        assert a.right() < b.left()
    assert all(_HERO_RECT.contains(s) for s in segs)
    assert _HERO_RECT.contains(_STAGE_RECT) and _STAGE_RECT.contains(_STAGE_INNER)
    assert not _STAGE_RECT.intersects(segs[0])
    assert _SETTINGS_RECT.right() < _BOOK_RECT.left() < _TOP_CLOSE_RECT.left()
    assert not _SAVE_RECT.intersects(_FOOTER_CLOSE_RECT)
    assert _SAVE_RECT.bottom() <= MH - 8 and _FOOTER_CLOSE_RECT.bottom() <= MH - 8
    assert len(transition_styles()) == 3

    # 三块统计面板：同在 Hero 下方，等宽、不重叠
    panels = [stat_panel_rect(i) for i in range(3)]
    for a, b in zip(panels, panels[1:]):
        assert a.right() < b.left()
        assert abs(a.width() - b.width()) < 1e-6
    for r in panels:
        assert r.top() > _HERO_RECT.bottom() and r.left() >= 20 and r.right() <= MW - 20

    dlg = ModeCenterDialog(None, store=FeatureStore(None), runtime=None, initial_fid=12)
    cards = dlg._cards
    assert [c.fid for c in cards] == [14, 15, 16, 18, 19, 20, 21, 22]
    assert [c.column for c in cards] == [0, 0, 0, 1, 1, 1, 2, 2]
    # 没有一键切换卡：仅保留动作卡与参数卡
    assert {c.action for c in cards if c.action} == {"daily_report", "game_session"}
    for i, card in enumerate(cards):
        assert card.rect.top() > panels[0].bottom()
        assert card.rect.left() >= 20 and card.rect.right() <= MW - 20
        assert card.rect.bottom() <= MH - 60
        if card.button_rect is not None:
            assert card.rect.contains(card.button_rect)
        for j in range(len(card.params)):
            row, minus_r, value_r, plus_r = task_param_widgets(card.rect, j)
            assert card.rect.contains(row) and row.contains(minus_r)
            assert row.contains(plus_r) and value_r.width() > 20
        for other in cards[i + 1:]:
            assert not card.rect.intersects(other.rect)
    lg = legend_rect()
    assert lg.bottom() <= MH - 60 and lg.left() >= 20 and lg.right() <= MW - 20
    assert all(not lg.intersects(c.rect) for c in cards)

    # 无运行时也能渲染（统计面板显示占位）
    assert not dlg.grab().isNull()
    ov = dlg.overview()
    assert len(ov["trend7"]) == 7 and ov["focus_pts"] == [] and ov["bpm_pts"] == []
    dlg.close()


def test_task_mode_seg_switch_params_and_save(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.mode_center_dialog import _SAVE_RECT, seg_rect, task_param_widgets

    rt = MonitorRuntime(root=_root(tmp_path))
    saved: list[int] = []
    try:
        clock = [1000.0]
        dlg = _make_dialog(rt, initial_fid=12, on_saved=lambda fid: saved.append(fid))
        dlg._clock = lambda: clock[0]
        dlg.show()
        qapp.processEvents()
        assert not dlg.grab().isNull()
        assert dlg.windowTitle() == "任务模式" and dlg.current_mode() == MODE_NORMAL
        # 打开时的既有模式只静态展示，不播转场
        assert rt.mode == MODE_NORMAL and dlg.current_transition() is None

        # 点「工作」段：切到工作模式并播放默认转场（缩放脉冲 320ms）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, seg_rect(1).center().toPoint())
        qapp.processEvents()
        assert rt.mode == MODE_WORK and dlg.current_mode() == MODE_WORK
        tr = dlg.current_transition()
        assert tr is not None and tr["from"] == MODE_NORMAL and tr["to"] == MODE_WORK
        assert tr["style"] == "pulse" and tr["duration"] == pytest.approx(0.32)
        assert "已切换到工作模式" in dlg._status_msg
        clock[0] += 0.16
        dlg._tick_transition()
        assert dlg.current_transition()["progress"] == pytest.approx(0.5, abs=1e-3)
        assert not dlg.grab().isNull()
        clock[0] += 0.5
        dlg._tick_transition()
        assert dlg.current_transition() is None
        # 再点当前模式不重复切换、不播转场
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, seg_rect(1).center().toPoint())
        qapp.processEvents()
        assert rt.mode == MODE_WORK and dlg.current_transition() is None

        # 三种演法都能切换并在中间帧绘制
        for style, target, idx in (("assemble", MODE_GAME, 2), ("glitch", MODE_NORMAL, 0),
                                   ("pulse", MODE_WORK, 1)):
            rt.features.set_param(27, "style", style)
            rt.features.set_param(27, "duration_ms", 400)
            clock[0] += 10.0
            QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, seg_rect(idx).center().toPoint())
            qapp.processEvents()
            assert rt.mode == target
            tr = dlg.current_transition()
            assert tr is not None and tr["style"] == style and tr["duration"] == pytest.approx(0.4)
            clock[0] += 0.2
            dlg._tick_transition()
            assert not dlg.grab().isNull()
            clock[0] += 0.4
            dlg._tick_transition()
            assert dlg.current_transition() is None

        # 关掉转场开关：切模式不再播转场
        rt.features.set_param(27, "enabled", False)
        clock[0] += 10.0
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, seg_rect(0).center().toPoint())
        qapp.processEvents()
        assert rt.mode == MODE_NORMAL and dlg.current_transition() is None
        rt.features.set_param(27, "enabled", True)

        # 8 张设置卡在同一页：有效专注时长「连续保持时长」+10 秒（保存前不落盘）
        card14 = next(c for c in dlg._cards if c.fid == 14)
        _row, _minus_r, _value_r, plus_r = task_param_widgets(card14.rect, 0)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, plus_r.center().toPoint())
        qapp.processEvents()
        assert dlg._params[(14, "min_hold_s")] == 70
        assert rt.features.param(14, "min_hold_s") == 60
        # 同页另一列的看板字号 +1 档（large → xl）
        card18 = next(c for c in dlg._cards if c.fid == 18)
        _row, _m, _v, plus_r = task_param_widgets(card18.rect, 0)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, plus_r.center().toPoint())
        qapp.processEvents()
        assert dlg._params[(18, "size")] == "xl"
        # 保存并关闭：全部修改一起落盘，窗口关闭
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SAVE_RECT.center().toPoint())
        qapp.processEvents()
        assert rt.features.param(14, "min_hold_s") == 70
        assert rt.features.param(18, "size") == "xl"
        assert saved == [12]
        assert dlg.isVisible() is False
    finally:
        rt.close()


def test_task_mode_statistics_overview_and_series(qapp, tmp_path, monkeypatch):
    """统计面板数据源：近 120s 专注曲线 / 近 180s 心率曲线 / 近 7 天趋势 / 身体状态判定。"""
    from heartwidget.features.runtime import _day_of
    import heartwidget.ui.dialogs.mode_center_dialog as mode_dialog_mod
    from heartwidget.ui.dialogs.mode_center_dialog import ModeCenterDialog

    clock = [1000.0]

    class _FakeTime:
        def __getattr__(self, name):
            return getattr(time, name)

        def time(self):
            return clock[0]

    monkeypatch.setattr(mode_dialog_mod, "time", _FakeTime())
    rt = MonitorRuntime(root=_root(tmp_path), clock=lambda: clock[0])
    try:
        today = _day_of(1000.0)
        base = datetime.date.fromisoformat(today)
        for back, avg in ((3, 69.0), (2, 71.0), (1, 70.0)):
            day = (base - datetime.timedelta(days=back)).isoformat()
            rt.store.upsert_daily(day, avg_bpm=avg, sample_count=300)

        rt.set_mode(MODE_WORK)
        for i in range(60):
            clock[0] = 1000.0 + i
            bpm = 72 + (i % 3)
            rt.add_sample(float(i + 1), bpm, (), wall=clock[0])
        clock[0] = 1060.0

        # 存储层序列接口
        rows = rt.store.series_since(today, 1000.0, 1060.0)
        assert len(rows) == 60 and rows[0][0] <= rows[-1][0]
        assert any(r[2] is not None for r in rows)
        assert rt.focus_series(120.0) and rt.bpm_series(180.0)
        assert len(rt.bpm_series(30.0)) <= len(rt.bpm_series(180.0))

        dlg = ModeCenterDialog(None, store=rt.features, runtime=rt, initial_fid=12)
        dlg._clock = lambda: clock[0]
        dlg.show()
        qapp.processEvents()
        ov = dlg.overview()
        assert ov["mode"] == MODE_WORK and ov["connected"] is True
        assert len(ov["bpm_pts"]) == 60 and ov["bpm_pts"][-1][1] == 74
        assert ov["focus_pts"] and ov["focus"] is not None
        assert len(ov["trend7"]) == 7 and sum(1 for d in ov["trend7"] if d["avg"]) >= 4
        assert ov["trend7"][-1]["today"] is True and ov["trend7"][-1]["avg"] is not None
        assert ov["trend7"][3]["avg"] == pytest.approx(69.0)
        assert ov["trend7"][2]["avg"] is None  # 4 天前没数据
        body = ov["body"]
        assert body["days"] >= 3 and body["label"] in ("轻松", "正常", "偏紧张", "需休息")
        assert body["today_avg"] > 0 and body["avg_bpm"] > 0
        assert not dlg.grab().isNull()

        # 切到普通模式后模式跟随运行时
        rt.set_mode(MODE_NORMAL)
        dlg._refresh_live()
        dlg._tick_transition(now=2000.0)
        assert dlg.overview()["mode"] == MODE_NORMAL
        dlg.close()
    finally:
        rt.close()


def test_task_mode_actions_and_aux_windows(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.mode_center_dialog import _BOOK_RECT, _SETTINGS_RECT, seg_rect

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        clock = [1000.0]
        dlg = _make_dialog(rt, initial_fid=12)
        dlg._clock = lambda: clock[0]
        dlg.show()
        qapp.processEvents()
        assert dlg._hit_at(_SETTINGS_RECT.center()) == "settings"
        assert dlg._hit_at(_BOOK_RECT.center()) == "book"
        assert dlg._hit_at(seg_rect(2).center()) == "seg:game"

        # 生成今日报表
        card16 = next(c for c in dlg._cards if c.fid == 16)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, card16.button_rect.center().toPoint())
        qapp.processEvents()
        assert "报表已生成" in dlg._status_msg

        # 开始 / 结束本局（开局会把模式切到游戏）
        card19 = next(c for c in dlg._cards if c.fid == 19)
        assert dlg._action_label("game_session") == "开始本局"
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, card19.button_rect.center().toPoint())
        qapp.processEvents()
        assert rt.session_active is True and rt.mode == MODE_GAME
        assert dlg.current_mode() == MODE_GAME and dlg.current_transition() is not None
        assert dlg._action_label("game_session") == "结束本局"
        clock[0] += 5.0
        dlg._tick_transition()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, card19.button_rect.center().toPoint())
        qapp.processEvents()
        assert rt.session_active is False and "本局结束" in dlg._status_msg

        # 齿轮 → 打开功能 27 的独立设置窗（样式/时长/开关；无动作按钮）
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _SETTINGS_RECT.center().toPoint())
        qapp.processEvents()
        assert dlg._aux.settings_open
        sd = dlg._aux.settings_window
        assert sd.spec.fid == 27 and sd._show_action is False
        assert [p.key for p in sd.spec.params] == ["style", "duration_ms", "enabled"]
        sd.close()
        qapp.processEvents()
        assert not dlg._aux.settings_open

        # 书本 → 固定打开任务模式入口（12）的说明窗，切换模式不关闭
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _BOOK_RECT.center().toPoint())
        qapp.processEvents()
        assert dlg._aux.info_open and dlg._aux.info_window.spec.fid == 12
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, seg_rect(1).center().toPoint())
        qapp.processEvents()
        assert dlg._aux.info_open and dlg._aux.info_window.spec.fid == 12

        # 关闭窗口时辅助窗一并关闭
        dlg.close()
        qapp.processEvents()
        assert not dlg._aux.settings_open and not dlg._aux.info_open
    finally:
        rt.close()


def test_task_mode_external_mode_change_plays_transition(qapp, tmp_path):
    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        dlg = _make_dialog(rt, initial_fid=12)
        dlg._clock = lambda: 900.0
        dlg.show()
        qapp.processEvents()
        rt.set_mode(MODE_GAME)
        dlg._refresh_live()
        tr = dlg.current_transition()
        assert tr is not None and tr["from"] == MODE_NORMAL and tr["to"] == MODE_GAME
        assert dlg.current_mode() == MODE_GAME
        dlg._tick_transition(now=905.0)
        assert dlg.current_transition() is None
        dlg.close()
    finally:
        rt.close()


def test_spark_window_routes_work_game_transition_to_task_mode(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.features import SIMPLE_FEATURES
    from heartwidget.ui.spark_window import SparkWindow

    rt = MonitorRuntime(root=_root(tmp_path))
    try:
        sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples)
        sp.show()
        qapp.processEvents()

        # 12 → 打开任务模式窗口（单实例）
        sp._open_feature(12)
        qapp.processEvents()
        mc = sp._mode_center_dialog
        assert mc is not None and mc.isVisible() and mc.windowTitle() == "任务模式"
        assert sp._settings_dialog is None

        # 17 / 27 → 复用同一窗口；27 顺带打开转场设置窗（fid 27）
        sp._open_feature(17)
        qapp.processEvents()
        assert sp._mode_center_dialog is mc and mc.windowTitle() == "任务模式"
        sp._open_feature(27)
        qapp.processEvents()
        assert sp._mode_center_dialog is mc and mc._aux.settings_open
        assert mc._aux.settings_window.spec.fid == 27
        mc.close()
        qapp.processEvents()

        # 简洁网格点「任务模式」卡片：打开窗口
        idx12 = [f.fid for f in SIMPLE_FEATURES].index(12)
        sp._scroll_y = 0.0
        sp.update()
        qapp.processEvents()
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier,
                         sp._tile_rect(idx12).center().toPoint())
        qapp.processEvents()
        mc2 = sp._mode_center_dialog
        assert mc2 is not None and mc2.isVisible() and mc2.windowTitle() == "任务模式"
        assert not mc2.grab().isNull()

        # 打开别的功能窗 → 任务模式窗口关闭（互斥）
        sp._open_feature(32)
        qapp.processEvents()
        assert not mc2.isVisible()
        assert sp._sedentary_dialog is not None and sp._sedentary_dialog.isVisible()
        sp.close()
        qapp.processEvents()
    finally:
        rt.close()