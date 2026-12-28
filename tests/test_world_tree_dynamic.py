"""世界树动态 3D / 粒子 / 四种样式 / 左上角样式设置 / 独立世界树核心窗口测试。"""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from heartwidget.config.world_tree import (
    DEFAULT_WORLD_TREE_STYLE, WORLD_TREE_STYLE_ORDER, WORLD_TREE_STYLES, WorldTreeConfig,
    WorldTreeConfigStore,
)
from heartwidget.features.runtime import MonitorRuntime


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


def _root(tmp_path: Path) -> Path:
    (tmp_path / "用户数据").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _render(r, cfg: WorldTreeConfig, *, t: float = 1.2, px: float = 0.0, py: float = 0.0,
            style_override: str | None = None):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter, QPixmap

    pm = QPixmap(520, 600)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    hover = style_override  # 复用参数名保持简单：传 style 时用对应样式
    local_cfg = cfg
    if hover is not None:
        local_cfg = WorldTreeConfig.from_dict({**cfg.to_dict(), "style": hover})
    r.paint_scene(p, 520, 600, time_s=t, dpr=1.0, config=local_cfg, pointer_x=px, pointer_y=py)
    p.end()
    img = pm.toImage().convertToFormat(QImage.Format_RGBA8888)
    return img


def _roi_bytes(img, x: int, y: int, w: int, h: int) -> bytes:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QImage

    part = img.copy(QRect(int(x), int(y), int(w), int(h))).convertToFormat(QImage.Format_RGBA8888)
    return bytes(part.constBits())


def test_world_tree_config_defaults_clamp_and_store_roundtrip(tmp_path):
    from heartwidget import paths

    bad = WorldTreeConfig(style="unknown", particle_density=180, depth_3d=-30, anim_speed=999)
    assert bad.style == DEFAULT_WORLD_TREE_STYLE
    assert bad.particle_density == 100 and bad.depth_3d == 0 and bad.anim_speed == 200
    bad2 = WorldTreeConfig(particle_density="oops", depth_3d="x", anim_speed="oops")
    assert bad2.particle_density == 70 and bad2.depth_3d == 65 and bad2.anim_speed == 100
    assert tuple(WORLD_TREE_STYLES) == WORLD_TREE_STYLE_ORDER == ("silver", "ice", "gold", "crimson")
    assert paths.world_tree_style_file(tmp_path).name == "world_tree.json"

    p = tmp_path / "用户数据" / "world_tree.json"
    store = WorldTreeConfigStore(p)
    assert store.config.to_dict() == WorldTreeConfig().to_dict()
    store.update(style="gold", particle_density=42, depth_3d=88, anim_speed=130)
    raw = json.loads(p.read_text(encoding="utf-8"))
    assert raw == {"style": "gold", "particle_density": 42, "depth_3d": 88, "anim_speed": 130}
    again = WorldTreeConfigStore(p)
    assert again.config.to_dict() == raw
    again.update(style="bad", particle_density="bad")
    assert again.config.style == DEFAULT_WORLD_TREE_STYLE
    assert again.config.particle_density == 70
    assert again.config.depth_3d == 88
    p.write_text("{broken", encoding="utf-8")
    assert WorldTreeConfigStore(p).config.to_dict() == WorldTreeConfig().to_dict()


