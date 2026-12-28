"""3D 心脏替换（灵魂同步率设置窗）+ 配色/动态轨迹/发光特效/渐变 + 配置持久化测试。"""

from __future__ import annotations

import json
import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QDialog  # noqa: E402

from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui.dialogs.module_settings_dialog import ModuleSettingsDialog  # noqa: E402
from heartwidget.ui.dialogs.settings_dialog import SettingsDialog  # noqa: E402
from heartwidget.ui.dialogs.soul_sync_dialog import (  # noqa: E402
    _AUTO_CHIP,
    _BTN_PICK,
    _BTN_RESET,
    _BTN_TOGGLE,
    _COLOR_CHIPS,
    _COLOR_CHIP_GRAD,
    _COLOR_CHIP_SOLID,
    _CUSTOM_CHIP,
    _FX_CARD_ITEMS,
    _GRAD_ANGLE_HIT,
    _GRAD_CARDS,
    _GRAD_TRACK,
    _MOTION_CARD_ITEMS,
    _ROW_BTNS,
    SoulSyncSettingsDialog,
    soul_close_rect,
)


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
        self.updates = 0

    @property
    def app_root(self) -> Path:
        return self._root

    @property
    def committed_cfg(self) -> BgCfg:
        return self._cfg

    def begin_preview(self, cfg: BgCfg) -> None:
        self._preview_cfg = cfg.clone()

    def set_preview_zone(self, zone: int) -> None:
        self.zone = int(zone)

    def update_preview(self, cfg: BgCfg) -> None:
        self.updates += 1
        self._preview_cfg = cfg.clone()
        self.cfg = cfg.clone()

    def toggle_preview(self, enabled: bool) -> None:
        self.previewing = bool(enabled)

    def end_preview(self) -> None:
        self._preview_cfg = None

    def apply_config(self, cfg: BgCfg) -> None:
        self._cfg = cfg.clone()
        self.cfg = cfg.clone()


def _glb_triangle(path: Path) -> Path:
    pos = struct.pack("<9f", 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 4.0, 0.0)
    idx = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"
    bin_data = pos + idx
    gltf = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
            {"buffer": 0, "byteOffset": len(pos), "byteLength": 6},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    j = json.dumps(gltf).encode("utf-8")
    j += b" " * ((4 - len(j) % 4) % 4)
    total = 12 + 8 + len(j) + 8 + len(bin_data)
    glb = (b"glTF" + struct.pack("<II", 2, total)
           + struct.pack("<II", len(j), 0x4E4F534A) + j
           + struct.pack("<II", len(bin_data), 0x004E4942) + bin_data)
    path.write_bytes(glb)
    return path


