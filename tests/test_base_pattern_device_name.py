"""底色样式（6 种纹样 + 不透明度）、设备名称直接编辑、状态圆点与独立设置窗回归测试。"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.dialogs import base_pattern_dialog as bpd  # noqa: E402
from heartwidget.ui.dialogs import settings_dialog as sd  # noqa: E402
from heartwidget.ui.painters.background import BackgroundCache, render_background  # noqa: E402
from heartwidget.ui.painters.base_pattern import (  # noqa: E402
    BASE_PATTERN_COUNT, BASE_PATTERN_NAMES, base_pattern_name, paint_base_pattern,
)
from heartwidget.ui.constants import CURVE_RECT, HEIGHT_MAIN, HEIGHT_PANEL, WIDTH  # noqa: E402
from heartwidget.ui.painters.header import paint_status, resolve_device_display_name  # noqa: E402
from heartwidget.ui.painters.scene_preview import render_state_preview, state_preview_key  # noqa: E402
from heartwidget.ui.theme import color as qcolor  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


class _FakeWin:
    """只实现 SettingsDialog 需要的预览接口，并暴露真实设备名（供名称解析/缩略图 provider 使用）。"""

    def __init__(self, root: Path, cfg: BgCfg, device_name: str = "Xiaomi Smart Band 10 Pro 16BD") -> None:
        self._root = root
        self._cfg = cfg.clone()
        self.cfg = cfg.clone()
        self._controller = SimpleNamespace(snapshot=lambda: SimpleNamespace(device_name=device_name))
        self.previewing = False

    @property
    def app_root(self) -> Path:
        return self._root

    @property
    def committed_cfg(self) -> BgCfg:
        return self._cfg

    def current_device_name(self) -> str:
        snap = self._controller.snapshot()
        return str(getattr(snap, "device_name", "") or "").strip()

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


def _make_dialog(qapp, tmp_path, cfg: BgCfg | None = None, device_name: str = "Xiaomi Smart Band 10 Pro 16BD"):
    cfg = cfg or BgCfg()
    win = _FakeWin(tmp_path, cfg, device_name=device_name)
    dlg = sd.SettingsDialog(None, win.cfg, win, tmp_path / "background.ini")
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    return dlg, win


def _scroll_to_bottom(dlg, qapp) -> None:
    dlg._scroll_y = max(0.0, dlg._content_bottom() - sd._BODY_BOTTOM + 8.0)
    dlg._clamp_scroll()
    dlg._invalidate()
    dlg._render_content_cache()
    qapp.processEvents()


def _hits(dlg, action: str):
    dlg._render_content_cache()
    return [(r, a, arg) for r, a, arg in dlg._hits if a == action]


def _body_point(dlg, content_pt: QPointF) -> QPoint:
    return QPoint(int(round(content_pt.x())), int(round(content_pt.y() - dlg._scroll_y)))


def _pix_diff(a: QImage, b: QImage) -> int:
    """采样像素的 RGB 绝对差之和，用来比较纹样可见度/不透明度强弱。"""
    total = 0
    for y in range(0, a.height(), 3):
        for x in range(0, a.width(), 3):
            ca, cb = QColor(a.pixel(x, y)), QColor(b.pixel(x, y))
            total += abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + abs(ca.blue() - cb.blue())
    return total


# ----------------------------------------------------------------------
# 配置
# ----------------------------------------------------------------------
def test_config_defaults_unchanged_and_new_fields_roundtrip(tmp_path):
    default = BgCfg()
    assert len(default.to_lines()) == 73
    text = "\n".join(default.to_lines())
    assert "devicename=" not in text and "devicecustom=" not in text
    assert "dotshow=" not in text and "dotcolor=" not in text
    assert "basestyle=" not in text and "baseopacity=" not in text

    cfg = BgCfg()
    cfg.device_name_custom = True
    cfg.device_name = ""  # 允许留白
    cfg.dot_show = False
    cfg.dot_color = "FFFFB02E"
    cfg.base_style = 5
    cfg.base_opacity = 77
    path = tmp_path / "background.ini"
    cfg.save(path)
    loaded = BgCfg.load(path)
    assert loaded.device_name_custom is True
    assert loaded.device_name == ""
    assert loaded.dot_show is False
    assert loaded.dot_color == "FFFFB02E"
    assert loaded.base_style == 5
    assert loaded.base_opacity == 77

    # 非法 / 越界值回退
    path.write_text("devicecustom=1\ndevicename=留空测试\ndotcolor=zzzz\nbasestyle=99\nbaseopacity=999\n", encoding="utf-8")
    bad = BgCfg.load(path)
    assert bad.device_name_custom is True and bad.device_name == "留空测试"
    assert bad.dot_color == "FF35D07F"
    assert bad.base_style == 5 and bad.base_opacity == 100

    cfg.reset_visual_defaults()
    assert cfg.device_name_custom is False and cfg.device_name == ""
    assert cfg.dot_show is True and cfg.dot_color == "FF35D07F"
    assert cfg.base_style == 0 and cfg.base_opacity == 30


# ----------------------------------------------------------------------
# 纹样绘制与背景集成
# ----------------------------------------------------------------------
def test_six_base_patterns_visible_and_opacity_managed(qapp):
    assert BASE_PATTERN_COUNT == 6
    assert len(set(BASE_PATTERN_NAMES)) == 6
    assert base_pattern_name(0) == "蜂巢网格" and base_pattern_name(99) == "蜂巢网格"

    base = QImage(220, 120, QImage.Format_ARGB32_Premultiplied)
    base.fill(QColor(8, 12, 28))
    for i in range(BASE_PATTERN_COUNT):
        img_full = base.copy()
        p = QPainter(img_full)
        paint_base_pattern(p, img_full.rect(), i, 1.0)
        p.end()
        img_zero = base.copy()
        p = QPainter(img_zero)
        paint_base_pattern(p, img_zero.rect(), i, 0.0)
        p.end()
        img_low = base.copy()
        p = QPainter(img_low)
        paint_base_pattern(p, img_low.rect(), i, 0.2)
        p.end()
        full_diff = _pix_diff(base, img_full)
        low_diff = _pix_diff(base, img_low)
        assert full_diff > 300, f"纹样 {i} 不可见"
        assert _pix_diff(base, img_zero) == 0
        assert 0 < low_diff < full_diff, f"纹样 {i} 不透明度未生效"

    # 越界样式回退蜂巢，不崩溃
    fallback = base.copy()
    p = QPainter(fallback)
    paint_base_pattern(p, fallback.rect(), 99, 0.5)
    p.end()
    assert _pix_diff(base, fallback) > 200


def test_background_pattern_overlay_and_cache_key(qapp, tmp_path):
    c_off = BgCfg()
    c_off.base_opacity = 0
    c_on = BgCfg()
    c_on.base_style = 0
    c_on.base_opacity = 60
    c_star = BgCfg()
    c_star.base_style = 5
    c_star.base_opacity = 60
    size = QSize(200, 100)
    off = render_background(size, c_off, root=tmp_path).toImage()
    on = render_background(size, c_on, root=tmp_path).toImage()
    star = render_background(size, c_star, root=tmp_path).toImage()
    assert _pix_diff(off, on) > 100
    assert _pix_diff(on, star) > 100

    # preview=True（设置页材质小卡）不叠底色纹样，避免干扰背景材质预览
    prev_off = render_background(QSize(94, 38), c_off, root=tmp_path, preview=True).toImage()
    c_prev = c_off.clone()
    c_prev.base_opacity = 90
    prev_on = render_background(QSize(94, 38), c_prev, root=tmp_path, preview=True).toImage()
    assert _pix_diff(prev_off, prev_on) == 0

    cache = BackgroundCache()
    a = cache.get(size, c_off, root=tmp_path)
    b = cache.get(size, c_off, root=tmp_path)
    c = cache.get(size, c_on, root=tmp_path)
    assert a is b
    assert c is not a
    assert cache.get(size, c_on, root=tmp_path) is c


def _region_diff(a: QImage, b: QImage, rect: QRect, step: int = 1) -> int:
    total = 0
    for y in range(max(0, rect.top()), min(a.height(), rect.bottom()), step):
        for x in range(max(0, rect.left()), min(a.width(), rect.right()), step):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            total += abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + abs(ca.blue() - cb.blue())
    return total


def test_curve_panel_box_is_masked_from_base_pattern(qapp, tmp_path):
    """底色纹样只能出现在心电图曲线框以外：框内保持独立 HUD 特效，不被纹样穿透。"""
    c = BgCfg()
    c.base_style = 0
    c.base_opacity = 80
    plain_cfg = BgCfg()
    plain_cfg.base_style = 0
    plain_cfg.base_opacity = 0
    size = QSize(WIDTH, HEIGHT_MAIN)

    masked = render_background(size, c, root=tmp_path, mask_curve=True).toImage()
    full = render_background(size, c, root=tmp_path, mask_curve=False).toImage()
    plain = render_background(size, plain_cfg, root=tmp_path, mask_curve=True).toImage()

    inside = CURVE_RECT.adjusted(4, 4, -4, -4).toAlignedRect()
    assert _region_diff(masked, plain, inside, 2) == 0       # 曲线框内没有纹样
    assert _region_diff(full, plain, inside, 2) > 0          # 未屏蔽时框内原本会有纹样
    top = QRect(20, 20, 280, 55)
    bottom = QRect(20, int(CURVE_RECT.bottom()) + 2, 280, 6)
    left = QRect(0, 84, 7, 48)
    assert _region_diff(masked, plain, top, 2) > 0           # 框外上方正常显示纹样
    assert _region_diff(masked, plain, bottom, 1) > 0        # 框外底部窄条也保留纹样
    assert _region_diff(masked, plain, left, 1) > 0          # 框外左侧窄条也保留纹样

    # 设备选择面板高度（292）没有曲线框，不挖洞
    pc = render_background(QSize(WIDTH, HEIGHT_PANEL), c, root=tmp_path, mask_curve=True).toImage()
    pp = render_background(QSize(WIDTH, HEIGHT_PANEL), plain_cfg, root=tmp_path, mask_curve=True).toImage()
    assert _region_diff(pc, pp, inside, 2) > 0

    # 背景缓存必须按 mask_curve 区分，避免已连接/未连接串用同一张底图
    assert BackgroundCache._key_of(size, c, tmp_path, True) != BackgroundCache._key_of(size, c, tmp_path, False)
    cache = BackgroundCache()
    a = cache.get(size, c, root=tmp_path, mask_curve=True)
    b = cache.get(size, c, root=tmp_path, mask_curve=False)
    assert a is not b
    assert _region_diff(a.toImage(), b.toImage(), inside, 2) > 0
    assert cache.get(size, c, root=tmp_path, mask_curve=False) is b

    # 5 档缩略图 / 预览渲染（已连接态）走同一屏蔽逻辑
    p_on = render_state_preview(c, 110, root=tmp_path).toImage()
    p_off = render_state_preview(plain_cfg, 110, root=tmp_path).toImage()
    inner = QRect(int(CURVE_RECT.x()) + 6, int(CURVE_RECT.y()) + 6,
                  int(CURVE_RECT.width()) - 12, int(CURVE_RECT.height()) - 12)
    assert _region_diff(p_on, p_off, inner, 2) == 0
    assert _region_diff(p_on, p_off, QRect(20, 25, 280, 45), 2) > 0


# ----------------------------------------------------------------------
# 设备名称解析 + 状态圆点
# ----------------------------------------------------------------------
def test_device_display_name_and_dot_paint(qapp):
    cfg = BgCfg()
    assert resolve_device_display_name(cfg, "Xiaomi Smart Band 10 Pro 16BD") == "Xiaomi Smart Band 10 Pro 16BD"
    assert resolve_device_display_name(cfg, "") == "心率设备"
    cfg.device_name_custom = True
    cfg.device_name = ""
    assert resolve_device_display_name(cfg, "Xiaomi Smart Band 10 Pro 16BD") == ""
    cfg.device_name = "我的手环"
    assert resolve_device_display_name(cfg, "Xiaomi Smart Band 10 Pro 16BD") == "我的手环"

    def center_pixel(*, show=True, dot_col=None, connected=True):
        img = QImage(240, 30, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor(0, 0, 0, 0))
        p = QPainter(img)
        paint_status(p, connected, False, "", dot_show=show, dot_color=dot_col)
        p.end()
        return img.pixelColor(15, 12)

    default_dot = center_pixel()
    assert default_dot.green() > default_dot.red()
    orange_dot = center_pixel(dot_col=qcolor("FFFFB02E"))
    assert orange_dot.red() > 200 and orange_dot.green() > 120 and orange_dot.blue() < 120
    hidden = center_pixel(show=False, dot_col=qcolor("FFFFB02E"))
    assert hidden.alpha() == 0
    # 未连接时仍按原版灰点（busy=False），不被自定义颜色覆盖
    disconnected = center_pixel(dot_col=qcolor("FFFFB02E"), connected=False)
    assert abs(disconnected.red() - 88) < 25 and abs(disconnected.green() - 96) < 25 and abs(disconnected.blue() - 116) < 25


# ----------------------------------------------------------------------
# 设置页：设备名称分区 / 圆点 / 五档缩略图
# ----------------------------------------------------------------------
def test_settings_device_name_edit_dot_and_real_name_previews(qapp, tmp_path):
    dlg, win = _make_dialog(qapp, tmp_path)
    _scroll_to_bottom(dlg, qapp)
    dlg._sync_dev_edit(force_text=True)
    dlg._sync_dev_edit_geometry()
    qapp.processEvents()

    # 不再按背景材质硬编码：编辑框与 5 档缩略图 provider 都取真实设备名，且不截断
    assert dlg._actual_device_name() == "Xiaomi Smart Band 10 Pro 16BD"
    assert dlg._dev_edit.text() == "Xiaomi Smart Band 10 Pro 16BD"
    assert dlg._dev_edit.isVisible()
    assert dlg._dev_edit.geometry().width() == 300
    assert dlg._tier_preview_cache._device_name() == "Xiaomi Smart Band 10 Pro 16BD"
    # 设备名称分区无齿轮入口；底色样式分区有齿轮
    gear_ids = sorted(int(arg) for _r, _a, arg in _hits(dlg, "gear"))
    assert gear_ids == [0, 1, 2, 3, 4, 6, 7]
    assert len(_hits(dlg, "dot_show")) == 1
    assert len(_hits(dlg, "dotcolor")) == 6
    assert len(_hits(dlg, "dotcustom")) == 1

    # 五档缩略图 key 随真实设备名 / 自定义名称 / 圆点配置变化
    c0 = dlg.cfg.clone()
    k_actual = state_preview_key(c0, 120, tmp_path, "Xiaomi Smart Band 10 Pro 16BD")
    k_other = state_preview_key(c0, 120, tmp_path, "Other Band")
    assert k_actual != k_other

    # 用户清空名称：允许留白，仍保留圆点；主窗预览立即收到空白自定义名
    edit = dlg._dev_edit
    edit.setFocus()
    edit.selectAll()
    QTest.keyClick(edit, Qt.Key_Backspace)
    qapp.processEvents()
    assert dlg.cfg.device_name_custom is True
    assert dlg.cfg.device_name == ""
    assert dlg._display_device_name() == ""
    assert win.cfg.device_name_custom is True and win.cfg.device_name == ""
    assert edit.isVisible() and edit.text() == ""

    # 输入自定义名称
    QTest.keyClicks(edit, "MyBand")
    qapp.processEvents()
    assert dlg.cfg.device_name == "MyBand"
    assert dlg._display_device_name() == "MyBand"
    assert win.cfg.device_name == "MyBand"
    assert edit.text() == "MyBand"

    # 圆点显隐开关
    dlg._activate("dot_show", None)
    assert dlg.cfg.dot_show is False and win.cfg.dot_show is False
    dlg._activate("dot_show", None)
    assert dlg.cfg.dot_show is True and win.cfg.dot_show is True

    # 点击预设色点（青色）
    hit = next((r, arg) for r, _a, arg in _hits(dlg, "dotcolor") if arg == "FF38E8FF")
    r, arg = hit
    pt = _body_point(dlg, r.center())
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, pt)
    qapp.processEvents()
    assert dlg.cfg.dot_color == "FF38E8FF" and win.cfg.dot_color == "FF38E8FF"

    # 自选颜色（走统一取色器回调）
    dlg.pick_color = lambda old, on_preview=None: (on_preview(qcolor("FF12C8A0")), "FF12C8A0")[1]
    dlg._activate("dotcustom", None)
    qapp.processEvents()
    assert dlg.cfg.dot_color == "FF12C8A0" and win.cfg.dot_color == "FF12C8A0"

    # 恢复默认：名称回到跟随实际设备，圆点颜色/显隐复位
    dlg._restore_defaults()
    qapp.processEvents()
    assert dlg.cfg.device_name_custom is False
    assert dlg.cfg.dot_show is True and dlg.cfg.dot_color == "FF35D07F"
    dlg._sync_dev_edit(force_text=True)
    assert dlg._dev_edit.text() == "Xiaomi Smart Band 10 Pro 16BD"

    # 真实设备切换后：跟随模式的编辑框 / 5 档缩略图 provider 同步刷新
    win._controller = SimpleNamespace(snapshot=lambda: SimpleNamespace(device_name="New Band 9"))
    dlg.repaint()
    qapp.processEvents()
    assert dlg._dev_edit.text() == "New Band 9"
    assert dlg._tier_preview_cache._device_name() == "New Band 9"

    dlg.reject()
    win.end_preview()
    qapp.processEvents()


# ----------------------------------------------------------------------
# 设置页：底色样式分区 / 独立窗 / 单子窗规则
# ----------------------------------------------------------------------
def test_settings_base_pattern_section_slider_cards_and_child_dialog(qapp, tmp_path):
    dlg, win = _make_dialog(qapp, tmp_path)
    L = dlg._layout()
    # 新增第十个「辅助窗口外观」分区后页面更长：精确滚动到底色样式分区再点击卡片
    dlg._scroll_y = max(0.0, float(L["bp_title"]) - sd._BODY_TOP - 12.0)
    dlg._clamp_scroll()
    dlg._invalidate()
    dlg._render_content_cache()
    qapp.processEvents()
    assert L["bp_title"] < L["puppet_title"]  # 底色样式位于声波律动下方、提线木偶上方
    assert L["sw_title"] < L["bp_title"]
    assert L["puppet_title"] < L["dev_title"]

    cards = _hits(dlg, "basestyle")
    assert len(cards) == 6
    assert _hits(dlg, "bp_opacity")
    # 点击第 4 张卡（idx=3 菱形晶格）
    r3 = next(r for r, _a, arg in cards if int(arg) == 3)
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _body_point(dlg, r3.center()))
    qapp.processEvents()
    assert dlg.cfg.base_style == 3 and win.cfg.base_style == 3

    # 不透明度滑杆：按下定位到 72%
    tr = dlg._bp_track_rect(L)
    pt72 = _body_point(dlg, QPointF(tr.x() + tr.width() * 0.72, tr.center().y()))
    assert sd._BODY_TOP <= pt72.y() <= sd._BODY_BOTTOM
    QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, pt72)
    qapp.processEvents()
    assert dlg.cfg.base_opacity == 72 and win.cfg.base_opacity == 72
    assert dlg._bp_dragging is True
    # 拖动过程中按 x 继续更新
    dlg._set_bp_opacity_from_x(tr.x() + tr.width() * 0.15)
    assert dlg.cfg.base_opacity == 15 and win.cfg.base_opacity == 15
    QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, pt72)
    qapp.processEvents()
    assert dlg._bp_dragging is False

    # 齿轮 idx7 打开独立底色样式设置窗
    gear = next(r for r, _a, arg in _hits(dlg, "gear") if int(arg) == 7)
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, _body_point(dlg, gear.center()))
    qapp.processEvents()
    assert isinstance(dlg._module_dialogs.get(7), bpd.BasePatternSettingsDialog)
    bd = dlg._module_dialogs[7]
    assert bd.isVisible()

    # 子窗打开时父页锁住：设备名称编辑框隐藏、不能再打开其他设置窗
    assert dlg._has_open_child() is True
    assert dlg._dev_edit.isVisible() is False
    dlg._open_module_settings(6)
    qapp.processEvents()
    assert set(dlg._module_dialogs.keys()) == {7}
    assert dlg._guard_child_open() is True

    # 独立窗：卡片 / 滑杆 / 关闭
    assert bd._hit_test(bpd.card_rect(4).center()) == 14
    QTest.mouseClick(bd, Qt.LeftButton, Qt.NoModifier, bpd.card_rect(4).center().toPoint())
    qapp.processEvents()
    assert dlg.cfg.base_style == 4 and win.cfg.base_style == 4 and bd.style() == 4
    track = bpd.slider_track_rect()
    p_mid = QPoint(int(track.x() + track.width() * 0.5), int(track.center().y()))
    QTest.mousePress(bd, Qt.LeftButton, Qt.NoModifier, p_mid)
    qapp.processEvents()
    assert 48 <= dlg.cfg.base_opacity <= 52 and bd.opacity_pct() == dlg.cfg.base_opacity
    assert win.cfg.base_opacity == dlg.cfg.base_opacity
    QTest.mouseRelease(bd, Qt.LeftButton, Qt.NoModifier, p_mid)
    assert not bd.grab().isNull()
    QTest.mouseClick(bd, Qt.LeftButton, Qt.NoModifier, bpd.close_rect().center().toPoint())
    qapp.processEvents()
    assert not bd.isVisible()
    assert 7 not in dlg._module_dialogs
    assert dlg._has_open_child() is False

    # 子窗关闭后父页恢复可操作，编辑框重新显示；另一个设置窗可打开（仍保持同时只开一个）
    dlg._sync_dev_edit_geometry()
    qapp.processEvents()
    assert dlg._dev_edit.isVisible() is True
    dlg._open_module_settings(6)
    qapp.processEvents()
    assert set(dlg._module_dialogs.keys()) == {6}
    dlg._close_module_dialogs()
    qapp.processEvents()
    assert not dlg._module_dialogs

    # 独立窗直接命中区：关闭 99 / 滑杆 2 / 卡片 10+i
    assert bpd.BasePatternSettingsDialog(None, cfg=BgCfg())._hit_test(bpd.close_rect().center()) == 99

    dlg.reject()
    win.end_preview()
    qapp.processEvents()