def test_world_tree_renderer_frames_are_dynamic_and_have_3d_parallax(qapp):
    from heartwidget.ui.world_tree import WorldTreeRenderer

    r = WorldTreeRenderer()
    cfg = WorldTreeConfig(style="silver", particle_density=85, depth_3d=85, anim_speed=100)
    roi = (150, 290, 220, 270)  # 树干 + 核心 + 粒子区域（避开节点与底部提示条）
    a = _render(r, cfg, t=1.0)
    b = _render(r, cfg, t=1.45)
    assert _roi_bytes(a, *roi) != _roi_bytes(b, *roi), "世界树应随时间动态变化（呼吸/摆动/粒子/流光）"

    # 3D 视差：同样时间、鼠标位置不同 → 画面不同；depth_3d=0 时关闭视差
    c = _render(r, cfg, t=1.2, px=-0.85, py=-0.55)
    d = _render(r, cfg, t=1.2, px=0.85, py=0.55)
    assert _roi_bytes(c, *roi) != _roi_bytes(d, *roi)
    flat_cfg = WorldTreeConfig(style="silver", particle_density=85, depth_3d=0, anim_speed=100)
    e = _render(r, flat_cfg, t=1.2, px=-0.85, py=-0.55)
    f = _render(r, flat_cfg, t=1.2, px=0.85, py=0.55)
    assert _roi_bytes(e, *roi) == _roi_bytes(f, *roi)

    # 粒子密度与动效速度都真实生效
    empty_cfg = WorldTreeConfig(style="silver", particle_density=0, depth_3d=85, anim_speed=100)
    dense_cfg = WorldTreeConfig(style="silver", particle_density=100, depth_3d=85, anim_speed=100)
    bg_roi = (48, 330, 130, 170)
    assert _roi_bytes(_render(r, empty_cfg, t=1.2), *bg_roi) != _roi_bytes(_render(r, dense_cfg, t=1.2), *bg_roi)
    fast_cfg = WorldTreeConfig(style="silver", particle_density=85, depth_3d=85, anim_speed=200)
    assert _roi_bytes(_render(r, cfg, t=1.2), *roi) != _roi_bytes(_render(r, fast_cfg, t=1.2), *roi)


def test_world_tree_four_styles_render_differently_and_reuse_base_layers(qapp):
    from PySide6.QtGui import QImage
    from heartwidget.ui.world_tree import WorldTreeRenderer

    r = WorldTreeRenderer()
    cfg = WorldTreeConfig(particle_density=70, depth_3d=65, anim_speed=100)
    calls = []
    orig = r._paint_trunk_layer

    def spy(p, w, h):
        calls.append((w, h))
        return orig(p, w, h)

    r._paint_trunk_layer = spy
    frames = {}
    roi = (40, 70, 440, 480)
    for key in WORLD_TREE_STYLE_ORDER:
        frames[key] = _roi_bytes(_render(r, cfg, t=1.1, style_override=key), *roi)
    assert len(set(frames.values())) == 4, "四种树样式必须呈现明显不同的画面"
    assert calls == [(520, 600)], f"四样式应复用同一份基础分层，不应重画树体: {calls}"
    assert len(r._style_layer_cache) == 4

    # 样式必须改变「树体本身」，不能给旁边背景套滤镜：所有样式的背景层完全一致，
    # 树冠层与木质层（主干/枝干）各自发生材质变化。
    base = r._styled_layers(520, 600, 1.0, "silver")
    gold_layers = r._styled_layers(520, 600, 1.0, "gold")
    ice_layers = r._styled_layers(520, 600, 1.0, "ice")
    crimson_layers = r._styled_layers(520, 600, 1.0, "crimson")
    assert len(base) == 5 and len(gold_layers) == 5

    def layer_bytes(pm) -> bytes:
        img = pm.toImage().convertToFormat(QImage.Format_RGBA8888)
        raw = bytes(img.constBits())
        return raw

    base_bg = layer_bytes(base[0])
    for layers in (gold_layers, ice_layers, crimson_layers):
        assert layer_bytes(layers[0]) == base_bg
        # 后树冠、固定主干、枝干、前树冠都从银白基础层变成了各自的材质色阶
        for idx in (1, 2, 3, 4):
            assert layer_bytes(layers[idx]) != layer_bytes(base[idx])
    canopy_gold = layer_bytes(gold_layers[4])
    canopy_ice = layer_bytes(ice_layers[4])
    wood_gold = layer_bytes(gold_layers[2])
    wood_crimson = layer_bytes(crimson_layers[2])
    assert canopy_gold != canopy_ice and wood_gold != wood_crimson

    # static_pixmap 兼容接口也支持指定样式并各自缓存：背景角落不变，树冠与主干区域变化
    gold = r.static_pixmap(520, 600, 1.0, "gold").toImage().convertToFormat(QImage.Format_RGBA8888)
    silver = r.static_pixmap(520, 600, 1.0, "silver").toImage().convertToFormat(QImage.Format_RGBA8888)
    assert not gold.isNull() and bytes(gold.constBits()) != bytes(silver.constBits())
    assert _roi_bytes(gold, 6, 90, 28, 100) == _roi_bytes(silver, 6, 90, 28, 100)
    assert _roi_bytes(gold, 150, 90, 220, 160) != _roi_bytes(silver, 150, 90, 220, 160)
    assert _roi_bytes(gold, 230, 410, 60, 120) != _roi_bytes(silver, 230, 410, 60, 120)


