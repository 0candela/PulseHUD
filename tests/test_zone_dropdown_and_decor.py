"""区间音乐 5 档下拉 / 查看当前音乐 / 全息装饰单开关回归测试（offscreen）。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QPainter, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.dialogs import holo_paint  # noqa: E402
from heartwidget.ui.dialogs.settings_dialog import SettingsDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


class _FakeWindow:
    """只实现 SettingsDialog 需要的预览接口，避免依赖真实主窗和蓝牙。"""

    def __init__(self, root: Path, cfg: BgCfg | None = None) -> None:
        self._root = root
        self.cfg = cfg.clone() if cfg is not None else BgCfg()
        self.music_logic_calls = 0
        self.previewing = False

    @property
    def app_root(self) -> Path:
        return self._root

    @property
    def committed_cfg(self) -> BgCfg:
        return self.cfg

    def open_music_logic(self) -> None:
        self.music_logic_calls += 1

    def close_music_logic(self) -> None:
        pass

    def begin_preview(self, cfg: BgCfg) -> None:
        self.cfg = cfg.clone()

    def set_preview_zone(self, zone: int) -> None:
        self.zone = int(zone)

    def update_preview(self, cfg: BgCfg) -> None:
        self.cfg = cfg.clone()

    def toggle_preview(self, enabled: bool) -> None:
        self.previewing = bool(enabled)

    def end_preview(self) -> None:
        self.previewing = False

    def apply_config(self, cfg: BgCfg) -> None:
        self.cfg = cfg.clone()


def _make_dialog(qapp, tmp_path, cfg: BgCfg | None = None):
    win = _FakeWindow(tmp_path, cfg)
    dlg = SettingsDialog(None, win.cfg, win, tmp_path / "background.ini")
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    return dlg, win


def _show_key(dlg, qapp, key: str, margin: float = 220.0) -> None:
    dlg._scroll_y = max(0.0, dlg._layout()[key] - margin)
    dlg._clamp_scroll()
    dlg._invalidate()
    qapp.processEvents()


def _show_music_row(dlg, qapp) -> None:
    _show_key(dlg, qapp, "music_row")


def _show_func_row(dlg, qapp) -> None:
    _show_key(dlg, qapp, "func_row")


def _viewport_pt(dlg, content_pt: QPointF) -> QPoint:
    return QPoint(int(round(content_pt.x())), int(round(content_pt.y() - dlg._scroll_y)))


def _click_content(dlg, content_pt: QPointF) -> None:
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _viewport_pt(dlg, content_pt))


def _hits_by_action(dlg):
    if dlg._content_dirty or dlg._content_pix is None:
        dlg._render_content_cache()
    return dlg._hits


def test_zone_music_dropdown_opens_inline_and_controls_work(qapp, tmp_path):
    cfg = BgCfg()
    cfg.zone_on = [True] * 5
    cfg.zone_loop = [True] * 5
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _show_music_row(dlg, qapp)

    hits = _hits_by_action(dlg)
    actions = [a for _r, a, _arg in hits]
    assert actions.count("music_drop") == 2
    assert "music_logic" not in actions  # 点击 5 档不再直接弹独立音乐逻辑窗
    assert "decorall" not in actions

    L = dlg._layout()
    mr = QRectF(30, L["music_row"], 560, 46)
    _click_content(dlg, mr.center())
    qapp.processEvents()
    assert dlg._zone_drop_open is True
    assert win.music_logic_calls == 0
    # 下拉自动滚入视口，不被底栏裁切
    drop, rows = holo_paint.zone_drop_geometry(L["music_row"])
    assert drop.bottom() - dlg._scroll_y <= 794.0
    hits = _hits_by_action(dlg)
    acts = [a for _r, a, _arg in hits]
    assert acts.count("zone_toggle") == 5
    assert acts.count("zone_view") == 5
    assert acts.count("zone_loop") == 5

    # 点第 3 档（idx=2）「循环」开关：翻转 zone_loop[2]，下拉保持打开
    loop_r = holo_paint.zone_drop_loop_hit_rect(rows[2])
    _click_content(dlg, loop_r.center())
    qapp.processEvents()
    assert dlg.cfg.zone_loop[2] is False
    assert win.cfg.zone_loop[2] is False
    assert dlg._zone_drop_open is True

    # 点第 2 档（idx=1）行空白：切换开启状态，下拉保持打开
    row1 = rows[1]
    _click_content(dlg, QPointF(row1.x() + 32.0, row1.center().y()))
    qapp.processEvents()
    assert dlg.cfg.zone_on[1] is False
    assert win.cfg.zone_on[1] is False
    assert dlg._zone_drop_open is True

    # 点第 3 档「查看」：下拉关闭 + 中央当前音乐信息卡
    view_r = holo_paint.zone_drop_view_rect(rows[2])
    _click_content(dlg, view_r.center())
    qapp.processEvents()
    assert dlg._zone_drop_open is False
    assert dlg._view_zone == 2
    assert not dlg.grab().isNull()
    # 点击任意位置关闭信息卡，不触发底层控件
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(310, 430))
    qapp.processEvents()
    assert dlg._view_zone == -1
    assert win.music_logic_calls == 0
    assert dlg.isVisible()

    # 重新打开后点外部（帝王引擎行左侧、下拉面板之外）：只关闭下拉，不切换引擎
    _show_music_row(dlg, qapp)
    _click_content(dlg, mr.center())
    qapp.processEvents()
    assert dlg._zone_drop_open is True
    eng_before = dlg.cfg.engine
    L = dlg._layout()
    er = QRectF(30, L["engine_row"], 560, 40)
    _click_content(dlg, QPointF(er.x() + 30.0, er.center().y()))
    qapp.processEvents()
    assert dlg._zone_drop_open is False
    assert dlg.cfg.engine is eng_before
    # 下拉关闭后，帝王引擎点击保持原有行为
    _show_music_row(dlg, qapp)
    er = QRectF(30, dlg._layout()["engine_row"], 560, 40)
    _click_content(dlg, er.center())
    qapp.processEvents()
    assert dlg.cfg.engine is (not eng_before)
    assert win.cfg.engine is (not eng_before)

    # Esc：先关下拉，再按才退出设置窗
    _show_music_row(dlg, qapp)
    _click_content(dlg, QPointF(30 + 120.0, dlg._layout()["music_row"] + 23.0))
    qapp.processEvents()
    assert dlg._zone_drop_open is True
    QTest.keyClick(dlg, Qt.Key_Escape)
    qapp.processEvents()
    assert dlg._zone_drop_open is False
    assert dlg.isVisible()
    QTest.keyClick(dlg, Qt.Key_Escape)
    qapp.processEvents()
    assert not dlg.isVisible()


def test_zone_music_dropdown_glyph_and_click_pill_toggle(qapp, tmp_path):
    dlg, win = _make_dialog(qapp, tmp_path, BgCfg())
    _show_music_row(dlg, qapp)
    L = dlg._layout()
    mr = QRectF(30, L["music_row"], 560, 46)
    pill = holo_paint.zone_pill_rect(mr)
    _click_content(dlg, pill.center())
    qapp.processEvents()
    assert dlg._zone_drop_open is True
    # 再点胶囊关闭
    _show_music_row(dlg, qapp)
    mr = QRectF(30, dlg._layout()["music_row"], 560, 46)
    _click_content(dlg, holo_paint.zone_pill_rect(mr).center())
    qapp.processEvents()
    assert dlg._zone_drop_open is False
    # 矢量音符绘制函数可直接执行（不依赖 ♪ 字体字形）
    pix = QPixmap(120, 24)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    holo_paint.draw_note_label(p, QRectF(0, 0, 120, 24), "换音乐", 10.0, holo_paint.rgb(255, 220, 160))
    p.end()
    assert not pix.isNull()
    assert win.music_logic_calls == 0


def test_zone_music_view_renders_for_empty_and_configured(qapp, tmp_path):
    cfg = BgCfg()
    cfg.zone_music = ["", "", "音乐\\过载\\雨爱DJ.mp3", "音乐\\临界\\Borderline.mp2", "音乐\\爆星\\拉海洛之心.mp3"]
    cfg.zone_loop[0] = False
    dlg, _win = _make_dialog(qapp, tmp_path, cfg)
    for idx in (0, 2, 3, 4):
        dlg._view_zone = idx
        dlg._hover = None
        dlg.update()
        qapp.processEvents()
        assert not dlg.grab().isNull()
    dlg._view_zone = -1
    dlg.close()


def test_decor_has_no_bulk_buttons_and_switch_preserves_selected_subset(qapp, tmp_path):
    cfg = BgCfg()
    cfg.decor = True
    cfg.decor_on = [True, True, False, True, False, True, False, False, True, False]
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _show_func_row(dlg, qapp)
    hits = _hits_by_action(dlg)
    actions = [a for _r, a, _arg in hits]
    assert "decorall" not in actions
    assert actions.count("tog_decor") == 1
    assert actions.count("decor") == 10
    # 按键截图区不再存在原来的「一键打开 / 一键关闭」小按钮命中
    L = dlg._layout()
    assert not any(
        a == "decorall" for _r, a, _arg in hits
    )
    assert all(r != QRectF(424, L["func_row"] + 9, 50, 22) for r, a, _arg in hits if a == "decorall")

    # 点击行尾总开关 → 只改 cfg.decor，不改 decor_on
    row = QRectF(30, L["func_row"], 560, 40)
    _click_content(dlg, row.center())
    qapp.processEvents()
    assert dlg.cfg.decor is False
    assert dlg.cfg.decor_on == [True, True, False, True, False, True, False, False, True, False]
    assert win.cfg.decor is False
    assert win.cfg.decor_on == [True, True, False, True, False, True, False, False, True, False]

    # 再次点击总开关 → 恢复为同一批已选模块，不会全选 10 个
    _show_func_row(dlg, qapp)
    row = QRectF(30, dlg._layout()["func_row"], 560, 40)
    _click_content(dlg, row.center())
    qapp.processEvents()
    assert dlg.cfg.decor is True
    assert dlg.cfg.decor_on == [True, True, False, True, False, True, False, False, True, False]
    selected = [i for i, x in enumerate(dlg.cfg.decor_on) if x]
    assert selected == [0, 1, 3, 5, 8]
    assert not dlg.grab().isNull()

    # 单卡片点击：只翻转该模块，不影响其它模块
    _show_func_row(dlg, qapp)
    hits = _hits_by_action(dlg)
    card_hit = next(r for r, a, arg in hits if a == "decor" and arg == 2)
    _click_content(dlg, card_hit.center())
    qapp.processEvents()
    assert dlg.cfg.decor_on[2] is True
    assert [i for i, x in enumerate(dlg.cfg.decor_on) if x] == [0, 1, 2, 3, 5, 8]
    # 再把 2 关掉
    _show_func_row(dlg, qapp)
    hits = _hits_by_action(dlg)
    card_hit = next(r for r, a, arg in hits if a == "decor" and arg == 2)
    _click_content(dlg, card_hit.center())
    qapp.processEvents()
    assert dlg.cfg.decor_on[2] is False


def test_decor_switch_controls_visible_subset_in_main_painter(qapp, tmp_path, monkeypatch):
    """验证主界面绘制层：总开关关闭时一个装饰都不画，再打开只画 decor_on 里已选中的几个。"""
    from heartwidget.ui.painters import curve_panel
    from heartwidget.ui.painters.curve_panel import paint_spark

    cfg = BgCfg()
    cfg.decor_on = [True, False, True, False, False, True, False, False, False, False]
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _show_func_row(dlg, qapp)
    L = dlg._layout()
    row = QRectF(30, L["func_row"], 560, 40)
    _click_content(dlg, row.center())  # 关
    qapp.processEvents()
    assert win.cfg.decor is False
    assert win.cfg.decor_on == [True, False, True, False, False, True, False, False, False, False]
    _show_func_row(dlg, qapp)
    row = QRectF(30, dlg._layout()["func_row"], 560, 40)
    _click_content(dlg, row.center())  # 开
    qapp.processEvents()
    assert win.cfg.decor is True
    assert win.cfg.decor_on == [True, False, True, False, False, True, False, False, False, False]

    drawn: list[int] = []
    monkeypatch.setattr(curve_panel, "draw_decor_glyph",
                        lambda p, dk, dr, on, tt, preview=False: drawn.append(int(dk)))
    pix = QPixmap(320, 160)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    panel = QRectF(10, 86, 300, 44)
    hist = tuple(range(60, 100))

    off_cfg = win.cfg.clone()
    off_cfg.decor = False
    paint_spark(p, panel, off_cfg, 0.0, hist, off_cfg.decor_on)
    assert drawn == []

    on_cfg = win.cfg.clone()
    on_cfg.decor = True
    paint_spark(p, panel, on_cfg, 0.0, hist, on_cfg.decor_on)
    p.end()
    assert drawn == [0, 2, 5]


def test_toggle_decor_off_then_card_click_matches_csharp_semantics(qapp, tmp_path):
    cfg = BgCfg()
    cfg.decor = False
    cfg.decor_on = [False] * 10
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    dlg._toggle_decor(4)
    assert dlg.cfg.decor is True
    assert dlg.cfg.decor_on == [False, False, False, False, True, False, False, False, False, False]
    assert win.cfg.decor is True
    # 总开关打开时再点同一卡片 → 只关它
    dlg._toggle_decor(4)
    assert dlg.cfg.decor is True
    assert not any(dlg.cfg.decor_on)
    # 显式 _toggle_decor(idx, True/False) 兼容旧测试/调用
    dlg._toggle_decor(2, True)
    assert dlg.cfg.decor_on[2] is True
    dlg._toggle_decor(2, False)
    assert dlg.cfg.decor_on[2] is False
    dlg.close()