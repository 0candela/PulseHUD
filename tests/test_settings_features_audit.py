"""区间音乐 5 档下拉、帝王引擎、全息装饰、全息视界独立启用/预览、提线木偶热键逐项验收。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from heartwidget.audio.zone_music import ZoneMusicManager  # noqa: E402
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.dialogs import holo_paint  # noqa: E402
from heartwidget.ui.dialogs.settings_dialog import SettingsDialog  # noqa: E402
from heartwidget.ui.hotkey import MOD_CONTROL, MOD_SHIFT, parse_hotkey  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


class _FakeWindow:
    def __init__(self, root: Path, cfg: BgCfg | None = None) -> None:
        self._root = root
        self.cfg = cfg.clone() if cfg is not None else BgCfg()
        self.applied: BgCfg | None = None
        self.zone = 2
        self.zone_history: list[int] = []
        self.previewing = False
        self.preview_history: list[bool] = []

    @property
    def app_root(self) -> Path:
        return self._root

    @property
    def committed_cfg(self) -> BgCfg:
        return self.cfg

    def begin_preview(self, cfg: BgCfg) -> None:
        self.cfg = cfg.clone()

    def set_preview_zone(self, zone: int) -> None:
        self.zone = int(zone)
        self.zone_history.append(self.zone)

    def update_preview(self, cfg: BgCfg) -> None:
        self.cfg = cfg.clone()

    def toggle_preview(self, enabled: bool) -> None:
        self.previewing = bool(enabled)
        self.preview_history.append(self.previewing)

    def end_preview(self) -> None:
        self.previewing = False

    def apply_config(self, cfg: BgCfg) -> None:
        self.applied = cfg.clone()
        self.cfg = cfg.clone()

    def open_music_logic(self) -> None:
        pass

    def close_music_logic(self) -> None:
        pass


def _make_dialog(qapp, tmp_path, cfg: BgCfg | None = None):
    win = _FakeWindow(tmp_path, cfg)
    dlg = SettingsDialog(None, win.cfg, win, tmp_path / "background.ini")
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    return dlg, win


def _scroll_to(dlg, qapp, key: str, margin: float = 170.0) -> None:
    L = dlg._layout()
    dlg._scroll_y = max(0.0, float(L[key]) - margin)
    dlg._clamp_scroll()
    dlg._invalidate()
    qapp.processEvents()


def _viewport_pt(dlg, content_pt: QPointF) -> QPoint:
    return QPoint(int(round(content_pt.x())), int(round(content_pt.y() - dlg._scroll_y)))


def _click_content(dlg, content_pt: QPointF) -> None:
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _viewport_pt(dlg, content_pt))


def _hits(dlg):
    if dlg._content_dirty or dlg._content_pix is None:
        dlg._render_content_cache()
    return list(dlg._hits)


def _hit_rect(dlg, action: str, arg=None):
    for rect, act, a in _hits(dlg):
        if act == action and (arg is None or a == arg):
            return rect
    raise AssertionError(f"hit not found: {action} {arg!r}")


def _show_music_section(dlg, qapp) -> None:
    _scroll_to(dlg, qapp, "music_row", margin=220.0)


# ----------------------------------------------------------------------
# 1. 区间音乐 5 档下拉：逐档循环 / 开启 / 查看
# ----------------------------------------------------------------------
def test_zone_dropdown_all_five_rows_every_action(qapp, tmp_path):
    cfg = BgCfg()
    cfg.zone_on = [True] * 5
    cfg.zone_loop = [True, True, True, True, True]
    cfg.zone_music = [
        "音乐\\巡航\\cruise.mp3",
        "音乐\\同调\\sync.mp3",
        "音乐\\过载\\雨爱DJ.mp3",
        "音乐\\临界\\edge.mp2",
        "音乐\\爆星\\star.mp3",
    ]
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _show_music_section(dlg, qapp)
    mr = QRectF(30, dlg._layout()["music_row"], 560, 46)
    _click_content(dlg, mr.center())
    qapp.processEvents()
    assert dlg._zone_drop_open is True
    _rows = holo_paint.zone_drop_geometry(dlg._layout()["music_row"])[1]
    for idx in range(5):
        L = dlg._layout()
        _rows = holo_paint.zone_drop_geometry(L["music_row"])[1]
        row = _rows[idx]

        # 循环：只翻转当前档位的 zone_loop，下拉保持展开
        before_loops = list(dlg.cfg.zone_loop)
        _click_content(dlg, holo_paint.zone_drop_loop_hit_rect(row).center())
        qapp.processEvents()
        assert dlg._zone_drop_open is True
        expected_loops = list(before_loops)
        expected_loops[idx] = not expected_loops[idx]
        assert dlg.cfg.zone_loop == expected_loops
        assert win.cfg.zone_loop == expected_loops

        # 行空白：只翻转当前档位的 zone_on，下拉保持展开
        before_on = list(dlg.cfg.zone_on)
        _click_content(dlg, QPointF(row.x() + 32.0, row.center().y()))
        qapp.processEvents()
        assert dlg._zone_drop_open is True
        expected_on = list(before_on)
        expected_on[idx] = not expected_on[idx]
        assert dlg.cfg.zone_on == expected_on
        assert win.cfg.zone_on == expected_on
        # 恢复开关，保证下一档测试环境一致
        _click_content(dlg, QPointF(row.x() + 32.0, row.center().y()))
        qapp.processEvents()
        assert dlg.cfg.zone_on[idx] is True
        assert dlg._zone_drop_open is True

        # 查看：关闭下拉、打开中央当前音乐卡、不改配置
        cfg_before = dlg.cfg.clone()
        _click_content(dlg, holo_paint.zone_drop_view_rect(row).center())
        qapp.processEvents()
        assert dlg._zone_drop_open is False
        assert dlg._view_zone == idx
        assert dlg.cfg.zone_on == cfg_before.zone_on
        assert dlg.cfg.zone_loop == cfg_before.zone_loop
        assert dlg.cfg.zone_music == cfg_before.zone_music
        assert not dlg.grab().isNull()
        # 点击任意位置关闭查看卡，不触发下层控件
        engine_before = dlg.cfg.engine
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(310, 430))
        qapp.processEvents()
        assert dlg._view_zone == -1
        assert dlg.cfg.engine == engine_before
        assert dlg.isVisible()

        # 重新展开下拉，继续测试下一档
        _show_music_section(dlg, qapp)
        L = dlg._layout()
        mr = QRectF(30, L["music_row"], 560, 46)
        _click_content(dlg, mr.center())
        qapp.processEvents()
        assert dlg._zone_drop_open is True

    # 查看卡打开时 Esc 只关闭查看卡
    _click_content(dlg, holo_paint.zone_drop_view_rect(_rows[2]).center())
    qapp.processEvents()
    assert dlg._view_zone == 2
    QTest.keyClick(dlg, Qt.Key_Escape)
    qapp.processEvents()
    assert dlg._view_zone == -1
    assert dlg.isVisible()

    # 下拉打开时 Esc 只关闭下拉
    _show_music_section(dlg, qapp)
    L = dlg._layout()
    mr = QRectF(30, L["music_row"], 560, 46)
    _click_content(dlg, mr.center())
    qapp.processEvents()
    assert dlg._zone_drop_open is True
    QTest.keyClick(dlg, Qt.Key_Escape)
    qapp.processEvents()
    assert dlg._zone_drop_open is False
    assert dlg.isVisible()

    # 保存：五档开启/循环写入配置文件
    expected_on = list(dlg.cfg.zone_on)
    expected_loop = list(dlg.cfg.zone_loop)
    dlg._save()
    qapp.processEvents()
    saved = BgCfg.load(tmp_path / "background.ini")
    assert saved.zone_on == expected_on
    assert saved.zone_loop == expected_loop
    assert win.applied is not None and win.applied.zone_on == expected_on


# ----------------------------------------------------------------------
# 2. 全息视界：5 档独立启用 / 预览联动（对齐 C# ZoneOn gating）
# ----------------------------------------------------------------------
def test_holo_five_tiers_switch_preview_gating_and_persist(qapp, tmp_path):
    cfg = BgCfg()
    cfg.zone_on = [True, True, True, True, True]
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _scroll_to(dlg, qapp, "tiers")
    hits = _hits(dlg)
    assert sum(1 for _r, a, _arg in hits if a == "tier") == 5
    assert sum(1 for _r, a, _arg in hits if a == "music") == 5
    assert sum(1 for _r, a, _arg in hits if a == "tiersw") == 5

    # 逐档点击开关：只影响该档，不影响其它 4 档
    for idx in range(5):
        _scroll_to(dlg, qapp, "tiers")
        sw = _hit_rect(dlg, "tiersw", idx)
        _click_content(dlg, sw.center())
        qapp.processEvents()
        expected = [True] * 5
        expected[idx] = False
        assert dlg.cfg.zone_on == expected
        assert win.cfg.zone_on == expected
        # 禁用后该档的卡片与音乐按钮不再登记命中
        _scroll_to(dlg, qapp, "tiers")
        hit_args = [(a, arg) for _r, a, arg in _hits(dlg) if a in ("tier", "music")]
        assert ("tier", idx) not in hit_args
        assert ("music", idx) not in hit_args
        # 再点恢复
        sw = _hit_rect(dlg, "tiersw", idx)
        _click_content(dlg, sw.center())
        qapp.processEvents()
        assert dlg.cfg.zone_on == [True] * 5

    # 禁用档位：点击/激活均不能选为预览，音乐按钮不能选曲
    _scroll_to(dlg, qapp, "tiers")
    _click_content(dlg, _hit_rect(dlg, "tiersw", 1).center())
    qapp.processEvents()
    assert dlg.cfg.zone_on[1] is False
    picked: list[tuple[str, int]] = []
    dlg._pick_music = lambda kind, i: picked.append((kind, int(i)))
    _scroll_to(dlg, qapp, "tiers")
    before_zone = dlg._preview_zone
    dlg._select_preview_zone(1)
    assert dlg._preview_zone == before_zone
    dlg._activate("tier", 1)
    assert dlg._preview_zone == before_zone
    dlg._activate("music", 1)
    assert picked == []
    dlg._activate("music", 0)
    assert picked == [("zone_music", 0)]

    # 选中启用档位 2 → 启动预览 → 切到档位 3：按 C# SelectTile 先停止预览
    dlg._select_preview_zone(2)
    assert dlg._preview_zone == 2 and dlg._selected_tile == 2
    assert win.zone == 2
    dlg._toggle_preview()
    assert dlg._previewing is True and win.previewing is True
    dlg._activate("tier", 3)
    assert dlg._preview_zone == 3 and dlg._selected_tile == 3
    assert win.zone == 3
    assert dlg._previewing is False
    assert win.previewing is False
    assert win.preview_history[-1] is False

    # 预览档位 3 时关闭档位 3 → 按 C# OnZoneEnableChanged 停止预览
    dlg._toggle_preview()
    assert dlg._previewing is True
    dlg._activate("tiersw", 3)
    assert dlg.cfg.zone_on[3] is False
    assert dlg._previewing is False
    assert win.previewing is False
    # 当前选中档位已禁用：再次点预览无效
    dlg._toggle_preview()
    assert dlg._previewing is False
    assert win.previewing is False

    # 一键禁用：全部关闭并停止当前预览；一键启用：全部恢复
    dlg._activate("tier_all", True)
    assert dlg.cfg.zone_on == [True] * 5
    dlg._select_preview_zone(4)
    dlg._toggle_preview()
    assert dlg._previewing is True
    _scroll_to(dlg, qapp, "tiers")
    off_rect = _hit_rect(dlg, "tier_all", False)
    _click_content(dlg, off_rect.center())
    qapp.processEvents()
    assert dlg.cfg.zone_on == [False] * 5
    assert dlg._previewing is False
    assert win.previewing is False
    _scroll_to(dlg, qapp, "tiers")
    on_rect = _hit_rect(dlg, "tier_all", True)
    _click_content(dlg, on_rect.center())
    qapp.processEvents()
    assert dlg.cfg.zone_on == [True] * 5

    # 设置一个子集并保存
    _scroll_to(dlg, qapp, "tiers")
    for idx in (1, 3):
        _click_content(dlg, _hit_rect(dlg, "tiersw", idx).center())
        qapp.processEvents()
    assert dlg.cfg.zone_on == [True, False, True, False, True]
    dlg._save()
    qapp.processEvents()
    saved = BgCfg.load(tmp_path / "background.ini")
    assert saved.zone_on == [True, False, True, False, True]
    assert win.applied is not None and win.applied.zone_on == [True, False, True, False, True]


# ----------------------------------------------------------------------
# 3. 帝王引擎：红区心率且开关开启才绘制；开关保存
# ----------------------------------------------------------------------
def test_gilded_engine_threshold_and_toggle_persist(qapp, tmp_path, monkeypatch):
    from heartwidget.ui.painters import readout

    calls: list[int] = []
    real_fn = readout._paint_gilded_engine

    def _spy(p, *args, **kwargs):
        calls.append(1)
        return real_fn(p, *args, **kwargs)

    monkeypatch.setattr(readout, "_paint_gilded_engine", _spy)

    def _paint(hr: int, engine: bool) -> None:
        cfg = BgCfg()
        cfg.engine = engine
        pix = QPixmap(320, 140)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        state = readout.ReadoutState(
            hr=hr, connected=True, pulse=0.0, heart_image=None,
            status_text="已连接", show_data=True, tick_time=0.0,
            history=list(range(80, 120)), decor_on=list(cfg.decor_on),
        )
        readout.paint_readout(p, 320, state, cfg, 0.0, QColor(255, 255, 255), QColor(255, 255, 255))
        p.end()

    calls.clear()
    _paint(175, True)
    assert len(calls) == 1
    calls.clear()
    _paint(168, True)
    assert calls == []
    calls.clear()
    _paint(175, False)
    assert calls == []

    cfg = BgCfg()
    cfg.engine = True
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _scroll_to(dlg, qapp, "engine_row", margin=220.0)
    row = QRectF(30, dlg._layout()["engine_row"], 560, 40)
    _click_content(dlg, row.center())
    qapp.processEvents()
    assert dlg.cfg.engine is False and win.cfg.engine is False
    _scroll_to(dlg, qapp, "engine_row", margin=220.0)
    row = QRectF(30, dlg._layout()["engine_row"], 560, 40)
    _click_content(dlg, row.center())
    qapp.processEvents()
    assert dlg.cfg.engine is True and win.cfg.engine is True
    # 关闭后保存
    _scroll_to(dlg, qapp, "engine_row", margin=220.0)
    row = QRectF(30, dlg._layout()["engine_row"], 560, 40)
    _click_content(dlg, row.center())
    qapp.processEvents()
    dlg._save()
    qapp.processEvents()
    assert BgCfg.load(tmp_path / "background.ini").engine is False
    assert win.applied is not None and win.applied.engine is False


# ----------------------------------------------------------------------
# 4. 全息装饰：10 张卡片逐一独立切换 + 总开关语义
# ----------------------------------------------------------------------
def test_decor_ten_cards_independent_and_master_switch(qapp, tmp_path, monkeypatch):
    cfg = BgCfg()
    cfg.decor = True
    cfg.decor_on = [True] * 10
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _scroll_to(dlg, qapp, "func_row", margin=220.0)
    assert sum(1 for _r, a, _arg in _hits(dlg) if a == "decor") == 10

    for idx in range(10):
        _scroll_to(dlg, qapp, "func_row", margin=220.0)
        _click_content(dlg, _hit_rect(dlg, "decor", idx).center())
        qapp.processEvents()
        expected = [True] * 10
        expected[idx] = False
        assert dlg.cfg.decor_on == expected
        assert win.cfg.decor_on == expected
        _scroll_to(dlg, qapp, "func_row", margin=220.0)
        _click_content(dlg, _hit_rect(dlg, "decor", idx).center())
        qapp.processEvents()
        assert dlg.cfg.decor_on == [True] * 10

    # 总开关关闭再打开：选择集合保持不变
    subset = [i % 2 == 0 for i in range(10)]
    dlg.cfg.decor_on = list(subset)
    dlg._emit()
    _scroll_to(dlg, qapp, "func_row", margin=220.0)
    row = QRectF(30, dlg._layout()["func_row"], 560, 40)
    _click_content(dlg, row.center())
    qapp.processEvents()
    assert dlg.cfg.decor is False
    assert dlg.cfg.decor_on == subset
    _scroll_to(dlg, qapp, "func_row", margin=220.0)
    _click_content(dlg, QRectF(30, dlg._layout()["func_row"], 560, 40).center())
    qapp.processEvents()
    assert dlg.cfg.decor is True
    assert dlg.cfg.decor_on == subset

    # 关闭状态下点某张卡片：只打开总开关和该卡片（保留其它已选）
    _scroll_to(dlg, qapp, "func_row", margin=220.0)
    _click_content(dlg, QRectF(30, dlg._layout()["func_row"], 560, 40).center())
    qapp.processEvents()
    assert dlg.cfg.decor is False
    # 先把 1 设为选中以外：保留已有 subset 中的 0/2/4/6/8，点卡片 1 应新增 1
    _scroll_to(dlg, qapp, "func_row", margin=220.0)
    _click_content(dlg, _hit_rect(dlg, "decor", 1).center())
    qapp.processEvents()
    expected_open = list(subset)
    expected_open[1] = True
    assert dlg.cfg.decor is True
    assert dlg.cfg.decor_on == expected_open
    dlg.close()

    # 主绘制层：总开关/子集严格决定绘制的装饰 glyph
    from heartwidget.ui.painters import curve_panel
    from heartwidget.ui.painters.curve_panel import paint_spark

    drawn: list[int] = []
    monkeypatch.setattr(curve_panel, "draw_decor_glyph",
                        lambda p, dk, dr, on, tt, preview=False: drawn.append(int(dk)))
    pix = QPixmap(320, 160)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    panel = QRectF(10, 86, 300, 44)
    hist = tuple(range(60, 100))

    all_cfg = BgCfg()
    all_cfg.decor = True
    all_cfg.decor_on = [True] * 10
    paint_spark(p, panel, all_cfg, 0.0, hist, all_cfg.decor_on)
    assert drawn == list(range(10))
    drawn.clear()
    all_cfg.decor = False
    paint_spark(p, panel, all_cfg, 0.0, hist, all_cfg.decor_on)
    assert drawn == []
    drawn.clear()
    sub_cfg = BgCfg()
    sub_cfg.decor = True
    sub_cfg.decor_on = [i in (1, 4, 8) for i in range(10)]
    paint_spark(p, panel, sub_cfg, 0.0, hist, sub_cfg.decor_on)
    p.end()
    assert drawn == [1, 4, 8]


# ----------------------------------------------------------------------
# 5. 提线木偶：点击录制全局热键、Esc 取消、保存生效；音乐暂停/继续
# ----------------------------------------------------------------------
def test_puppet_hotkey_capture_and_persist(qapp, tmp_path):
    cfg = BgCfg()
    cfg.hotkey = "Ctrl+Alt+P"
    dlg, win = _make_dialog(qapp, tmp_path, cfg)
    _scroll_to(dlg, qapp, "puppet_row", margin=360.0)
    hit = _hit_rect(dlg, "hotkey", None)
    _click_content(dlg, hit.center())
    qapp.processEvents()
    assert dlg._hotkey_capture is True
    # 修饰键本身不结束录制
    QTest.keyClick(dlg, Qt.Key_Control)
    qapp.processEvents()
    assert dlg._hotkey_capture is True
    # 无修饰普通键被忽略（与 C# 一致）
    QTest.keyClick(dlg, Qt.Key_A)
    qapp.processEvents()
    assert dlg._hotkey_capture is True
    assert dlg.cfg.hotkey == "Ctrl+Alt+P"
    # Esc 取消录制，不关闭设置窗
    QTest.keyClick(dlg, Qt.Key_Escape)
    qapp.processEvents()
    assert dlg._hotkey_capture is False
    assert dlg.isVisible()
    assert dlg.cfg.hotkey == "Ctrl+Alt+P"

    # 再进入录制并录入 Ctrl+Shift+F9（含功能键单独按下也可）
    _scroll_to(dlg, qapp, "puppet_row", margin=360.0)
    _click_content(dlg, _hit_rect(dlg, "hotkey", None).center())
    qapp.processEvents()
    QTest.keyClick(dlg, Qt.Key_F9, Qt.ControlModifier | Qt.ShiftModifier)
    qapp.processEvents()
    assert dlg._hotkey_capture is False
    assert dlg.cfg.hotkey == "Ctrl+Shift+F9"
    # 录入完成但未保存：窗口配置尚未提交；取消回滚
    assert win.cfg.hotkey == "Ctrl+Alt+P"
    dlg.reject()
    qapp.processEvents()
    assert not (tmp_path / "background.ini").exists()
    assert win.applied is None

    # 新窗口录入并保存 → 配置文件与 apply_config 都收到最新热键
    dlg2, win2 = _make_dialog(qapp, tmp_path, cfg)
    _scroll_to(dlg2, qapp, "puppet_row", margin=360.0)
    _click_content(dlg2, _hit_rect(dlg2, "hotkey", None).center())
    qapp.processEvents()
    QTest.keyClick(dlg2, Qt.Key_BracketLeft, Qt.ControlModifier)
    qapp.processEvents()
    assert dlg2.cfg.hotkey == "Ctrl+["
    dlg2._save()
    qapp.processEvents()
    assert BgCfg.load(tmp_path / "background.ini").hotkey == "Ctrl+["
    assert win2.applied is not None and win2.applied.hotkey == "Ctrl+["
    # F1-F12 可无修饰键单独录入
    dlg3, _win3 = _make_dialog(qapp, tmp_path, cfg)
    _scroll_to(dlg3, qapp, "puppet_row", margin=360.0)
    _click_content(dlg3, _hit_rect(dlg3, "hotkey", None).center())
    qapp.processEvents()
    QTest.keyClick(dlg3, Qt.Key_F5)
    qapp.processEvents()
    assert dlg3.cfg.hotkey == "F5"
    dlg3.close()


def test_hotkey_parse_supports_symbols_numpad_and_function_keys():
    mods, vk = parse_hotkey("Ctrl+Shift+F9")
    assert mods == (MOD_CONTROL | MOD_SHIFT) and vk == 0x70 + 8
    assert parse_hotkey("Ctrl+\\") == (MOD_CONTROL, 0xDC)
    assert parse_hotkey("Ctrl+[") == (MOD_CONTROL, 0xDB)
    assert parse_hotkey("Ctrl+Num1") == (MOD_CONTROL, 0x61)
    assert parse_hotkey("Ctrl+Space") == (MOD_CONTROL, 0x20)
    assert parse_hotkey("Shift+Left") == (0x0004, 0x25)
    assert parse_hotkey("Alt+Delete") == (0x0001, 0x2E)


def test_puppet_hotkey_audio_pause_resume_real_manager(tmp_path):
    root = tmp_path
    d = root / "用户数据" / "音乐" / "巡航"
    d.mkdir(parents=True, exist_ok=True)
    (d / "cruise.mp3").write_bytes(b"fake")

    class FakePlayer:
        def __init__(self):
            self.actions: list[tuple] = []
            self.current_path = None

        def play(self, path, loop=True):
            self.actions.append(("play", Path(path).name, loop))
            self.current_path = str(path)
            return True

        def pause(self):
            self.actions.append(("pause",))

        def resume(self):
            self.actions.append(("resume",))

        def stop(self):
            self.actions.append(("stop",))

        def close(self):
            self.actions.append(("close",))

    cfg = BgCfg()
    cfg.zone_on = [True, False, False, False, False]
    cfg.zone_music[0] = "音乐\\巡航\\cruise.mp3"
    player = FakePlayer()
    mgr = ZoneMusicManager(lambda: cfg, root=root, player=player)

    # 尚未播放时按热键不改变暂停状态，避免下一首歌一开头就被静音
    assert mgr.toggle_pause() is False
    assert player.actions == []
    mgr.sync(50, connected=True, immediate=True)
    assert player.actions[-1][0] == "play"
    assert mgr.toggle_pause() is True
    assert player.actions[-1] == ("pause",)
    assert mgr.toggle_pause() is False
    assert player.actions[-1] == ("resume",)
    # 关闭音乐后停止，按热键无副作用
    cfg.music = False
    mgr.sync(50, connected=True)
    assert player.actions[-1] == ("stop",)
    n = len(player.actions)
    assert mgr.toggle_pause() is False
    assert len(player.actions) == n