def test_world_tree_trunk_fixed_and_crown_sways_with_crown_transform(qapp):
    """回归：主干/树根/底座固定不动，只有枝干与树冠绕分叉支点摆动。"""
    from PySide6.QtGui import QTransform
    from heartwidget.ui.world_tree import WorldTreeRenderer

    r = WorldTreeRenderer()
    cfg = WorldTreeConfig(style="silver", particle_density=0, depth_3d=90, anim_speed=100)
    trunk_transforms = []
    orig = r._draw_fixed_trunk

    def spy_draw(p, pm):
        trunk_transforms.append(QTransform(p.transform()))
        return orig(p, pm)

    r._draw_fixed_trunk = spy_draw
    a = _render(r, cfg, t=0.4, px=0.9, py=0.3)
    b = _render(r, cfg, t=2.6, px=-0.9, py=-0.3)
    assert len(trunk_transforms) == 2
    assert all(tf == QTransform() for tf in trunk_transforms), "固定主干层绘制时画笔必须保持单位变换"
    # 树冠区域随时间与鼠标变化明显摆动
    assert _roi_bytes(a, 140, 78, 240, 180) != _roi_bytes(b, 140, 78, 240, 180)
    # 关闭 3D 景深后，鼠标移动不再影响画面（时间固定）
    flat = WorldTreeConfig(style="silver", particle_density=0, depth_3d=0, anim_speed=100)
    c = _render(r, flat, t=1.2, px=-0.9, py=-0.4)
    d = _render(r, flat, t=1.2, px=0.9, py=0.4)
    assert bytes(c.constBits()) == bytes(d.constBits())


def test_world_tree_style_dialog_interactions_and_callback(qapp):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.world_tree_style_dialog import (
        WorldTreeStyleDialog, done_rect, reset_rect, slider_rect, style_card_rect,
    )

    events: list[WorldTreeConfig] = []
    dlg = WorldTreeStyleDialog(None, WorldTreeConfig(style="silver", particle_density=55, depth_3d=45, anim_speed=120),
                               on_changed=events.append)
    try:
        dlg.show()
        qapp.processEvents()
        img = dlg.grab().toImage()
        assert not img.isNull() and img.width() == 500 and img.height() == 514

        # 点击第 3 张卡片（暗金圣树）→ 立即应用 + 回调 + 保留其他参数
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, style_card_rect(2).center().toPoint())
        qapp.processEvents()
        assert dlg.config.style == "gold"
        assert events and events[-1].style == "gold"
        assert (events[-1].particle_density, events[-1].depth_3d, events[-1].anim_speed) == (55, 45, 120)

        # 粒子密度滑杆点击最右端 → 100
        r0 = slider_rect(0)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                         QPointF(r0.right() - 0.5, r0.center().y()).toPoint())
        qapp.processEvents()
        assert dlg.config.particle_density == 100 and events[-1].particle_density == 100

        # 3D 景深滑杆点击最左端 → 0
        r1 = slider_rect(1)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier,
                         QPointF(r1.left() + 0.5, r1.center().y()).toPoint())
        qapp.processEvents()
        assert dlg.config.depth_3d == 0 and events[-1].depth_3d == 0
        assert dlg.config.style == "gold"

        # 恢复默认
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, reset_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.config.to_dict() == WorldTreeConfig().to_dict()
        assert events[-1].to_dict() == WorldTreeConfig().to_dict()

        # 关闭按钮
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, done_rect().center().toPoint())
        qapp.processEvents()
        assert dlg.isVisible() is False
    finally:
        dlg.close()


