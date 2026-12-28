"""霓虹光谱 · 数字特效：配置/预设、6 种样式绘制、13 项参数、设置页交互与主界面接入。"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from heartwidget.config import digit_fx as dfx  # noqa: E402
from heartwidget.config.presets import (  # noqa: E402
    MODULE_FONT,
    apply_preset,
    preset_summary,
    save_preset,
)
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.painters.digit_effects import paint_digits_preview  # noqa: E402
from heartwidget.ui.painters.scene_preview import render_state_preview, state_preview_key  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _img_bytes(img: QImage) -> bytes:
    return bytes(img.constBits())


def _render_preview(cfg: BgCfg, *, style: int | None = None, on: bool | None = None,
                    t: float = 0.85, text: str = "128", size=(420, 130)) -> QImage:
    w, h = size
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(6, 10, 24, 255))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform, True)
    paint_digits_preview(p, QRectF(8.0, 6.0, w - 16.0, h - 12.0), text, cfg, t,
                         style_override=style, on_override=on)
    p.end()
    return img


def test_digit_fx_config_defaults_roundtrip_clamp_and_reset(tmp_path):
    cfg = BgCfg()
    assert len(cfg.to_lines()) == 73  # 默认不写扩展键，保持 C# 键集合兼容
    assert cfg.digit_fx_on is True and cfg.digit_fx_style == 0
    assert not any(line.startswith("dfx") for line in cfg.to_lines())
    for spec in dfx.DIGIT_FX_PARAMS:
        assert getattr(cfg, spec.attr) == spec.default

    # 全部字段改非默认后保存/加载完整还原
    cfg.digit_fx_on = False
    cfg.digit_fx_style = 5
    for i, spec in enumerate(dfx.DIGIT_FX_PARAMS):
        val = spec.lo if i % 3 == 0 else (spec.hi if i % 3 == 1 else spec.default + 1)
        val = max(spec.lo, min(spec.hi, val))
        setattr(cfg, spec.attr, val)
    lines = cfg.to_lines()
    assert any(line == "dfxon=0" for line in lines)
    assert any(line == "dfxstyle=5" for line in lines)
    p = tmp_path / "background.ini"
    cfg.save(p)
    loaded = BgCfg.load(p)
    assert loaded.digit_fx_on is False and loaded.digit_fx_style == 5
    for spec in dfx.DIGIT_FX_PARAMS:
        assert getattr(loaded, spec.attr) == getattr(cfg, spec.attr)

    # 越界值夹紧
    p.write_text("dfxstyle=99\ndfxopacity=-5\ndfxspeed=999\ndfxon=0\n", encoding="utf-8")
    bad = BgCfg.load(p)
    assert bad.digit_fx_style == 7
    assert bad.digit_fx_opacity == 0
    assert bad.digit_fx_speed == 300
    assert bad.digit_fx_on is False

    cfg.reset_visual_defaults()
    assert cfg.digit_fx_on is True and cfg.digit_fx_style == 0
    for spec in dfx.DIGIT_FX_PARAMS:
        assert getattr(cfg, spec.attr) == spec.default


def test_digit_fx_preset_encode_decode_and_legacy_compat(tmp_path):
    cfg = BgCfg()
    cfg.digit_fx_on = True
    cfg.digit_fx_style = 3
    cfg.digit_fx_opacity = 61
    cfg.digit_fx_hue = 210
    cfg.digit_fx_angle = 120
    cfg.digit_fx_speed = 175
    raw = dfx.encode_digit_fx(cfg)
    assert raw.startswith("v1:")
    vals = dfx.decode_digit_fx_values(raw)
    assert vals is not None and vals["digit_fx_style"] == 3 and vals["digit_fx_hue"] == 210
    assert dfx.decode_digit_fx_values("garbage") is None
    assert dfx.decode_digit_fx_values("v1:1,2") is None

    assert save_preset(cfg, MODULE_FONT, 1)
    assert cfg.fntp_fx[1].startswith("v1:")
    assert "镭射扫描" in preset_summary(cfg, MODULE_FONT, 1)
    ini = tmp_path / "background.ini"
    cfg.save(ini)
    assert "fntp1fx=v1:" in ini.read_text(encoding="utf-8")
    disk = BgCfg.load(ini)
    assert disk.fntp_fx[1] == cfg.fntp_fx[1]
    assert preset_summary(disk, MODULE_FONT, 1) == preset_summary(cfg, MODULE_FONT, 1)
    cfg.digit_fx_on = False
    cfg.digit_fx_style = 0
    cfg.digit_fx_opacity = 100
    cfg.digit_fx_hue = 0
    cfg.digit_fx_angle = 35
    cfg.digit_fx_speed = 100
    assert apply_preset(cfg, MODULE_FONT, 1)
    assert (cfg.digit_fx_on, cfg.digit_fx_style, cfg.digit_fx_opacity,
            cfg.digit_fx_hue, cfg.digit_fx_angle, cfg.digit_fx_speed) == (True, 3, 61, 210, 120, 175)

    # 旧版预设没有 fntp_fx：摘要不带特效段，应用时不覆盖当前特效设置
    legacy = BgCfg()
    legacy.fntp_on[2] = True
    legacy.fntp_c1[2] = "FF112233"
    legacy.fntp_c2[2] = "FF445566"
    legacy.fntp_style[2] = 2
    assert "特效" not in preset_summary(legacy, MODULE_FONT, 2)
    legacy.digit_fx_on = False
    legacy.digit_fx_style = 4
    assert apply_preset(legacy, MODULE_FONT, 2)
    assert legacy.fontstyle == 2
    assert legacy.digit_fx_on is False and legacy.digit_fx_style == 4
    # 新预设保存时若特效总开关关闭，摘要明确标注「特效关」
    off_cfg = BgCfg()
    off_cfg.digit_fx_on = False
    assert save_preset(off_cfg, MODULE_FONT, 0)
    assert "特效关" in preset_summary(off_cfg, MODULE_FONT, 0)


def test_six_digit_fx_styles_render_distinct_and_all_parameters_change_visual(qapp):
    base_cfg = BgCfg()
    off_img = _render_preview(base_cfg, on=False, t=0.85)
    style_imgs = []
    for i in range(dfx.DIGIT_FX_COUNT):
        cfg = BgCfg()
        cfg.digit_fx_style = i
        cfg.digit_fx_on = True
        img = _render_preview(cfg, t=0.85)
        assert _img_bytes(img) != _img_bytes(off_img), f"style {i} must differ from no-effect"
        style_imgs.append(img)
    for i in range(dfx.DIGIT_FX_COUNT):
        for j in range(i + 1, dfx.DIGIT_FX_COUNT):
            assert _img_bytes(style_imgs[i]) != _img_bytes(style_imgs[j]), f"style {i} vs {j}"

    # 13 项参数逐一改动：都应真实改变画面（不只看配置值）
    probe = {
        "digit_fx_digit_opacity": 35,
        "digit_fx_opacity": 30,
        "digit_fx_strength": 35,
        "digit_fx_contrast": 165,
        "digit_fx_brightness": 150,
        "digit_fx_saturation": 35,
        "digit_fx_hue": 140,
        "digit_fx_glow": 15,
        "digit_fx_spread": 100,
        "digit_fx_softness": 95,
        "digit_fx_band": 100,
        "digit_fx_angle": 100,
        "digit_fx_speed": 260,
    }
    assert set(probe) == {p.attr for p in dfx.DIGIT_FX_PARAMS}
    base = BgCfg()
    base.digit_fx_style = 0  # 流光掠影：光带 / 光晕 / 调色都最敏感
    base_bytes = _img_bytes(_render_preview(base, t=0.35))
    for attr, val in probe.items():
        cfg = base.clone()
        setattr(cfg, attr, val)
        changed = _img_bytes(_render_preview(cfg, t=0.35))
        assert changed != base_bytes, f"{attr} 改动未影响渲染"


def test_scene_preview_key_and_main_digits_include_digit_fx(qapp):
    cfg = BgCfg()
    key0 = state_preview_key(cfg, 128)
    cfg.digit_fx_style = 2
    key1 = state_preview_key(cfg, 128)
    cfg.digit_fx_contrast = 150
    key2 = state_preview_key(cfg, 128)
    cfg.digit_fx_on = False
    key3 = state_preview_key(cfg, 128)
    assert len({key0, key1, key2, key3}) == 4

    a = render_state_preview(BgCfg(), 128, t=1.25, music_playing=True).toImage()
    b_cfg = BgCfg()
    b_cfg.digit_fx_style = 5
    b = render_state_preview(b_cfg, 128, t=1.25, music_playing=True).toImage()
    c_cfg = BgCfg()
    c_cfg.digit_fx_on = False
    c = render_state_preview(c_cfg, 128, t=1.25, music_playing=True).toImage()
    assert _img_bytes(a) != _img_bytes(b)
    assert _img_bytes(a) != _img_bytes(c)


class _FakeWin:
    def __init__(self, cfg: BgCfg):
        self._root = None
        self.cfg = cfg.clone()
        self._cfg = cfg.clone()
        self._controller = SimpleNamespace(snapshot=lambda: SimpleNamespace(device_name="Xiaomi Smart Band 10 Pro"))
        self.preview_updates = 0

    @property
    def app_root(self):
        return self._root

    @property
    def committed_cfg(self):
        return self._cfg

    def current_device_name(self) -> str:
        snap = self._controller.snapshot()
        return str(getattr(snap, "device_name", "") or "").strip()

    def begin_preview(self, cfg): self.cfg = cfg.clone()
    def set_preview_zone(self, z): self.zone = z
    def update_preview(self, cfg):
        self.cfg = cfg.clone()
        self.preview_updates += 1
    def toggle_preview(self, on): self.previewing = bool(on)
    def end_preview(self): self.previewing = False
    def apply_config(self, cfg): self.cfg = cfg.clone()


def _click_hit(dlg, qapp, action: str, arg=None, *, y_offset: float = 90.0):
    """把目标命中区滚动到视口内并真实鼠标点击其中心。"""
    from heartwidget.ui.dialogs.settings_dialog import _BODY_BOTTOM, _BODY_TOP
    dlg._invalidate()
    dlg._render_content_cache()
    hit = None
    for rect, act, a in dlg._hits:
        if act == action and (arg is None or a == arg):
            hit = rect
            break
    assert hit is not None, f"未找到命中区 {action}/{arg}"
    dlg._scroll_y = max(0.0, hit.center().y() - y_offset)
    dlg._clamp_scroll()
    pos = QPointF(hit.center().x(), hit.center().y() - dlg._scroll_y)
    assert _BODY_TOP < pos.y() < _BODY_BOTTOM, pos
    QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, pos.toPoint())
    qapp.processEvents()
    return hit


def test_digit_fx_settings_ui_hits_toggle_cards_sliders_and_dynamic_preview(qapp, tmp_path):
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    cfg = BgCfg()
    win = _FakeWin(cfg)
    dlg = SettingsDialog(None, cfg, win, tmp_path / "background.ini")
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    L = dlg._layout()
    for key in ("fx_title", "fx_toggle", "fx_preview", "fx_cards", "fx_params_end"):
        assert key in L
    assert L["fx_params_end"] > L["fx_params"] > L["fx_cards"] > L["fx_preview"] > L["fx_toggle"] > L["fx_title"]

    dlg._invalidate()
    dlg._render_content_cache()
    fxstyles = [(a, r) for r, act, a in dlg._hits if act == "fxstyle"]
    fxparams = [(a, r) for r, act, a in dlg._hits if act == "fxparam"]
    visible_styles = sorted(a for a, _ in fxstyles)
    assert visible_styles == [0, 1, 2]  # 单行滑轨默认显示前 3 张
    assert all(0 <= a < dfx.DIGIT_FX_COUNT for a in visible_styles)
    assert [a for a, _ in fxparams] == [p.attr for p in dfx.DIGIT_FX_PARAMS]
    assert any(act == "fx_toggle" for _r, act, _a in dlg._hits)
    assert any(act == "fxhbar" for _r, act, _a in dlg._hits)

    # 样式卡：点击第 3 张（idx=2 霓虹呼吸）选中并自动开启
    before = win.preview_updates
    _click_hit(dlg, qapp, "fxstyle", 2)
    assert dlg.cfg.digit_fx_style == 2 and dlg.cfg.digit_fx_on is True
    assert win.preview_updates > before

    # 总开关：点一次关闭、再点一次开启
    _click_hit(dlg, qapp, "fx_toggle")
    assert dlg.cfg.digit_fx_on is False
    _click_hit(dlg, qapp, "fx_toggle")
    assert dlg.cfg.digit_fx_on is True

    # 点选样式卡时即使总开关关着也会启用
    dlg.cfg.digit_fx_on = False
    _click_hit(dlg, qapp, "fxstyle", 1)
    assert dlg.cfg.digit_fx_style == 1 and dlg.cfg.digit_fx_on is True

    # 参数滑杆：点击中点（色相偏移 -> 180°）
    _click_hit(dlg, qapp, "fxparam", "digit_fx_hue", y_offset=160.0)
    assert dlg.cfg.digit_fx_hue == 180

    # 拖动滑杆：从当前位置拖到 3/4 处（动画速度 10..300 → 228 左右）
    hit = _click_hit(dlg, qapp, "fxparam", "digit_fx_speed", y_offset=160.0)
    y = hit.center().y() - dlg._scroll_y
    x0 = hit.x() + hit.width() * 0.5
    QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(x0, y).toPoint())
    QTest.mouseMove(dlg, QPointF(hit.x() + hit.width() * 0.75, y).toPoint())
    QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(hit.x() + hit.width() * 0.75, y).toPoint())
    qapp.processEvents()
    assert 200 <= dlg.cfg.digit_fx_speed <= 250

    # 实时预览与样式卡区域动态绘制 / 定时器 tick 均不报错
    dlg._scroll_y = max(0.0, L["fx_title"] - 70.0)
    dlg._clamp_scroll()
    dlg._invalidate()
    qapp.processEvents()
    pix = dlg.grab()
    assert not pix.isNull() and pix.width() == 620 and pix.height() == 860
    dlg._folded[6] = True
    dlg._tick_wave()
    dlg._folded[6] = False
    dlg._tick_wave()
    dlg.close()
    qapp.processEvents()


def test_erosion_digit_fx_styles_render_distinct_with_red_black_identity(qapp):
    assert dfx.DIGIT_FX_COUNT == 8
    assert dfx.DIGIT_FX_NAMES[6:] == ("赛博侵蚀", "黑红侵蚀")
    assert "侵蚀" in dfx.DIGIT_FX_DESCS[6] and "侵蚀" in dfx.DIGIT_FX_DESCS[7]
    off = _img_bytes(_render_preview(BgCfg(), on=False, t=0.85))
    imgs = {}
    for i in (5, 6, 7):
        cfg = BgCfg()
        cfg.digit_fx_style = i
        cfg.digit_fx_on = True
        imgs[i] = _render_preview(cfg, t=0.85)
        assert _img_bytes(imgs[i]) != off
    assert _img_bytes(imgs[6]) != _img_bytes(imgs[5])
    assert _img_bytes(imgs[7]) != _img_bytes(imgs[5])
    assert _img_bytes(imgs[6]) != _img_bytes(imgs[7])

    def _count(img: QImage, pred) -> int:
        n = 0
        for y in range(0, img.height(), 2):
            for x in range(0, img.width(), 2):
                c = QColor.fromRgba(img.pixel(x, y))
                if pred(c):
                    n += 1
        return n

    # 赛博侵蚀：红 / 青故障色同时出现
    img6 = imgs[6]
    red6 = _count(img6, lambda c: c.red() > 90 and c.red() > c.green() + 35)
    cyan6 = _count(img6, lambda c: c.blue() > 90 and c.blue() > c.red() + 35 and c.green() > c.red() + 25)
    assert red6 > 40 and cyan6 > 40, (red6, cyan6)
    # 黑红侵蚀：明显偏猩红 / 暗红，而不是青蓝
    img7 = imgs[7]
    red7 = _count(img7, lambda c: c.red() > 65 and c.red() > c.green() + 28 and c.red() > c.blue() + 14)
    cyan7 = _count(img7, lambda c: c.blue() > 80 and c.blue() > c.red() + 35)
    assert red7 > 120, red7
    assert red7 > cyan7 * 4 + 20, (red7, cyan7)
    # 两套新样式在不同时间相位也有动态变化
    cfg6 = BgCfg()
    cfg6.digit_fx_style = 6
    a6 = _img_bytes(_render_preview(cfg6, t=0.15))
    b6 = _img_bytes(_render_preview(cfg6, t=1.35))
    assert a6 != b6


def test_digit_fx_horizontal_slider_reveals_and_selects_last_two_styles(qapp, tmp_path):
    from heartwidget.ui.dialogs import settings_dialog as sd
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    cfg = BgCfg()
    assert cfg.digit_fx_style == 0
    win = _FakeWin(cfg)
    dlg = SettingsDialog(None, cfg, win, tmp_path / "background.ini")
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    assert sd._FX_SCROLL_MAX > 0

    def _visible_to_fx_hbar():
        L = dlg._layout()
        dlg._invalidate()
        dlg._render_content_cache()
        hit = next((r for r, a, _i in dlg._hits if a == "fxhbar"), None)
        assert hit is not None
        dlg._scroll_y = max(0.0, hit.center().y() - 120.0)
        dlg._clamp_scroll()
        return L, hit

    L, hbar = _visible_to_fx_hbar()
    thumb = dlg._fx_scroll_thumb(L)
    y_view = thumb.center().y() - dlg._scroll_y
    assert sd._BODY_TOP < y_view < sd._BODY_BOTTOM
    x0 = thumb.center().x()
    # 拖动下方滑动框往右滑到底
    QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(x0, y_view).toPoint())
    QTest.mouseMove(dlg, QPointF(hbar.right() - 2.0, y_view).toPoint())
    QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(hbar.right() - 2.0, y_view).toPoint())
    qapp.processEvents()
    assert dlg._fx_scroll_x > sd._FX_SCROLL_MAX * 0.85
    # 滑到最右后，最后两张新样式卡可见且可点击选择
    dlg._invalidate()
    dlg._render_content_cache()
    vis_styles = sorted(a for _r, act, a in dlg._hits if act == "fxstyle")
    assert 6 in vis_styles and 7 in vis_styles
    assert 0 not in vis_styles
    before = win.preview_updates
    _click_hit(dlg, qapp, "fxstyle", 7)
    assert dlg.cfg.digit_fx_style == 7 and dlg.cfg.digit_fx_on is True
    assert win.preview_updates > before
    # 保存到 ini 后重新打开可正确恢复新样式
    dlg.cfg.digit_fx_style = 6
    dlg.cfg.save(tmp_path / "background.ini")
    assert BgCfg.load(tmp_path / "background.ini").digit_fx_style == 6
    dlg.close()
    qapp.processEvents()


def test_background_gradient_angle_drag_and_bg_opacity_slider(qapp, tmp_path):
    from PySide6.QtCore import QSize
    from heartwidget.ui.dialogs import settings_dialog as sd
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog
    from heartwidget.ui.painters.background import render_background

    # 配置持久化与默认保持兼容
    cfg = BgCfg()
    assert cfg.bg_opacity == 100
    lines = cfg.to_lines()
    assert not any(line.startswith("bgopacity=") for line in lines)
    cfg.bg_opacity = 42
    assert "bgopacity=42" in cfg.to_lines()
    assert "bgopacity=42" in cfg.to_full_lines()
    assert BgCfg.from_lines("\n".join(cfg.to_lines())).bg_opacity == 42
    cfg.reset_visual_defaults()
    assert cfg.bg_opacity == 100

    # 不透明度真实影响背景渲染像素 alpha
    c100 = BgCfg()
    c100.bg_opacity = 100
    c40 = BgCfg()
    c40.bg_opacity = 40
    img100 = render_background(QSize(320, 140), c100).toImage()
    img40 = render_background(QSize(320, 140), c40).toImage()
    a100 = img100.pixelColor(160, 70).alpha()
    a40 = img40.pixelColor(160, 70).alpha()
    assert a100 > 240 and 0 < a40 < a100

    work = BgCfg()
    work.mode = "gradient"
    win = _FakeWin(work)
    dlg = SettingsDialog(None, work, win, tmp_path / "background.ini")
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    dlg._invalidate()
    dlg._render_content_cache()

    def _hit(action: str):
        L = dlg._layout()
        hit = next((r for r, a, _i in dlg._hits if a == action), None)
        assert hit is not None, action
        dlg._scroll_y = max(0.0, hit.center().y() - 130.0)
        dlg._clamp_scroll()
        y = hit.center().y() - dlg._scroll_y
        assert sd._BODY_TOP < y < sd._BODY_BOTTOM
        return hit, y

    # 渐变角度：不仅点击，按住拖动也连续更新
    ang_hit, y = _hit("bgangle")
    QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(100.0, y).toPoint())
    qapp.processEvents()
    a0 = dlg.cfg.angle
    QTest.mouseMove(dlg, QPointF(300.0, y).toPoint())
    qapp.processEvents()
    a1 = dlg.cfg.angle
    QTest.mouseMove(dlg, QPointF(500.0, y).toPoint())
    qapp.processEvents()
    a2 = dlg.cfg.angle
    QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(500.0, y).toPoint())
    qapp.processEvents()
    assert a0 < a1 < a2, (a0, a1, a2)
    assert abs(a2 - round((500.0 - 30.0) / 560.0 * 360.0)) <= 1

    # 渐变模式：新增背景不透明度滑杆，可点击也可拖动
    dlg._invalidate()
    dlg._render_content_cache()
    op_hit, y = _hit("bgopacity")
    QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(310.0, y).toPoint())
    QTest.mouseMove(dlg, QPointF(198.0, y).toPoint())
    QTest.mouseMove(dlg, QPointF(58.0, y).toPoint())
    QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(58.0, y).toPoint())
    qapp.processEvents()
    assert 0 < dlg.cfg.bg_opacity < 20, dlg.cfg.bg_opacity

    # 背景色模式：同样有背景不透明度滑杆并支持拖动
    dlg._activate("bgmode", "color")
    qapp.processEvents()
    dlg._invalidate()
    dlg._render_content_cache()
    op_hit2, y2 = _hit("bgopacity")
    QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(60.0, y2).toPoint())
    QTest.mouseMove(dlg, QPointF(310.0, y2).toPoint())
    QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(310.0, y2).toPoint())
    qapp.processEvents()
    assert 40 <= dlg.cfg.bg_opacity <= 55, dlg.cfg.bg_opacity
    assert not dlg.grab().isNull()
    dlg.close()
    qapp.processEvents()