def test_bgcfg_3d_heart_fields_roundtrip_clamp_and_reset(tmp_path):
    assert BgCfg().heart3d == "" and BgCfg().heart3d_scale == 12
    assert BgCfg().heart3d_theme == "zone" and BgCfg().heart3d_particles == 120
    assert BgCfg().heart3d_color == "FF38E8FF" and BgCfg().heart3d_motion == "spin"
    assert BgCfg().heart3d_speed == "1.0" and BgCfg().heart3d_fx == "glow"
    assert BgCfg().heart3d_color_mode == "solid"
    assert (BgCfg().heart3d_g1, BgCfg().heart3d_g2, BgCfg().heart3d_g3) == (
        "FF38E8FF", "FFA878F8", "FFF472B6")
    assert BgCfg().heart3d_gangle == 35
    c = BgCfg()
    c.heart = "preset:3d"
    c.heart3d = "心脏\\我的3D心脏.glb"
    c.heart3d_scale = 26
    c.heart3d_theme = "custom"
    c.heart3d_color = "FFFF7A3D"
    c.heart3d_color_mode = "gradient"
    c.heart3d_g1, c.heart3d_g2, c.heart3d_g3 = "FF123456", "FFABCDEF", "FF654321"
    c.heart3d_gangle = 145
    c.heart3d_motion = "spiral"
    c.heart3d_speed = "1.5"
    c.heart3d_fx = "holo"
    c.heart3d_particles = 60
    path = tmp_path / "background.ini"
    c.save(path)
    d = BgCfg.load(path)
    assert d.heart == "preset:3d" and d.heart3d == "心脏\\我的3D心脏.glb"
    assert (d.heart3d_scale, d.heart3d_theme, d.heart3d_particles) == (26, "custom", 60)
    assert d.heart3d_color == "FFFF7A3D" and d.heart3d_motion == "spiral"
    assert d.heart3d_color_mode == "gradient"
    assert (d.heart3d_g1, d.heart3d_g2, d.heart3d_g3, d.heart3d_gangle) == (
        "FF123456", "FFABCDEF", "FF654321", 145)
    assert d.heart3d_speed == "1.5" and d.heart3d_fx == "holo"
    # 越界值安全钳制
    bad = tmp_path / "bad.ini"
    bad.write_text(
        "heart=preset:3d\nheart3dscale=999\nheart3dtheme=evil\nheart3dparticles=-8\n"
        "heart3dcolor=zzzz\nheart3dcolormode=weird\nheart3dg1=zzzz\nheart3dg2=zzzz\n"
        "heart3dg3=zzzz\nheart3dgangle=9999\nheart3dmotion=fly\nheart3dspeed=9.9\nheart3dfx=laser\n",
        encoding="utf-8",
    )
    b = BgCfg.load(bad)
    assert b.heart3d_scale == 40 and b.heart3d_theme == "zone" and b.heart3d_particles == 0
    assert b.heart3d_color == "FF38E8FF" and b.heart3d_color_mode == "solid"
    assert (b.heart3d_g1, b.heart3d_g2, b.heart3d_g3) == ("FF38E8FF", "FFA878F8", "FFF472B6")
    assert 0 <= b.heart3d_gangle <= 360
    assert b.heart3d_motion == "spin"
    assert b.heart3d_speed == "1.0" and b.heart3d_fx == "glow"
    # 新运动轨迹写入后能正确读回
    for motion in ("orbit", "bounce", "wave", "tilt", "spiral"):
        pth = tmp_path / f"{motion}.ini"
        pth.write_text(f"heart3dmotion={motion}\n", encoding="utf-8")
        assert BgCfg.load(pth).heart3d_motion == motion
    d.reset_visual_defaults()
    assert d.heart == "" and d.heart3d == "" and d.heart3d_scale == 12
    assert d.heart3d_theme == "zone" and d.heart3d_particles == 120
    assert d.heart3d_color == "FF38E8FF" and d.heart3d_motion == "spin"
    assert d.heart3d_color_mode == "solid" and d.heart3d_gangle == 35
    assert (d.heart3d_g1, d.heart3d_g2, d.heart3d_g3) == ("FF38E8FF", "FFA878F8", "FFF472B6")
    assert d.heart3d_speed == "1.0" and d.heart3d_fx == "glow"
    # 默认配置不新增额外键，保持与 C# 版 73 键兼容
    assert len(BgCfg().to_lines()) == 73


