"""各分区独立设置窗口 / 预设存取 / 齿轮分发回归测试（offscreen）。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from heartwidget.config.presets import (  # noqa: E402
    MODULE_BG,
    MODULE_FONT,
    MODULE_HEART,
    MODULE_HOLO,
    MODULE_LINK,
    MODULE_PUPPET,
    apply_preset,
    has_preset,
    preset_summary,
    save_preset,
)
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.dialogs import module_settings_dialog as msd  # noqa: E402
from heartwidget.ui.dialogs.module_settings_dialog import ModuleSettingsDialog  # noqa: E402
from heartwidget.ui.dialogs.settings_dialog import SettingsDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


class _FakeWindow:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._cfg = BgCfg()
        self.cfg = self._cfg.clone()
        self._preview_cfg = None
        self.previewing = False
        self.preview_updates = 0
        self.music_logic_calls = 0
        self.music_close_calls = 0
        self.music_open = False

    @property
    def app_root(self) -> Path:
        return self._root

    @property
    def committed_cfg(self) -> BgCfg:
        return self._cfg

    def open_music_logic(self) -> None:
        self.music_logic_calls += 1
        self.music_open = True

    def close_music_logic(self) -> None:
        self.music_close_calls += 1
        self.music_open = False

    def begin_preview(self, cfg: BgCfg) -> None:
        self._preview_cfg = cfg.clone()
        self.cfg = cfg.clone()

    def set_preview_zone(self, zone: int) -> None:
        self.zone = int(zone)

    def update_preview(self, cfg: BgCfg) -> None:
        self.preview_updates += 1
        self._preview_cfg = cfg.clone()
        self.cfg = cfg.clone()

    def toggle_preview(self, enabled: bool) -> None:
        self.previewing = bool(enabled)

    def end_preview(self) -> None:
        self._preview_cfg = None
        self.previewing = False
        self.cfg = self._cfg.clone()

    def apply_config(self, cfg: BgCfg) -> None:
        self._cfg = cfg.clone()
        self.cfg = cfg.clone()


def _make(qapp, tmp_path, cfg: BgCfg | None = None, save_initial: bool = False):
    path = tmp_path / "background.ini"
    if cfg is not None and save_initial:
        cfg.save(path)
    win = _FakeWindow(tmp_path)
    if cfg is not None and save_initial:
        win._cfg = cfg.clone()
    base = BgCfg.load(path) if path.exists() else (cfg or BgCfg())
    dlg = SettingsDialog(None, base, win, path)
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    return dlg, win, path


def _gear_hits(dlg):
    if dlg._content_dirty or dlg._content_pix is None:
        dlg._render_content_cache()
    return [(arg, rect) for rect, action, arg in dlg._hits if action == "gear"]


def test_presets_data_layer_bg_font_link():
    cfg = BgCfg()
    cfg.mode = "image"; cfg.image = "C:\\bg\\我的图.png"; cfg.bgstyle = 2
    cfg.c1, cfg.c2, cfg.c3 = "FF112233", "FF223344", "FF334455"; cfg.angle = 90
    assert save_preset(cfg, MODULE_BG, 0)
    assert has_preset(cfg, MODULE_BG, 0)
    assert preset_summary(cfg, MODULE_BG, 0) == "自定义图片 · 我的图.png"
    assert preset_summary(cfg, MODULE_BG, 1) == "空预设 · 点击「保存」记录当前背景"
    cfg.mode = "color"; cfg.bgstyle = 3
    cfg.c1, cfg.c2, cfg.c3 = "FF050914", "FF0C112C", "FF09081A"; cfg.angle = 10
    assert save_preset(cfg, MODULE_BG, 1)
    assert preset_summary(cfg, MODULE_BG, 1) == "背景色 · 碳纤维"
    cfg.bgp_mode[2] = "gradient"; cfg.bgp_on[2] = True; cfg.bgp_style[2] = 0
    cfg.bgp_c1[2], cfg.bgp_c2[2], cfg.bgp_c3[2] = "FF112233", "FF445566", "FF778899"
    cfg.bgp_angle[2] = 135
    assert preset_summary(cfg, MODULE_BG, 2) == "渐变 · #112233/#445566/#778899 · 135°"

    # 应用背景预设
    assert apply_preset(cfg, MODULE_BG, 0)
    assert (cfg.mode, cfg.image, cfg.bgstyle, cfg.c1, cfg.angle) == (
        "image", "C:\\bg\\我的图.png", 2, "FF112233", 90)

    # 字体预设（同时记录霓虹光谱数字特效整套参数）
    cfg.font1, cfg.font2, cfg.fontangle, cfg.fontstyle = "FF38E8FF", "FFF472B6", 45, 4
    cfg.digit_fx_on = True; cfg.digit_fx_style = 3
    cfg.digit_fx_opacity = 66; cfg.digit_fx_contrast = 120
    cfg.digit_fx_angle = 90; cfg.digit_fx_speed = 180
    assert save_preset(cfg, MODULE_FONT, 0)
    assert preset_summary(cfg, MODULE_FONT, 0) == "字体 · 重装机甲 · 镭射扫描 · #38E8FF/#F472B6 · 45°"
    assert not has_preset(cfg, MODULE_FONT, 1)
    cfg.font1, cfg.font2, cfg.fontangle, cfg.fontstyle = "FF000000", "FF111111", 0, 0
    cfg.digit_fx_on = False; cfg.digit_fx_style = 0; cfg.digit_fx_opacity = 100
    cfg.digit_fx_contrast = 100; cfg.digit_fx_angle = 35; cfg.digit_fx_speed = 100
    assert apply_preset(cfg, MODULE_FONT, 0)
    assert (cfg.font1, cfg.font2, cfg.fontangle, cfg.fontstyle) == ("FF38E8FF", "FFF472B6", 45, 4)
    assert (cfg.digit_fx_on, cfg.digit_fx_style, cfg.digit_fx_opacity,
            cfg.digit_fx_contrast, cfg.digit_fx_angle, cfg.digit_fx_speed) == (True, 3, 66, 120, 90, 180)

    # 神经链路预设
    cfg.decor = True; cfg.decor_on = [True, True, True] + [False] * 7; cfg.wave = 4
    assert save_preset(cfg, MODULE_LINK, 2)
    assert preset_summary(cfg, MODULE_LINK, 2) == "全息装饰开 · 3/10 · 波形线：脉冲光轨"
    assert preset_summary(cfg, MODULE_LINK, 0) == "空预设 · 点击「保存」记录当前组合"
    cfg.decor = False; cfg.decor_on = [False] * 10; cfg.wave = 0
    assert apply_preset(cfg, MODULE_LINK, 2)
    assert cfg.decor is True and sum(cfg.decor_on) == 3 and cfg.wave == 4
    assert cfg.decor_on[:3] == [True, True, True] and cfg.decor_on[3:] == [False] * 7
    # 空槽不可应用，越界安全
    assert not apply_preset(cfg, MODULE_LINK, 0)
    assert not save_preset(cfg, MODULE_LINK, 9)
    assert not save_preset(cfg, MODULE_PUPPET, 0)


def test_gear_hits_only_for_five_sections_and_dispatch_independently(qapp, tmp_path):
    dlg, win, _path = _make(qapp, tmp_path)
    gears = _gear_hits(dlg)
    assert sorted(i for i, _r in gears) == [0, 1, 2, 3, 4, 6, 7]
    assert all(i != MODULE_PUPPET for i, _r in gears)

    # 鼠标点击「幻域投影」齿轮同样触发独立设置窗
    gear0 = dict((i, r) for i, r in gears)[0]
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                     QPoint(int(gear0.center().x()), int(gear0.center().y() - dlg._scroll_y)))
    qapp.processEvents()
    assert MODULE_BG in dlg._module_dialogs
    dlg._module_dialogs[MODULE_BG].close()
    qapp.processEvents()
    assert MODULE_BG not in dlg._module_dialogs

    # 幻域投影 / 灵魂同步率 / 霓虹光谱 / 神经链路 → 各自独立窗口；子窗未关时父设置页禁止点击切换
    seen = []
    titles = []
    has_presets = []
    for idx in (MODULE_BG, MODULE_HEART, MODULE_FONT, MODULE_LINK):
        dlg._activate("gear", idx)
        qapp.processEvents()
        assert list(dlg._module_dialogs) == [idx]
        cur = dlg._module_dialogs[idx]
        assert isinstance(cur, ModuleSettingsDialog)
        assert cur.parent() is dlg and cur.isWindow() and cur.isVisible()
        seen.append(cur)
        titles.append(cur.windowTitle())
        has_presets.append(cur.has_presets)
        # 子窗打开时再点其它齿轮：被拦截，父页不响应，也不打开第二个子窗
        other = MODULE_FONT if idx != MODULE_FONT else MODULE_LINK
        dlg._activate("gear", other)
        qapp.processEvents()
        assert list(dlg._module_dialogs) == [idx]
        assert cur.isVisible() and dlg._child_hint_until > 0
        # 真实鼠标点在父设置页其它齿轮上同样被拦截
        cur.close()
        qapp.processEvents()
        assert idx not in dlg._module_dialogs
    assert len({id(x) for x in seen}) == 4
    assert titles == ["幻域投影设置", "灵魂同步率设置", "霓虹光谱设置", "神经链路设置"]
    assert has_presets == [True, False, True, True]

    # 同一分区重复点击 → 聚焦已有窗，不重复创建；未关前也不能直接切到别的分区
    dlg._activate("gear", MODULE_LINK)
    qapp.processEvents()
    first = dlg._module_dialogs[MODULE_LINK]
    dlg._activate("gear", MODULE_LINK)
    assert dlg._module_dialogs[MODULE_LINK] is first
    assert first.isVisible() and sum(1 for x in seen if x.isVisible()) == 0
    dlg._activate("gear", MODULE_BG)
    qapp.processEvents()
    assert list(dlg._module_dialogs) == [MODULE_LINK] and first.isVisible()
    first.close()
    qapp.processEvents()
    assert MODULE_LINK not in dlg._module_dialogs

    # 全息视界齿轮：没有子窗时打开音乐播放逻辑窗口，不建模板块
    before_music_open = win.music_logic_calls
    dlg._activate("gear", MODULE_HOLO)
    assert MODULE_HOLO not in dlg._module_dialogs
    assert win.music_logic_calls == before_music_open + 1
    assert win.music_open is True
    # 提线木偶无齿轮，任何入口都不打开，也不影响当前音乐窗状态
    dlg._activate("gear", MODULE_PUPPET)
    assert MODULE_PUPPET not in dlg._module_dialogs
    assert win.music_logic_calls == before_music_open + 1
    assert win.music_open is True

    # 音乐播放逻辑窗口打开时点任意分区齿轮：先被拦截，必须关掉音乐窗后才能打开新分区窗
    dlg._activate("gear", MODULE_BG)
    qapp.processEvents()
    assert win.music_open is True and win.music_close_calls == 0
    assert MODULE_BG not in dlg._module_dialogs
    assert dlg._child_hint_until > 0
    dlg._close_music_logic_window()
    qapp.processEvents()
    assert win.music_open is False and win.music_close_calls >= 1
    dlg._activate("gear", MODULE_BG)
    qapp.processEvents()
    assert list(dlg._module_dialogs) == [MODULE_BG]
    assert dlg._module_dialogs[MODULE_BG].isVisible()

    # 占位页没有预设操作；关闭按钮/Esc 可关
    dlg2 = dlg._module_dialogs.pop(MODULE_BG)
    dlg2.close()
    dlg._activate("gear", MODULE_HEART)
    qapp.processEvents()
    placeholder = dlg._module_dialogs[MODULE_HEART]
    from heartwidget.ui.dialogs.soul_sync_dialog import soul_close_rect
    assert placeholder._hit_test(soul_close_rect().center()) == 99
    QTest.keyClick(placeholder, Qt.Key_Escape)
    qapp.processEvents()
    assert MODULE_HEART not in dlg._module_dialogs

    # 关闭设置窗时，所有模块子弹窗一并关闭并结束预览
    dlg._activate("gear", MODULE_LINK)
    qapp.processEvents()
    open_mod = dlg._module_dialogs[MODULE_LINK]
    dlg.reject()
    qapp.processEvents()
    assert dlg._module_dialogs == {}
    assert all(not x.isVisible() for x in [*seen, placeholder, open_mod])
    assert win.previewing is False


def test_bg_module_save_apply_click_and_persist_only_presets(qapp, tmp_path):
    base = BgCfg()
    base.save(tmp_path / "background.ini")
    dlg, win, path = _make(qapp, tmp_path, base, save_initial=True)

    # 在设置草稿里改成自定义图片背景（尚未保存）
    dlg.cfg.mode = "image"
    dlg.cfg.image = "D:\\背景\\星云.png"
    dlg.cfg.bgstyle = 2
    dlg.cfg.c1, dlg.cfg.c2, dlg.cfg.c3 = "FF112233", "FF223344", "FF334455"
    dlg.cfg.angle = 120
    dlg._activate("gear", MODULE_BG)
    qapp.processEvents()
    mod = dlg._module_dialogs[0]
    assert isinstance(mod, ModuleSettingsDialog)
    assert mod.grab().width() == 480

    # 鼠标点「保存」：槽内容写入草稿 + 仅预设字段即时落盘
    QTest.mouseClick(mod, Qt.LeftButton, Qt.NoModifier, msd.save_rect(0).center().toPoint())
    qapp.processEvents()
    assert mod.has_preset(0)
    assert mod.summary(0) == "自定义图片 · 星云.png"
    assert mod._status_msg == "已保存到预设一"
    disk = BgCfg.load(path)
    assert disk.bgp_on[0] is True and disk.bgp_mode[0] == "image"
    assert disk.bgp_style[0] == 2 and disk.bgp_angle[0] == 120
    assert disk.bgp_c1[0] == "FF112233" and disk.bgp_image[0] == "D:\\背景\\星云.png"
    # 草稿视觉值没有提前落盘
    assert (disk.mode, disk.c1, disk.bgstyle) == ("color", "FF050914", 0)
    assert win._cfg.bgp_on[0] is True and win._cfg.c1 == "FF050914"

    # 改乱草稿后点「应用」：还原到槽内背景并刷新预览
    dlg.cfg.mode = "color"; dlg.cfg.image = ""; dlg.cfg.bgstyle = 0
    dlg.cfg.c1, dlg.cfg.c2, dlg.cfg.c3 = "FF000000", "FF000000", "FF000000"
    dlg.cfg.angle = 0
    before = win.preview_updates
    QTest.mouseClick(mod, Qt.LeftButton, Qt.NoModifier, msd.apply_rect(0).center().toPoint())
    qapp.processEvents()
    assert (dlg.cfg.mode, dlg.cfg.image, dlg.cfg.bgstyle, dlg.cfg.c1, dlg.cfg.angle) == (
        "image", "D:\\背景\\星云.png", 2, "FF112233", 120)
    assert mod._last_apply == 0
    assert mod._status_msg == "已应用预设一"
    assert win.preview_updates == before + 1

    # 空槽应用按钮点击无效
    QTest.mouseClick(mod, Qt.LeftButton, Qt.NoModifier, msd.apply_rect(1).center().toPoint())
    assert mod._last_apply == 0 and mod._status_msg == "已应用预设一"

    # 取消整个设置窗：保留已保存的预设槽，视觉草稿回滚
    dlg.reject()
    qapp.processEvents()
    disk2 = BgCfg.load(path)
    assert disk2.bgp_on[0] is True and disk2.bgp_image[0] == "D:\\背景\\星云.png"
    assert disk2.mode == "color" and disk2.c1 == "FF050914"
    assert win._cfg.mode == "color" and win._cfg.bgp_on[0] is True


def test_font_and_link_module_save_apply_and_settings_save_commits(qapp, tmp_path):
    path = tmp_path / "background.ini"
    dlg, win, path = _make(qapp, tmp_path)

    # 霓虹光谱字体预设
    dlg.cfg.font1, dlg.cfg.font2 = "FF00FF88", "FFAA44FF"
    dlg.cfg.fontangle = 60; dlg.cfg.fontstyle = 3
    dlg.cfg.digit_fx_on = True; dlg.cfg.digit_fx_style = 5
    dlg.cfg.digit_fx_strength = 42; dlg.cfg.digit_fx_hue = 120
    dlg._activate("gear", MODULE_FONT)
    qapp.processEvents()
    fmod = dlg._module_dialogs[MODULE_FONT]
    fmod.save_preset(0)
    assert fmod.summary(0) == "字体 · 电波斜体 · 电光故障 · #00FF88/#AA44FF · 60°"
    assert fmod._status_msg == "已保存到预设一"
    disk = BgCfg.load(path)
    assert disk.fntp_on[0] and disk.fntp_c1[0] == "FF00FF88" and disk.fntp_style[0] == 3
    assert disk.fntp_fx[0].startswith("v1:")
    assert disk.font1 == "FF38E8FF"  # 主视觉值未提交
    dlg.cfg.fontstyle = 0; dlg.cfg.font1 = "FF000000"; dlg.cfg.fontangle = 0
    dlg.cfg.digit_fx_on = False; dlg.cfg.digit_fx_style = 0
    dlg.cfg.digit_fx_strength = 100; dlg.cfg.digit_fx_hue = 0
    fmod.apply_preset(0)
    assert (dlg.cfg.font1, dlg.cfg.font2, dlg.cfg.fontangle, dlg.cfg.fontstyle) == (
        "FF00FF88", "FFAA44FF", 60, 3)
    assert (dlg.cfg.digit_fx_on, dlg.cfg.digit_fx_style,
            dlg.cfg.digit_fx_strength, dlg.cfg.digit_fx_hue) == (True, 5, 42, 120)

    # 神经链路预设：先关闭霓虹光谱子窗，父设置页才能继续打开另一个子窗
    fmod.close()
    qapp.processEvents()
    assert MODULE_FONT not in dlg._module_dialogs
    dlg.cfg.decor = True
    dlg.cfg.decor_on = [True, False, True, True] + [False] * 6
    dlg.cfg.wave = 5
    dlg._activate("gear", MODULE_LINK)
    qapp.processEvents()
    lmod = dlg._module_dialogs[MODULE_LINK]
    lmod.save_preset(1)
    assert lmod.summary(1) == "全息装饰开 · 3/10 · 波形线：虹彩丝带"
    assert lmod._status_msg == "已保存到预设二"
    dlg.cfg.decor = False; dlg.cfg.decor_on = [False] * 10; dlg.cfg.wave = 0
    lmod.apply_preset(1)
    assert dlg.cfg.decor is True and dlg.cfg.decor_on[:4] == [True, False, True, True]
    assert dlg.cfg.wave == 5
    assert lmod._status_msg == "已应用预设二"

    # 再保存一个「全息装饰关」预设并验证摘要
    dlg.cfg.decor = False; dlg.cfg.decor_on = [True] * 10; dlg.cfg.wave = 1
    lmod.save_preset(2)
    assert lmod.summary(2) == "全息装饰关 · 波形线：霓虹折线"

    # 最终「保存并应用」：草稿视觉 + 预设一起写入磁盘
    dlg._save()
    qapp.processEvents()
    disk2 = BgCfg.load(path)
    assert (disk2.font1, disk2.fontstyle, disk2.fontangle) == ("FF00FF88", 3, 60)
    assert disk2.decor is False and disk2.wave == 1 and disk2.decor_on == [True] * 10
    assert disk2.fntp_on[0] and disk2.lnkp_on[1] and disk2.lnkp_on[2]
    assert win._cfg.fontstyle == 3 and dlg._module_dialogs == {}


def test_module_dialog_esc_close_and_drag_region(qapp, tmp_path):
    dlg, _win, _path = _make(qapp, tmp_path)
    dlg._activate("gear", MODULE_BG)
    qapp.processEvents()
    mod = dlg._module_dialogs[0]
    before = mod.pos()
    # 顶部 44px 拖动区域
    QTest.mousePress(mod, Qt.LeftButton, Qt.NoModifier, QPointF(100, 20).toPoint())
    QTest.mouseMove(mod, QPointF(130, 50).toPoint())
    QTest.mouseRelease(mod, Qt.LeftButton, Qt.NoModifier, QPointF(130, 50).toPoint())
    qapp.processEvents()
    # 拖动应改变窗口位置（offscreen 下 move 仍生效）
    assert mod.pos() != before or mod.pos().x() != before.x()
    # 点击关闭按钮
    QTest.mouseClick(mod, Qt.LeftButton, Qt.NoModifier, msd.close_rect().center().toPoint())
    qapp.processEvents()
    assert 0 not in dlg._module_dialogs


def test_placeholder_page_paints_and_has_close_only(qapp, tmp_path):
    dlg, _win, _path = _make(qapp, tmp_path)
    dlg._activate("gear", MODULE_HEART)
    qapp.processEvents()
    mod = dlg._module_dialogs[MODULE_HEART]
    pix = mod.grab()
    assert not pix.isNull() and pix.width() == 740 and pix.height() == 700
    assert mod.has_presets is False
    assert mod.summary(0) == ""
    # 灵魂同步率设置页：新布局关闭按钮可点
    from heartwidget.ui.dialogs.soul_sync_dialog import soul_close_rect
    QTest.mouseClick(mod, Qt.LeftButton, Qt.NoModifier, soul_close_rect().center().toPoint())
    qapp.processEvents()
    assert MODULE_HEART not in dlg._module_dialogs


def test_soundwave_section_cards_child_dialog_and_persist(qapp, tmp_path):
    from heartwidget.ui.dialogs import soundwave_dialog as swd
    from heartwidget.ui.dialogs.soundwave_dialog import SoundWaveSettingsDialog

    dlg, win, path = _make(qapp, tmp_path)
    L = dlg._layout()
    assert L["sw_title"] < L["puppet_title"]
    assert L["sw_preview"] == L["sw_title"] + 20.0
    hits = [(rect, action, arg) for rect, action, arg in dlg._hits if action == "soundwave"]
    assert sorted(arg for _r, _a, arg in hits) == list(range(6))
    # 6 张卡片各不相同位置且互不重叠
    card_rects = sorted((r for r, _a, _i in hits), key=lambda r: (r.y(), r.x()))
    assert len({(round(r.x()), round(r.y())) for r in card_rects}) == 6
    assert all(not card_rects[i].intersects(card_rects[j])
               for i in range(6) for j in range(i + 1, 6))

    # 设置页定时器仅在可见且未收起时刷新；锁屏/关闭即停
    assert dlg._wave_timer.isActive()
    dlg._activate("soundwave", 4)
    qapp.processEvents()
    assert dlg.cfg.soundwave_style == 4
    assert win._preview_cfg is not None and win._preview_cfg.soundwave_style == 4

    # 滚到声波分区，截图渲染成功（预览条 + 6 张可视图样卡）
    dlg._scroll_y = max(0.0, L["sw_title"] - 360.0)
    dlg._clamp_scroll(); dlg._invalidate(); dlg.update(); qapp.processEvents()
    pix = dlg.grab()
    assert not pix.isNull() and pix.width() == 620 and pix.height() == 860

    # 齿轮打开独立设置窗
    gears = dict(_gear_hits(dlg))
    assert 6 in gears
    dlg._activate("gear", 6)
    qapp.processEvents()
    child = dlg._module_dialogs.get(6)
    assert isinstance(child, SoundWaveSettingsDialog)
    assert child.isVisible() and child._timer.isActive()
    assert child.style() == 4

    # 子窗未关时父设置页被拦截（不能打开/切换到其他模块）
    dlg._activate("gear", 0)
    assert 0 not in dlg._module_dialogs
    assert dlg._child_hint_until > 0
    # 再次点同一齿轮只抬起原窗
    dlg._activate("gear", 6)
    assert dlg._module_dialogs[6] is child

    # 点击卡片 → 立即切换草稿 → 主窗实时预览更新
    QTest.mouseClick(child, Qt.LeftButton, Qt.NoModifier, swd.card_rect(5).center().toPoint())
    qapp.processEvents()
    assert child.style() == 5 and dlg.cfg.soundwave_style == 5
    assert win._preview_cfg.soundwave_style == 5
    # 切换预览状态：音乐律动 ⇄ 待机特效
    QTest.mouseClick(child, Qt.LeftButton, Qt.NoModifier, swd.mode_chip_rects()[1].center().toPoint())
    qapp.processEvents()
    assert child._preview_playing is False
    QTest.mouseClick(child, Qt.LeftButton, Qt.NoModifier, swd.mode_chip_rects()[0].center().toPoint())
    qapp.processEvents()
    assert child._preview_playing is True
    child_img = child.grab()
    assert not child_img.isNull() and (child_img.width(), child_img.height()) == (620, 520)

    # 关闭子窗：定时器停止，父页恢复可操作；保存后落盘
    QTest.mouseClick(child, Qt.LeftButton, Qt.NoModifier, swd.close_rect().center().toPoint())
    qapp.processEvents()
    assert not child._timer.isActive()
    assert 6 not in dlg._module_dialogs
    dlg._activate("gear", 0)
    qapp.processEvents()
    assert 0 in dlg._module_dialogs
    assert dlg._module_dialogs[0].isVisible()
    dlg._module_dialogs[0].close()
    qapp.processEvents()
    dlg._save()
    qapp.processEvents()
    assert BgCfg.load(path).soundwave_style == 5
    dlg.close()
    qapp.processEvents()
    assert not dlg._wave_timer.isActive()