def test_world_tree_core_dialog_render_style_button_and_timer(qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.world_tree_core_dialog import (
        WorldTreeCoreDialog, close_button_rect, close_rect, hero_rect, style_button_rect,
    )

    opened = []
    dlg = WorldTreeCoreDialog(None, WorldTreeConfig(style="ice", particle_density=33, depth_3d=44),
                              on_open_style=lambda: opened.append(True))
    try:
        dlg.show()
        qapp.processEvents()
        assert dlg._timer.isActive()
        img = dlg.grab().toImage()
        assert not img.isNull() and img.width() == 460 and img.height() == 432
        assert hero_rect().width() == 408.0
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, style_button_rect().center().toPoint())
        qapp.processEvents()
        assert opened == [True]
        dlg.set_config(WorldTreeConfig(style="crimson", particle_density=12, depth_3d=34))
        assert dlg.config.style == "crimson" and not dlg.grab().isNull()
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, close_rect().center().toPoint())
        qapp.processEvents()
        assert not dlg.isVisible() and not dlg._timer.isActive()
    finally:
        dlg.close()
    # 底部关闭按钮也可关闭
    dlg2 = WorldTreeCoreDialog(None)
    try:
        dlg2.show()
        qapp.processEvents()
        QTest.mouseClick(dlg2, Qt.LeftButton, Qt.NoModifier, close_button_rect().center().toPoint())
        qapp.processEvents()
        assert not dlg2.isVisible()
    finally:
        dlg2.close()


def test_spark_style_button_persists_and_syncs_core_window(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.placement import beside_point
    from heartwidget.ui.dialogs.world_tree_core_dialog import WorldTreeCoreDialog, style_button_rect
    from heartwidget.ui.dialogs.world_tree_style_dialog import WorldTreeStyleDialog, style_card_rect
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_WORLD_TREE, PanelModeStore

    rt = MonitorRuntime(root=_root(tmp_path))
    store = PanelModeStore(None, default=MODE_WORLD_TREE)
    sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=store)
    sp2 = None
    try:
        sp.show()
        qapp.processEvents()
        assert sp._mode == MODE_WORLD_TREE
        btn = sp._world_settings_rect()
        assert sp._hit_key(btn.center()) == "wt_style"
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, btn.center().toPoint())
        qapp.processEvents()
        sd = sp._tree_style_dialog
        assert isinstance(sd, WorldTreeStyleDialog) and sd.isVisible()
        assert sd.pos() == beside_point(sp, sd, gap=10, align_top=True)
        assert sp._horror_dialog is None and sp._core_dialog is None

        # 在样式窗里选暗金圣树 → 面板配置立即更新并落盘到 用户数据/world_tree.json
        QTest.mouseClick(sd, Qt.LeftButton, Qt.NoModifier, style_card_rect(2).center().toPoint())
        qapp.processEvents()
        assert sp._tree_cfg.style == "gold"
        cfg_file = _root(tmp_path) / "用户数据" / "world_tree.json"
        assert cfg_file.exists() and json.loads(cfg_file.read_text(encoding="utf-8"))["style"] == "gold"
        assert not sp.grab().isNull()

        # 打开独立世界树核心窗口 → 同步当前样式；核心窗里的按钮可以呼出/激活样式设置窗
        sp._open_world_core()
        qapp.processEvents()
        cd = sp._core_dialog
        assert isinstance(cd, WorldTreeCoreDialog) and cd.isVisible()
        assert sp._horror_dialog is None
        assert cd.config.style == "gold"
        assert not sd.isVisible()  # 打开世界树核心时旧的无主样式窗收起，避免多窗并存
        QTest.mouseClick(cd, Qt.LeftButton, Qt.NoModifier, style_button_rect().center().toPoint())
        qapp.processEvents()
        sd2 = sp._tree_style_dialog
        assert sp._core_dialog is cd and isinstance(sd2, WorldTreeStyleDialog) and sd2.isVisible()
        assert sd2.pos() == beside_point(cd, sd2, gap=10, align_top=True)

        # 再换猩红侵蚀 → 核心窗同步更新，文件同步保存
        QTest.mouseClick(sd2, Qt.LeftButton, Qt.NoModifier, style_card_rect(3).center().toPoint())
        qapp.processEvents()
        assert sp._tree_cfg.style == "crimson"
        assert cd.config.style == "crimson"
        assert json.loads(cfg_file.read_text(encoding="utf-8"))["style"] == "crimson"

        # 关闭面板时样式窗与核心窗一并关闭
        sp.close()
        qapp.processEvents()
        assert sp._tree_style_dialog is None and sp._core_dialog is None

        # 重新打开面板：从用户数据文件恢复上次选的树样式
        sp2 = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None, default=MODE_WORLD_TREE))
        assert sp2._tree_cfg.style == "crimson"
        assert sp2._tree_cfg_store.path == cfg_file
    finally:
        if sp2 is not None:
            sp2.close()
        sp.close()
        rt.close()