def test_builtin_heart_model_palette_motion_fx_and_renderer_cache(qapp):
    from heartwidget.ui.painters.glb_heart import (
        HEART3D_COLOR_PRESETS,
        HEART3D_FX,
        HEART3D_MOTIONS,
        HEART3D_SPEEDS,
        GlbHeartRenderer,
        builtin_heart_model,
        color_from_argb,
        heart3d_gradient,
        heart3d_tint,
        tint_for_bpm,
    )

    m = builtin_heart_model()
    assert m.triangles >= 24 and m.positions.shape[1] == 3
    assert float(abs(m.positions).max()) <= 1.0 + 1e-6
    assert len(HEART3D_COLOR_PRESETS) == 10
    assert len(HEART3D_MOTIONS) == 10 and len(HEART3D_FX) == 5 and len(HEART3D_SPEEDS) == 4
    assert [k for k, _ in HEART3D_MOTIONS[-5:]] == ["orbit", "bounce", "wave", "tilt", "spiral"]
    assert tint_for_bpm(70, "zone").getRgb()[:3] == (56, 232, 160)
    assert tint_for_bpm(100, "zone").getRgb()[:3] == (255, 214, 64)
    assert tint_for_bpm(130, "zone").getRgb()[:3] == (255, 96, 118)
    assert tint_for_bpm(130, "cyan").getRgb()[:3] == (56, 232, 255)
    assert tint_for_bpm(130, "violet").getRgb()[:3] == (168, 120, 248)
    assert tint_for_bpm(130, "rose").getRgb()[:3] == (244, 114, 182)
    assert tint_for_bpm(130, "gold").getRgb()[:3] == (255, 214, 64)
    assert tint_for_bpm(130, "emerald").getRgb()[:3] == (56, 232, 160)
    assert tint_for_bpm(130, "custom", custom_color="FF123456").getRgb()[:3] == (0x12, 0x34, 0x56)
    assert tint_for_bpm(130, "rainbow", t=0.0).getRgb()[:3] != tint_for_bpm(130, "rainbow", t=2.0).getRgb()[:3]
    assert color_from_argb("12AB34").getRgb()[:3] == (0x12, 0xAB, 0x34)

    # 渐变模式：配色/渐变辅助函数
    cfg = BgCfg()
    assert heart3d_gradient(cfg) is None and heart3d_tint(cfg, 100).getRgb()[:3] == (255, 214, 64)
    cfg.heart3d_color_mode = "gradient"
    cfg.heart3d_g1, cfg.heart3d_g2, cfg.heart3d_g3 = "FF112233", "FF445566", "FF778899"
    g = heart3d_gradient(cfg)
    assert g is not None and [c.getRgb()[:3] for c in g] == [(0x11, 0x22, 0x33), (0x44, 0x55, 0x66), (0x77, 0x88, 0x99)]
    assert heart3d_tint(cfg, 100).getRgb()[:3] == (0x44, 0x55, 0x66)

    # 新运动轨迹确实改变位置/角度/俯仰参数
    assert GlbHeartRenderer._motion_state("orbit", 1.0, 0.3, 0.0, 1.0, 80.0) != (
        GlbHeartRenderer._motion_state("orbit", 1.0, 1.1, 0.0, 1.0, 80.0))
    assert GlbHeartRenderer._motion_state("tilt", 1.0, 0.4, 0.0, 1.0, 80.0)[4] != (
        GlbHeartRenderer._motion_state("tilt", 1.0, 1.4, 0.0, 1.0, 80.0)[4])
    assert GlbHeartRenderer._motion_state("bounce", 1.0, 0.7, 0.0, 1.0, 80.0)[2] <= 0.0

    r = GlbHeartRenderer(m)
    img = QImage(120, 120, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    tick = tint_for_bpm(100, "zone")
    r.paint(p, QRectF(20, 20, 80, 80), tick, 15.0, pulse_scale=1.05, particles=120, t=0.4)
    r.paint(p, QRectF(20, 20, 80, 80), tick, 15.0, pulse_scale=1.10, particles=120, t=0.6)  # 命中帧缓存
    r.paint(p, QRectF(20, 20, 80, 80), tick, 15.0, t=0.6, gradient=g, grad_angle=35.0)  # 渐变着色
    # 所有动态轨迹 × 速度 × 发光特效 × 新配色均可正常绘制且不报错
    for motion, _ in HEART3D_MOTIONS:
        for speed, _ in HEART3D_SPEEDS:
            for fx, _ in HEART3D_FX:
                r.paint(p, QRectF(20, 20, 80, 80), QColor(244, 114, 182), 15.0,
                        pulse_scale=1.08, particles=120, t=1.37,
                        motion=motion, speed=float(speed), fx=fx, gradient=g, grad_angle=70.0)
    p.end()
    assert not img.isNull() and len(r._frames) >= 2
    assert len(r._frames) <= GlbHeartRenderer.MAX_FRAMES


def test_readout_renders_3d_heart_styles_and_scene_preview(qapp, tmp_path):
    from heartwidget.ui.painters.glb_heart import (
        GlbHeartRenderer, builtin_heart_model, heart3d_gradient, heart3d_tint, tint_for_bpm,
    )
    from heartwidget.ui.painters.readout import Heart3DState, ReadoutState, paint_readout
    from heartwidget.ui.painters.scene_preview import render_state_preview, state_preview_key

    ren = GlbHeartRenderer(builtin_heart_model())
    for theme, fx, motion, speed, grad_mode in (
        ("cyan", "glow", "spin", "1.0", False),
        ("rainbow", "holo", "float", "1.5", False),
        ("custom", "neon", "breathe", "0.5", False),
        ("rose", "glitch", "beat", "2.0", False),
        ("gold", "none", "sway", "1.0", False),
        ("zone", "glow", "orbit", "1.0", True),
        ("zone", "holo", "tilt", "1.5", True),
        ("zone", "neon", "spiral", "0.5", True),
    ):
        cfg = BgCfg()
        cfg.heart = "preset:3d"
        cfg.heart3d_scale = 20
        cfg.heart3d_theme = theme
        cfg.heart3d_color = "FFFFAA33"
        cfg.heart3d_color_mode = "gradient" if grad_mode else "solid"
        cfg.heart3d_fx = fx
        cfg.heart3d_motion = motion
        cfg.heart3d_speed = speed
        cfg.heart3d_particles = 180
        img = QImage(320, 140, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        paint_readout(p, 320, ReadoutState(
            hr=128, connected=True, show_data=True, pulse=0.08,
            heart_3d=Heart3DState(
                renderer=ren,
                tint=heart3d_tint(cfg, 128, 1.2),
                scale_pct=20, particles=180, beat_env=0.6,
                motion=motion, speed=float(speed), fx=fx,
                gradient=heart3d_gradient(cfg), grad_angle=float(cfg.heart3d_gangle),
            ),
            tick_time=1.2, history=tuple(range(90, 130)),
        ), cfg, 1.2, QColor("#38E8FF"), QColor("#F472B6"))
        p.end()
        assert not img.isNull()
        cfg.c1 = "FF112233"
        pix = render_state_preview(cfg, 118, root=tmp_path, t=1.2)
        assert not pix.isNull() and pix.size().width() == 320
    # 渐变参数进入场景预览缓存 key
    a = BgCfg()
    b = a.clone()
    b.heart3d_color_mode = "gradient"
    assert state_preview_key(a, 100, 0.0) != state_preview_key(b, 100, 0.0)
    b.heart3d_gangle = 200
    c = b.clone()
    c.heart3d_gangle = 300
    assert state_preview_key(b, 100, 0.0) != state_preview_key(c, 100, 0.0)


def test_soul_sync_dialog_cards_gradient_and_persist(qapp, tmp_path, monkeypatch):
    root = tmp_path
    (root / "用户数据").mkdir(parents=True, exist_ok=True)
    glb = _glb_triangle(root / "用户数据" / "tri.glb")
    win = _FakeWindow(root)
    dlg = SettingsDialog(None, BgCfg(), win, root / "用户数据" / "background.ini")
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    dlg._open_module_settings(1)
    qapp.processEvents()
    mod = dlg._module_dialogs[1]
    assert isinstance(mod, ModuleSettingsDialog) and isinstance(mod, SoulSyncSettingsDialog)
    assert mod.windowTitle() == "灵魂同步率设置"
    assert mod.has_presets is False
    assert (mod.size().width(), mod.size().height()) == (740, 700)
    pix = mod.grab()
    assert not pix.isNull() and (pix.width(), pix.height()) == (740, 700)
    # 新关闭按钮命中 99
    assert mod._hit_test(soul_close_rect().center()) == 99

    # 启用 3D 心脏（默认内置 3D 模型）
    mod._toggle_3d()
    assert dlg.cfg.heart == "preset:3d"
    assert mod._model.source == "内置 3D 心脏" and mod._model.triangles >= 24
    assert win.updates >= 1

    # 选择 GLB 模型：自动转相对路径、启用 3D 并重新加载
    monkeypatch.setattr(
        "heartwidget.ui.dialogs.soul_sync_dialog.QFileDialog.getOpenFileName",
        lambda *a, **k: (str(glb), "GLB 模型 (*.glb)"),
    )
    mod._pick_model()
    assert dlg.cfg.heart == "preset:3d" and dlg.cfg.heart3d == "tri.glb"
    assert mod._model.source == "tri.glb" and mod._model_error == ""

    # 参数：跳动幅度 2~40、粒子 0~400
    mod._change_scale(100)
    assert dlg.cfg.heart3d_scale == 40
    mod._change_scale(-100)
    assert dlg.cfg.heart3d_scale == 2
    mod._change_scale(10)
    assert dlg.cfg.heart3d_scale == 12
    mod._change_particles(-1000)
    assert dlg.cfg.heart3d_particles == 0
    mod._change_particles(90)
    assert dlg.cfg.heart3d_particles == 90

    def click(rect):
        QTest.mouseClick(mod, Qt.LeftButton, Qt.NoModifier, rect.center().toPoint())
        qapp.processEvents()

    # 固定颜色：逐张色卡点击（不再循环切换）
    assert dlg.cfg.heart3d_theme == "zone"
    for key, rect in _COLOR_CHIPS:
        click(rect)
        assert dlg.cfg.heart3d_theme == key
        assert dlg.cfg.heart3d_color_mode == "solid"
    click(_AUTO_CHIP)
    assert dlg.cfg.heart3d_theme == "zone"

    # 自选颜色：弹出调色器选色后切到 custom
    class _FakePicker:
        picks = [QColor(18, 200, 120), QColor(1, 2, 3), QColor(4, 5, 6), QColor(7, 8, 9)]

        def __init__(self, parent, initial, on_preview=None, title=""):
            self.initial = initial
            self.title = title

        def exec(self):
            return QDialog.Accepted

        def selected_color(self):
            return _FakePicker.picks.pop(0) if _FakePicker.picks else QColor(10, 20, 30)

    monkeypatch.setattr("heartwidget.ui.dialogs.soul_sync_dialog.ColorPickerDialog", _FakePicker)
    click(_CUSTOM_CHIP)
    assert dlg.cfg.heart3d_theme == "custom" and dlg.cfg.heart3d_color == "FF12C878"

    # 颜色模式：固定颜色 / 渐变；渐变三张色卡可点开调色器 + 滑块调角度
    click(_COLOR_CHIP_GRAD)
    assert dlg.cfg.heart3d_color_mode == "gradient"
    click(_COLOR_CHIP_SOLID)
    assert dlg.cfg.heart3d_color_mode == "solid"
    click(_COLOR_CHIP_GRAD)
    assert dlg.cfg.heart3d_color_mode == "gradient"
    for _attr, _label, rect in _GRAD_CARDS:
        click(rect)
    assert (dlg.cfg.heart3d_g1, dlg.cfg.heart3d_g2, dlg.cfg.heart3d_g3) == (
        "FF010203", "FF040506", "FF070809")
    # 点角度滑块中点 → 约 180°
    QTest.mouseClick(mod, Qt.LeftButton, Qt.NoModifier,
                     QPointF(_GRAD_TRACK.center().x(), _GRAD_ANGLE_HIT.center().y()).toPoint())
    qapp.processEvents()
    assert 175 <= int(dlg.cfg.heart3d_gangle) <= 185

    # 动态轨迹：10 张卡片逐张点击
    for key, _label, rect in _MOTION_CARD_ITEMS:
        if key == "sway":
            rect = rect  # keep inside visible card
        click(rect)
        assert dlg.cfg.heart3d_motion == key
    assert dlg.cfg.heart3d_motion == "spiral"

    # 发光特效：5 张卡片逐张点击（不再循环切换）
    for key, _label, rect in _FX_CARD_ITEMS:
        click(rect)
        assert dlg.cfg.heart3d_fx == key
    assert dlg.cfg.heart3d_fx == "glitch"

    # 参数行：速度 / 振幅 / 粒子
    dlg.cfg.heart3d_speed = "1.0"
    click(_ROW_BTNS[0][1]); assert dlg.cfg.heart3d_speed == "1.5"
    click(_ROW_BTNS[0][1]); assert dlg.cfg.heart3d_speed == "2.0"
    click(_ROW_BTNS[0][0]); assert dlg.cfg.heart3d_speed == "1.5"
    before_scale = dlg.cfg.heart3d_scale
    click(_ROW_BTNS[1][1]); assert dlg.cfg.heart3d_scale == min(40, before_scale + 2)
    click(_ROW_BTNS[1][0]); assert dlg.cfg.heart3d_scale == before_scale
    p0 = dlg.cfg.heart3d_particles
    click(_ROW_BTNS[2][1]); assert dlg.cfg.heart3d_particles == min(400, p0 + 30)
    click(_ROW_BTNS[2][0]); assert dlg.cfg.heart3d_particles == p0

    # 选 GLB 按钮：无文件选择时保持现状；恢复内置
    monkeypatch.setattr(
        "heartwidget.ui.dialogs.soul_sync_dialog.QFileDialog.getOpenFileName",
        lambda *a, **k: ("", ""),
    )
    click(_BTN_PICK)
    assert dlg.cfg.heart == "preset:3d"
    click(_BTN_RESET)
    assert mod._model.source == "内置 3D 心脏"

    # 切回 2D 心脏：恢复启用 3D 前的 2D 设置
    click(_BTN_TOGGLE)
    assert dlg.cfg.heart == ""
    dlg.cfg.heart = "preset:holo"
    click(_BTN_TOGGLE)
    assert dlg.cfg.heart == "preset:3d"
    click(_BTN_TOGGLE)
    assert dlg.cfg.heart == "preset:holo"

    # 勾选 3D 并保存设置：写入 background.ini 并应用
    click(_BTN_TOGGLE)
    dlg.cfg.heart3d_scale = 18
    dlg.cfg.heart3d_color_mode = "gradient"
    dlg.cfg.heart3d_g1, dlg.cfg.heart3d_g2, dlg.cfg.heart3d_g3 = "FF010203", "FF040506", "FF070809"
    dlg.cfg.heart3d_gangle = 180
    dlg.cfg.heart3d_motion = "tilt"
    dlg.cfg.heart3d_speed = "1.5"
    dlg.cfg.heart3d_fx = "holo"
    dlg.cfg.heart3d_particles = 90
    dlg._save()
    qapp.processEvents()
    saved = BgCfg.load(root / "用户数据" / "background.ini")
    assert saved.heart == "preset:3d" and saved.heart3d_color_mode == "gradient"
    assert (saved.heart3d_g1, saved.heart3d_g2, saved.heart3d_g3) == ("FF010203", "FF040506", "FF070809")
    assert saved.heart3d_gangle == 180
    assert saved.heart3d_motion == "tilt"
    assert saved.heart3d_speed == "1.5" and saved.heart3d_fx == "holo"
    assert (saved.heart3d_scale, saved.heart3d_particles) == (18, 90)
    assert win._cfg.heart == "preset:3d" and win._cfg.heart3d_fx == "holo"
    assert mod.isVisible() is False  # 保存设置会一并关闭模块子窗

    # 切回 3D 后关闭按钮可关
    dlg._open_module_settings(1)
    qapp.processEvents()
    mod2 = dlg._module_dialogs[1]
    click2 = lambda r: (QTest.mouseClick(mod2, Qt.LeftButton, Qt.NoModifier, r.center().toPoint()), qapp.processEvents())
    click2(soul_close_rect())
    assert 1 not in dlg._module_dialogs