def test_core_top_gear_pops_style_beside_core_and_exclusivity(qapp, tmp_path):
    """世界树核心右上角齿轮 → 样式设置窗贴核心窗右侧；从主面板开样式会收起核心窗，反之亦然。"""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.placement import beside_point
    from heartwidget.ui.dialogs.world_tree_core_dialog import settings_rect
    from heartwidget.ui.dialogs.world_tree_style_dialog import WorldTreeStyleDialog
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_WORLD_TREE, PanelModeStore

    rt = MonitorRuntime(root=_root(tmp_path))
    sp = SparkWindow(runtime=rt, store=rt.features, recent_samples=rt.store.recent_samples, mode_store=PanelModeStore(None, default=MODE_WORLD_TREE))
    try:
        sp.show()
        qapp.processEvents()
        sp._open_world_core()
        qapp.processEvents()
        cd = sp._core_dialog
        assert cd is not None and cd.isVisible()
        assert cd._hit_at(settings_rect().center()) == "settings"
        assert not cd.grab().isNull()
        QTest.mouseClick(cd, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd = sp._tree_style_dialog
        assert isinstance(sd, WorldTreeStyleDialog) and sd.isVisible()
        assert cd.isVisible()
        assert sd.pos() == beside_point(cd, sd, gap=10, align_top=True)

        # 再点核心齿轮：复用同一设置窗，不重复创建
        QTest.mouseClick(cd, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        assert sp._tree_style_dialog is sd and sd.isVisible()

        # 从监测面板左上角样式按钮打开：世界树核心窗关闭，设置窗保留并贴回面板右侧
        sp._scroll_y = 0.0
        QTest.mouseClick(sp, Qt.LeftButton, Qt.NoModifier, sp._world_settings_rect().center().toPoint())
        qapp.processEvents()
        assert not cd.isVisible() and not sp._core_dialog
        assert sp._tree_style_dialog is sd and sd.isVisible()
        assert sd.pos() == beside_point(sp, sd, gap=10, align_top=True)

        # 再次打开世界树核心：残留样式窗收起，只保留核心主窗
        sp._open_world_core()
        qapp.processEvents()
        cd2 = sp._core_dialog
        assert cd2 is not None and cd2.isVisible()
        assert not sd.isVisible()
        # 核心窗右上角齿轮重新呼出样式窗后，直接关闭核心窗 → 样式窗同步收起
        QTest.mouseClick(cd2, Qt.LeftButton, Qt.NoModifier, settings_rect().center().toPoint())
        qapp.processEvents()
        sd2 = sp._tree_style_dialog
        assert isinstance(sd2, WorldTreeStyleDialog) and sd2.isVisible() and cd2.isVisible()
        cd2.close()
        qapp.processEvents()
        assert not sd2.isVisible() and sp._core_dialog is None and sp._tree_style_dialog is None
    finally:
        try:
            sp.close()
        except Exception:
            pass
        rt.close()