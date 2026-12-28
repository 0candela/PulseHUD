"""世界树第二轮视觉/结构优化测试：

1. 自然骨架：五段三次贝塞尔 S 型主干穿过核心露珠，六条主枝错落分叉、自然分叉出二级/三级细枝；
2. 节点文字：轻薄深色半透明微胶囊底托 + 文字向外偏移 + 多层深色阴影，副标题保持冷白可读；
3. 轻量化毛玻璃 UI：主窗/样式窗极低不透明度玻璃底、无粗亮边框、顶部仅渐隐微高光、顶栏精简。
"""

from __future__ import annotations

import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def isolated_aux_manager(tmp_path):
    from heartwidget.ui import aux_theme

    prev = aux_theme._global_manager
    mgr = aux_theme.AuxThemeManager(
        aux_theme.AuxAppearanceStore(tmp_path / "isolated_aux_appearance.json")
    )
    aux_theme.set_active_manager(mgr)
    try:
        yield mgr
    finally:
        aux_theme.set_active_manager(prev)


def _xy(p):
    return (p.x(), p.y()) if hasattr(p, "x") else (p[0], p[1])


# ---------------------------------------------------------------------------
# 1. 自然骨架几何
# ---------------------------------------------------------------------------
def test_trunk_is_multi_segment_s_curve_through_core(qapp):
    from heartwidget.ui import world_tree as wt
    from heartwidget.ui.world_tree import WORLD_CORE_CENTER

    assert len(wt._TRUNK_SEGMENTS) >= 4
    pts = [_xy(p) for p in wt._TRUNK_CENTER_PTS]
    # 自下而上收细：根 (y≈548) → 主梢 (y≈188)，单调上升
    ys = [p[1] for p in pts]
    assert ys[0] > 540 and ys[-1] < 200
    assert all(b <= a + 1e-6 for a, b in zip(ys, ys[1:]))
    # 主干中段正好穿过核心露珠中心
    cc = _xy(WORLD_CORE_CENTER)
    assert min(math.hypot(p[0] - cc[0], p[1] - cc[1]) for p in pts) < 1.0
    # 有可感知的 S 型微弯（不是笔直竖线），但整体收在中轴附近（不是夸张大摆）
    xs = [p[0] for p in pts]
    assert max(xs) - min(xs) >= 18.0
    assert max(xs) - min(xs) <= 70.0
    # 宽度自下而上单调收细
    widths = [wt._trunk_width(t) for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
    assert all(b < a for a, b in zip(widths, widths[1:]))


def test_branches_split_at_staggered_heights_and_fork_into_twigs(qapp):
    from heartwidget.ui import world_tree as wt
    from heartwidget.ui.world_tree import NODE_RECTS, node_bud_pos

    trunk = [_xy(p) for p in wt._TRUNK_CENTER_PTS]
    paths = wt._branch_paths()
    assert set(paths) == set(NODE_RECTS)

    starts_y: list[float] = []
    for key, raw in paths.items():
        pts = [_xy(p) for p in raw]
        # 每条主枝都从主干上长出来（起点贴合主干中心线）
        d0 = min(math.hypot(pts[0][0] - q[0], pts[0][1] - q[1]) for q in trunk)
        assert d0 < 1.0, f"{key} 起点不在主干上: {d0}"
        # 终点正好是枝头花苞位置
        bx, by = node_bud_pos(key)
        assert math.hypot(pts[-1][0] - bx, pts[-1][1] - by) < 0.5
        # 多段曲线采样（不是折线两三点）
        assert len(pts) >= 24
        # 走势整体朝斜上方：末端比起点更高（y 更小），且不是同一高度水平放射
        assert pts[-1][1] < pts[0][1]
        starts_y.append(pts[0][1])

    # 六条主枝的分叉点错落分布在不同高度（相邻间距均 ≥ 20px），避免同一高度放射状机械感
    ordered = sorted(starts_y)
    assert all(b - a >= 20.0 for a, b in zip(ordered, ordered[1:])), ordered
    assert ordered[-1] - ordered[0] >= 130.0

    # 主枝不是左右镜像对称：左右同名成对枝条的 y 轨迹明显不同
    left = [_xy(p) for p in paths["health"]]
    right = [_xy(p) for p in paths["smart"]]
    mirrored = [(520.0 - x, y) for x, y in right]
    assert max(min(math.hypot(a[0] - b[0], a[1] - b[1]) for b in mirrored) for a in left) > 12.0

    # 二级/三级细枝：从主枝程序化长出并在中段继续分叉
    twigs = wt._twig_specs()
    assert len(twigs) >= 36
    branch_pts = [[_xy(p) for p in raw] for raw in paths.values()]
    twig_pts = [[_xy(p) for p in t[0]] for t in twigs]
    rooted = 0
    for pts in twig_pts:
        p0 = pts[0]
        if any(min(math.hypot(p0[0] - q[0], p0[1] - q[1]) for q in bp) < 2.0 for bp in branch_pts):
            rooted += 1
    assert rooted >= 18, "大部分细枝应直接长在主枝上"
    # 至少存在若干条从另一条细枝中段分叉出来的三级小枝
    forks = 0
    for i, pts in enumerate(twig_pts):
        p0 = pts[0]
        for j, other in enumerate(twig_pts):
            if i == j:
                continue
            if any(math.hypot(p0[0] - q[0], p0[1] - q[1]) < 1.5 for q in other[6:-2]):
                forks += 1
                break
    assert forks >= 8, f"缺少三级分叉细枝: {forks}"


# ---------------------------------------------------------------------------
# 2. 节点文字：微胶囊底托 + 外偏 + 阴影
# ---------------------------------------------------------------------------
def _node_shot(cat_key: str, *, active: bool, lit: bool = True):
    from PySide6.QtCore import Qt, QRect
    from PySide6.QtGui import QImage, QPainter, QPixmap
    from heartwidget.config.world_tree import style_spec
    from heartwidget.ui import world_tree as wt
    from heartwidget.ui.world_tree import NODE_RECTS, WORLD_CATEGORIES_BY_KEY, WorldTreeRenderer

    r = WorldTreeRenderer()
    cat = WORLD_CATEGORIES_BY_KEY[cat_key]
    pm = QPixmap(520, 600)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    calls = []
    orig = wt.draw_text

    def spy(painter, rect, text, *a, **kw):
        calls.append((QRect(rect.x(), rect.y(), rect.width(), rect.height()), str(text), a, kw))
        return orig(painter, rect, text, *a, **kw)

    wt.draw_text = spy
    try:
        r._paint_node(p, cat, NODE_RECTS[cat_key], hover=False, active=active, time_s=1.0,
                      lit=lit, index=0, spec=style_spec("silver"))
    finally:
        wt.draw_text = orig
    p.end()
    img = pm.toImage().convertToFormat(QImage.Format_RGBA8888)
    return img, cat, calls


def _call_color(call):
    """draw_text(p, rect, text, size, color, ...) → 取本次调用的文字颜色。"""
    args, kw = call[2], call[3]
    return args[1] if len(args) >= 2 else kw["color"]


def _pixel(img, x: int, y: int):
    return img.pixelColor(int(x), int(y))


def test_node_label_has_frosted_capsule_and_outward_offset(qapp):
    from heartwidget.ui.world_tree import NODE_RECTS, node_bud_pos

    for key in ("work", "data"):
        img, cat, calls = _node_shot(key, active=True)
        rect = NODE_RECTS[key]
        bx, by = node_bud_pos(key)
        title_calls = [c for c in calls if c[1] == cat.title]
        # 3 层深色阴影 + 1 次正文
        assert len(title_calls) == 4, title_calls
        main = title_calls[-1]
        # 阴影：首层下沉 2.2px，左右柔影 ±1.2px
        assert title_calls[0][0].y() == pytest.approx(main[0].y() + 2, abs=0.6)
        assert abs(title_calls[1][0].x() - main[0].x()) >= 1
        assert abs(title_calls[2][0].x() - main[0].x()) >= 1
        # 文字向花苞外侧偏移 28px（左列向右、右列向左）
        if key == "work":
            assert main[0].x() == pytest.approx(bx + 28.0, abs=1.5)
            cap_sample = (int(bx + 112), int(rect.y() + 3))  # 胶囊右端上沿内边距（远离花苞光晕与文字）
        else:
            assert main[0].x() + main[0].width() == pytest.approx(bx - 28.0, abs=2.0)
            cap_sample = (int(bx - 118), int(rect.y() + 3))  # 胶囊左端上沿内边距
            assert main[0].x() >= 0 and main[0].x() + main[0].width() < bx - 24
        # 微胶囊底托：深色（近 (12,17,30)）、半透明（alpha 120~180，轻薄但足以托住文字）
        c = _pixel(img, *cap_sample)
        assert 120 <= c.alpha() <= 185, (key, cap_sample, c.getRgb())
        assert max(c.red(), c.green(), c.blue()) <= 62, (key, c.getRgb())
        # 副标题不再是低对比强调色：主文字为冷白/浅蓝灰且不透明度 ≥ 200
        meta_calls = [c for c in calls if " · " in c[1]]
        assert meta_calls, calls
        col = _call_color(meta_calls[-1])
        assert col.alpha() >= 200
        assert col.red() >= 190 and col.blue() >= 215, col.getRgb()


def test_unlit_node_label_stays_readable(qapp):
    img, cat, calls = _node_shot("hrv", active=False, lit=False)
    title_calls = [c for c in calls if c[1] == cat.title]
    assert len(title_calls) == 4
    col = _call_color(title_calls[-1])
    # 含苞未激活：灰白但仍清晰可读（alpha ≥ 200、亮度 ≥ 170）
    assert col.alpha() >= 200
    assert col.red() >= 170


# ---------------------------------------------------------------------------
# 3. 轻量化毛玻璃 UI
# ---------------------------------------------------------------------------
def _widget_shot(widget, w: int, h: int):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QImage, QPainter

    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    widget.render(p, QPoint(0, 0))
    p.end()
    return img


def _lum(img, x: int, y: int) -> int:
    c = img.pixelColor(x, y)
    return c.red() + c.green() + c.blue()


def _saturation(img, x: int, y: int) -> int:
    c = img.pixelColor(x, y)
    return max(c.red(), c.green(), c.blue()) - min(c.red(), c.green(), c.blue())


def test_spark_window_world_glass_matches_unified_aux_surface(qapp):
    """监测面板世界树模式已统一到辅助窗口表面（与设置页/功能窗同一 aux_appearance 底色）。"""
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_WORLD_TREE, PanelModeStore

    sp = SparkWindow(runtime=None, mode_store=PanelModeStore(None, default=MODE_WORLD_TREE))
    try:
        sp.resize(520, 600)
        sp.show()
        qapp.processEvents()
        img = _widget_shot(sp, 520, 600)
        # 圆角：四角透明
        assert _pixel(img, 0, 0).alpha() == 0
        # 顶栏与设置页同款统一辅助表面默认底色：深蓝灰、约 90% 背景不透明度
        hdr = _pixel(img, 300, 24)
        assert 224 <= hdr.alpha() <= 236, hdr.getRgb()
        assert hdr.blue() > hdr.green() > hdr.red(), hdr.getRgb()
        assert 20 <= hdr.red() <= 60 and 30 <= hdr.green() <= 70 and 40 <= hdr.blue() <= 90, hdr.getRgb()
        # 左右边框保持冷蓝灰细线，不是粗黄线/亮青框
        for y in (150, 300, 450):
            c = _pixel(img, 2, y)
            sat = max(c.red(), c.green(), c.blue()) - min(c.red(), c.green(), c.blue())
            assert sat <= 52, (y, c.getRgb())
            assert 180 <= c.alpha() <= 255, (y, c.getRgb())
        # 顶栏精简：树样式按钮缩为小号线性入口，不再有宽厚重按钮
        r = sp._world_settings_rect()
        assert r.width() <= 68 and r.height() <= 24
        assert sp._hit_key(r.center()) == "wt_style"
    finally:
        sp.close()


def test_spark_window_simple_mode_matches_unified_aux_surface(qapp):
    """简洁模式监测面板整体底色与其他页面完全一致（读取 aux_appearance 统一表面）。"""
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_SIMPLE, PanelModeStore

    sp = SparkWindow(runtime=None, mode_store=PanelModeStore(None, default=MODE_SIMPLE))
    try:
        sp.resize(520, 600)
        sp.show()
        qapp.processEvents()
        img = _widget_shot(sp, 520, 600)
        assert _pixel(img, 0, 0).alpha() == 0
        # 列表行间/右侧留白处即统一辅助表面默认底色（约 90% 深蓝灰）
        gap = _pixel(img, 300, 300)
        assert 224 <= gap.alpha() <= 236, gap.getRgb()
        assert gap.blue() > gap.green() > gap.red(), gap.getRgb()
        # 无框全息清单：行区域与留白处透明度接近（不再有实线框叠加）
        row_c = sp._tile_rect(0).center()
        blank = _pixel(img, 300, 300)
        blank_alpha = blank.alpha()
        probe = _pixel(img, int(sp._tile_rect(0).right() - 30), int(row_c.y()))
        assert probe.alpha() <= blank_alpha + 28, (probe.getRgb(), blank_alpha)
        assert _saturation(img, 2, 300) <= 52
        # 左侧边框仍是统一辅助表面的冷蓝灰细线，无亮色粗框
        edge = _pixel(img, 1, 300)
        assert edge.alpha() >= 180, edge.getRgb()
        assert edge.blue() >= edge.red(), edge.getRgb()
    finally:
        sp.close()


def test_world_tree_style_dialog_is_minimal_frosted_glass(qapp, tmp_path):
    """世界树样式窗已纳入辅助窗口统一外观：默认深色蓝灰磨砂玻璃（约 90% 背景不透明度）。"""
    from heartwidget.ui.dialogs.world_tree_style_dialog import WorldTreeStyleDialog
    from heartwidget.config.world_tree import WorldTreeConfig
    from heartwidget.ui import aux_theme

    prev = aux_theme._global_manager
    aux_theme.set_active_manager(aux_theme.AuxThemeManager(
        aux_theme.AuxAppearanceStore(tmp_path / "aux_appearance.json")))
    dlg = WorldTreeStyleDialog(None, WorldTreeConfig(style="silver"))
    try:
        dlg.show()
        qapp.processEvents()
        img = _widget_shot(dlg, 500, 514)
        # 圆角透明四角
        assert _pixel(img, 0, 0).alpha() == 0
        # 统一辅助表面默认 90% 不透明度（229/230），深蓝灰底色
        mid = _pixel(img, 250, 300)
        assert 224 <= mid.alpha() <= 236, mid.getRgb()
        assert mid.blue() > mid.green() > mid.red(), mid.getRgb()
        assert 20 <= mid.red() <= 60 and 30 <= mid.green() <= 70 and 40 <= mid.blue() <= 90, mid.getRgb()
        # 1px 冷蓝灰边框在左边缘可见，四角圆角外保持透明
        edge = _pixel(img, 0, 300)
        assert edge.alpha() >= 180, edge.getRgb()
        # 边框颜色稳定为配置的蓝灰系，不是旧黄框/亮霓虹框
        assert edge.blue() >= edge.red(), edge.getRgb()
    finally:
        dlg.close()
        aux_theme.set_active_manager(prev)


def test_acrylic_helper_is_safe_offscreen(qapp):
    from PySide6.QtWidgets import QWidget
    from heartwidget.ui.painters.acrylic import enable_acrylic, disable_acrylic

    w = QWidget()
    try:
        # 离屏平台不会真的调用 DWM，必须安静返回 False 而不是抛异常
        assert enable_acrylic(w, (15, 20, 32), 84) is False
        assert disable_acrylic(w) is False
    finally:
        w.close()


def test_glass_alpha_changes_continuously_with_opacity():
    """背景不透明度 0→100 必须线性连续：0% 完全透明，1% 只有极淡一层，不能跳到黑底板。"""
    from heartwidget.ui.hud_motion import glass_alpha_for

    assert glass_alpha_for(0) == 0
    assert glass_alpha_for(0.0, 71) == 0
    assert glass_alpha_for(1, 71) == 1
    assert glass_alpha_for(100, 71) == 71
    vals = [glass_alpha_for(v, 71) for v in range(0, 101)]
    assert vals == sorted(vals)
    assert max(b - a for a, b in zip(vals, vals[1:])) <= 1
    assert vals[50] in (35, 36)


def test_main_frame_styles_grid_and_switch_persists(qapp, tmp_path):
    """主界面边框 10 种可切换样式 + 调律窗与背景材质同款 5×2 卡片网格 + 持久化。"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from heartwidget.config.settings import BgCfg, FRAME_STYLE_COUNT, FRAME_STYLE_NAMES
    from heartwidget.ui.painters.background import (
        paint_outer_frame, render_frame_style_preview,
    )
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    # 配置字段：默认原版玻璃（0）；新样式写 framestyle=N，全量快照显式写，往返一致，恢复默认归零
    assert FRAME_STYLE_COUNT == 10 and len(FRAME_STYLE_NAMES) == 10
    cfg = BgCfg()
    assert cfg.frame_on is True and cfg.frame_style == 0
    assert not any(line.startswith("frameon=") for line in cfg.to_lines())
    assert not any(line.startswith("framestyle=") for line in cfg.to_lines())
    assert not any(line.startswith("framesyncset=") for line in cfg.to_lines())
    assert not any(line.startswith("framesyncpanel=") for line in cfg.to_lines())
    assert "framestyle=0" in cfg.to_full_lines()
    assert "framesyncset=0" in cfg.to_full_lines() and "framesyncpanel=0" in cfg.to_full_lines()
    cfg.frame_style = 4
    assert "framestyle=4" in cfg.to_lines()
    assert "framestyle=4" in cfg.to_full_lines()
    rt = BgCfg.from_lines("\n".join(cfg.to_lines()))
    assert rt.frame_style == 4 and rt.frame_on is True
    assert rt.frame_sync_settings is False and rt.frame_sync_panel is False
    # 两个独立开关：「设置」只控制设置面板，「功能设置」只控制监测面板/任务页
    cfg.frame_sync_settings = True
    assert "framesyncset=1" in cfg.to_lines() and "framesyncset=1" in cfg.to_full_lines()
    assert "framesyncpanel=1" not in cfg.to_lines()
    rt2 = BgCfg.from_lines("\n".join(cfg.to_lines()))
    assert rt2.frame_sync_settings is True and rt2.frame_sync_panel is False
    cfg.frame_sync_panel = True
    assert "framesyncset=1" in cfg.to_lines() and "framesyncpanel=1" in cfg.to_lines()
    rt3 = BgCfg.from_lines("\n".join(cfg.to_lines()))
    assert rt3.frame_sync_settings is True and rt3.frame_sync_panel is True and rt3.frame_style == 4
    cfg.frame_sync_settings = False
    rt4 = BgCfg.from_lines("\n".join(cfg.to_lines()))
    assert rt4.frame_sync_settings is False and rt4.frame_sync_panel is True
    # 旧版单开关键 framesync=1 迁移为两个都开；新键一旦写入就以新键为准
    legacy = BgCfg.from_lines("framesync=1")
    assert legacy.frame_sync_settings is True and legacy.frame_sync_panel is True
    assert BgCfg.from_lines("framesync=0").frame_sync_settings is False
    override = BgCfg.from_lines("framesync=1\nframesyncset=0\nframesyncpanel=0")
    assert override.frame_sync_settings is False and override.frame_sync_panel is False
    # 旧配置兼容：旧 frameon=0 → 极简发丝；新 framestyle 会重新打开外框
    assert BgCfg.from_lines("frameon=0").frame_on is False
    assert BgCfg.from_lines("frameon=0\nframestyle=6").frame_style == 6
    assert BgCfg.from_lines("frameon=0\nframestyle=6").frame_on is True
    cfg.reset_visual_defaults()
    assert cfg.frame_style == 0 and cfg.frame_on is True
    assert cfg.frame_sync_settings is False and cfg.frame_sync_panel is False

    # 页面同步外框 helper：两个开关互不影响；均关闭时任何页面都不绘制
    from heartwidget.ui.painters.background import paint_page_outer_frame
    img = QImage(320, 140, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    c = BgCfg(frame_style=5, bg_opacity=100.0)
    assert paint_page_outer_frame(p, 320.0, 140.0, c, scope="settings") is False
    assert paint_page_outer_frame(p, 320.0, 140.0, c, scope="panel") is False
    p.end()
    assert img.pixelColor(160, 70).alpha() == 0
    # 只开「设置」：设置页绘制，监测面板/任务页不绘制
    c.frame_sync_settings = True
    p = QPainter(img)
    assert paint_page_outer_frame(p, 320.0, 140.0, c, scope="settings") is True
    assert paint_page_outer_frame(p, 320.0, 140.0, c, scope="panel") is False
    p.end()
    assert img.pixelColor(160, 70).alpha() > 30
    assert img.pixelColor(0, 0).alpha() == 0
    # 只开「功能设置」：监测面板/任务页绘制，设置页单独作用域仍为关闭
    c.frame_sync_settings = False
    c.frame_sync_panel = True
    img.fill(Qt.transparent)
    p = QPainter(img)
    assert paint_page_outer_frame(p, 320.0, 140.0, c, scope="settings") is False
    assert paint_page_outer_frame(p, 320.0, 140.0, c, scope="panel") is True
    p.end()
    assert img.pixelColor(160, 70).alpha() > 30
    assert img.pixelColor(0, 0).alpha() == 0

    # 10 种样式都能正常绘制，圆角外保持透明，缩略图非空
    centers = []
    for i in range(FRAME_STYLE_COUNT):
        img = QImage(320, 140, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        paint_outer_frame(p, 140.0, 320.0, 0.0, style=i)
        p.end()
        assert img.pixelColor(0, 0).alpha() == 0, i
        centers.append(img.pixelColor(160, 70).alpha())
        prev = render_frame_style_preview(i)
        assert prev is not None and not prev.isNull(), i
    # 0 原版玻璃中心有乳白罩层；1 极简发丝在 0% 时中心完全透明（无黑底/底板）
    assert centers[0] > 10
    assert centers[1] == 0
    # 其余 8 种配色/材质应有明显差异，不能全都渲染成同一张
    assert len(set(centers[2:])) >= 4, centers

    # 毛玻璃（style=5）：0% 时中心完全透明只留边线；半透底色上限严格为 rgba(18,24,38,0.16)≈41，
    # 随不透明度线性淡入，不做系统 Acrylic 黑底兜底
    assert FRAME_STYLE_NAMES[5] == "毛玻璃"
    for op, expect_a in ((0.0, 0), (1.0, 1), (40.0, 16), (100.0, 41)):
        img = QImage(320, 140, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        paint_outer_frame(p, 140.0, 320.0, op, style=5)
        p.end()
        c = img.pixelColor(160, 70)
        assert abs(c.alpha() - expect_a) <= 2, (op, c.alpha(), expect_a)
        if expect_a == 0:
            assert c.alpha() == 0
        if expect_a >= 16:
            # 深蓝灰轻薄底色（0.16 上限），无大片黑底
            assert c.alpha() <= 44
        if expect_a >= 35:
            assert abs(c.red() - 18) <= 16 and abs(c.green() - 24) <= 16 and abs(c.blue() - 38) <= 16, c.getRgb()
        # 圆角外保持透明、边线仍存在
        assert img.pixelColor(0, 0).alpha() == 0
        assert img.pixelColor(160, 1).alpha() > 40
    assert 41 / 255.0 <= 0.165  # 0.16 半透，不是大片深色底

    # 调律窗：幻域投影底部出现「主界面边框」10 席卡片网格（5 列 × 2 行，与背景材质卡一致）
    class _Win:
        def __init__(self, cfg):
            self._root = None
            self.cfg = cfg.clone()
            self.updates = 0
        def begin_preview(self, cfg):
            self.cfg = cfg.clone()
        def set_preview_zone(self, *a):
            pass
        def update_preview(self, cfg):
            self.cfg = cfg.clone()
            self.updates += 1
        def toggle_preview(self, *a):
            pass
        def end_preview(self):
            pass
        def apply_config(self, cfg):
            self.cfg = cfg.clone()

    work = BgCfg()
    win = _Win(work)
    dlg = SettingsDialog(None, work, win, tmp_path / "background.ini")
    dlg.show()
    qapp.processEvents()
    dlg._invalidate()
    dlg._render_content_cache()
    L = dlg._layout()
    assert L["bg_frame_title"] > L["bg_opacity_y"]
    assert L["bg_frame_cards"] > L["bg_frame_title"]
    hits = [(r, int(a)) for r, act, a in dlg._hits if act == "framestyle"]
    assert [i for _r, i in hits] == list(range(10))
    assert not any(act == "frame_toggle" for _r, act, _a in dlg._hits)
    rects = [r for r, _i in hits]
    assert all(abs(r.width() - 104.0) < 0.1 and abs(r.height() - 68.0) < 0.1 for r in rects)
    for idx, r in enumerate(rects):
        col, row = idx % 5, idx // 5
        assert abs(r.x() - (30.0 + col * 114.0)) < 0.1
        assert abs(r.y() - (L["bg_frame_cards"] + row * 76.0)) < 0.1
    assert dlg.cfg.frame_style == 0
    assert dlg.cfg.frame_sync_settings is False and dlg.cfg.frame_sync_panel is False
    # 旧的「设置 / 功能设置」同步胶囊按钮已移除
    assert not any(act in ("framesyncset", "framesyncpanel") for _r, act, _a in dlg._hits)
    # 边框样式仍可正常切换并保存
    dlg._activate("framestyle", 4)
    dlg._invalidate()
    dlg._render_content_cache()
    assert dlg.cfg.frame_style == 4 and dlg.cfg.frame_on is True
    assert win.cfg.frame_style == 4
    dlg._activate("framestyle", 1)
    assert dlg.cfg.frame_style == 1
    assert dlg.cfg.frame_sync_settings is False and dlg.cfg.frame_sync_panel is False
    dlg.close()
    qapp.processEvents()


def test_spark_monitor_panel_uses_unified_aux_background(qapp, monkeypatch):
    """监测面板不再跟随旧主界面边框开关，统一使用辅助窗口同一底座。"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    from heartwidget.config.settings import BgCfg
    from heartwidget.ui import spark_window as spark_mod
    from heartwidget.ui.spark_window import SparkWindow
    from heartwidget.ui.world_tree import MODE_SIMPLE, PanelModeStore

    blocked = []
    monkeypatch.setattr(spark_mod, "disable_acrylic", lambda w: blocked.append(w) or True)
    cfg = BgCfg(frame_style=5, bg_opacity=100.0, frame_on=True,
                frame_sync_settings=False, frame_sync_panel=False)
    sp = SparkWindow(runtime=None, mode_store=PanelModeStore(None, default=MODE_SIMPLE),
                     cfg_provider=lambda: cfg)
    sp._grow = 1.0
    sp.resize(520, 600)

    def shot():
        img = QImage(520, 600, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        sp.render(img)
        return img

    off = shot()
    assert off.pixelColor(0, 0).alpha() == 0
    center_off = off.pixelColor(260, 300).alpha()
    # 统一辅助表面默认约 90% 底色
    assert 224 <= center_off <= 236, center_off
    # 旧「设置 / 功能设置」同步开关不再影响监测面板底色
    cfg.frame_sync_settings = True
    only_settings = shot()
    assert only_settings == off
    cfg.frame_sync_settings = False
    cfg.frame_sync_panel = True
    on = shot()
    assert on == off
    # 显示监测面板时关闭系统 Acrylic，避免原生模糊在圆角外垫出黑矩形底
    sp.show()
    qapp.processEvents()
    assert blocked, "监测面板 showEvent 应禁用原生 Acrylic，圆角外才不会露黑底"
    if sp._timer is not None:
        sp._timer.stop()
    if sp._anim_timer is not None:
        sp._anim_timer.stop()
    sp.close()
    qapp.processEvents()


def test_settings_shell_base_contrast_and_zero_transparency(qapp):
    """设置页底板比主窗略实（100% 约 0.50 对比度），0% 仍然纯透。"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from heartwidget.ui.hud_motion import GLASS_ALPHA, SETTINGS_GLASS_ALPHA
    from heartwidget.ui.dialogs.hud_paint import paint_hud_shell
    from PySide6.QtCore import QRectF

    assert SETTINGS_GLASS_ALPHA > GLASS_ALPHA + 30

    def alpha_at(opacity):
        img = QImage(160, 160, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        paint_hud_shell(p, QRectF(0, 0, 160, 160), bg_opacity=opacity, border=False,
                        base_alpha=SETTINGS_GLASS_ALPHA)
        p.end()
        return img.pixelColor(80, 80).alpha()

    assert alpha_at(0) == 0
    a100 = alpha_at(100)
    assert 110 <= a100 <= 145, a100
    assert a100 > GLASS_ALPHA + 30


def test_close_button_hollow_x_shared_by_settings_panel_and_main(qapp):
    """三处关闭按钮统一为设置页的四段式空心 × + 悬停淡雾圆。"""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QImage, QPainter
    from heartwidget.ui.painters.header import HeaderLayout, paint_close_x, paint_holo_close_x
    from heartwidget.ui.dialogs.hud_paint import draw_close_button
    from PySide6.QtCore import QRectF

    def render(fn, w=40, h=40, hot=False):
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        fn(p, hot)
        p.end()
        return img

    # 四段式空心 ×：中心留缝纯透明，四象限短斜线可见
    img_a = render(lambda p, hot: paint_holo_close_x(p, 20.0, 20.0, hot=hot), hot=False)
    img_b = render(lambda p, hot: draw_close_button(
        p, QRectF(6.0, 6.0, 28.0, 28.0), hot=hot), hot=False)
    assert img_a == img_b
    assert img_a.pixelColor(20, 20).alpha() == 0
    assert img_a.pixelColor(26, 26).alpha() > 60
    assert img_a.pixelColor(26, 14).alpha() > 40
    assert img_a.pixelColor(14, 26).alpha() > 40
    assert img_a.pixelColor(14, 14).alpha() > 60

    # 悬停：中心出现极淡白色雾圆，斜线提亮
    img_hot = render(lambda p, hot: paint_holo_close_x(p, 20.0, 20.0, hot=hot), hot=True)
    assert 8 <= img_hot.pixelColor(20, 20).alpha() <= 28
    assert img_hot.pixelColor(26, 26).alpha() >= img_a.pixelColor(26, 26).alpha()

    # 主界面顶栏：中心同样留缝；悬停时出现淡雾圆
    layout = HeaderLayout(close_l=10.0, z_right=2.0, lock_l=0.0, lock_t=0.0, pal_l=0.0, zone_max=0.0)
    cx, cy = 15.0, 14.2
    main_off = render(lambda p, hot: paint_close_x(p, layout, hot=hot), 40, 30, hot=False)
    main_on = render(lambda p, hot: paint_close_x(p, layout, hot=hot), 40, 30, hot=True)
    assert main_off.pixelColor(int(cx), int(cy)).alpha() == 0
    # 主悬浮窗关闭键比设置页/监测面板的小一号（scale=0.74）：+5 处仍可见，+6 处已超出图标范围
    assert main_off.pixelColor(int(cx) + 5, int(cy) + 5).alpha() > 40
    assert main_off.pixelColor(int(cx) + 6, int(cy) + 6).alpha() == 0
    assert 8 <= main_on.pixelColor(int(cx), int(cy)).alpha() <= 28


def test_hud_dialog_shell_is_transparent_at_zero_and_continuous_at_one(qapp, tmp_path):
    """辅助窗口独立外观：主面板 bg_opacity / frame_sync 不再影响辅助窗口，改由 aux 配置控制。"""
    import types
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from heartwidget.config.settings import BgCfg
    from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore
    from heartwidget.ui import aux_theme
    from heartwidget.ui.aux_theme import AuxThemeManager
    from heartwidget.ui.dialogs.hud_shell import begin_hud_dialog, end_hud_dialog

    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_appearance.json"))
    aux_theme.set_active_manager(mgr)

    def draw(main_opacity: float, aux_opacity: int, scope: str = "settings",
             sync: bool = False) -> QImage:
        cfg = BgCfg()
        cfg.bg_opacity = main_opacity
        cfg.frame_on = True
        cfg.frame_sync_settings = sync
        cfg.frame_sync_panel = sync
        aux_cfg = AuxAppearanceConfig()
        aux_cfg.bg_opacity = aux_opacity
        mgr.preview(aux_cfg)
        owner = types.SimpleNamespace(cfg=cfg)
        img = QImage(240, 140, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        cfg2, synced, _radius = begin_hud_dialog(p, owner, 240.0, 140.0, scope=scope)
        assert synced is False
        end_hud_dialog(p, cfg2, synced, 240.0, 140.0, scope=scope)
        p.end()
        return img

    try:
        # 主界面 0% / 100% / 开启边框同步：辅助窗口保持自己的 90% 默认底色，完全隔离
        a0 = draw(0.0, 90).pixelColor(150, 100).alpha()
        a100 = draw(100.0, 90).pixelColor(150, 100).alpha()
        a_sync = draw(100.0, 90, "panel", True).pixelColor(150, 100).alpha()
        assert 224 <= a0 <= 236 and 224 <= a100 <= 236 and 224 <= a_sync <= 236, (a0, a100, a_sync)
        # 辅助配置自己的不透明度 50% / 100% 连续生效，settings/panel 两套 scope 一致
        a50 = draw(100.0, 50, "settings").pixelColor(150, 100).alpha()
        a_aux100_s = draw(100.0, 100, "settings").pixelColor(150, 100).alpha()
        a_aux100_p = draw(100.0, 100, "panel").pixelColor(150, 100).alpha()
        assert 122 <= a50 <= 134, a50
        assert 250 <= a_aux100_s <= 255 and 250 <= a_aux100_p <= 255, (a_aux100_s, a_aux100_p)
        assert a_aux100_s == a_aux100_p
    finally:
        mgr.cancel_preview()
        aux_theme.set_active_manager(prev)


def test_all_settings_windows_use_shared_hud_shell():
    """所有设置按钮打开的窗口都走统一 begin/end HUD 壳层，防止回退到旧不透明赛博底框。"""
    import inspect
    from heartwidget.ui.dialogs import (
        base_pattern_dialog, color_picker, feature_bundle_dialog, feature_info_dialog,
        feature_settings_dialog, global_presets_dialog, module_settings_dialog,
        music_logic_dialog, presets_dialog, soundwave_dialog, soul_sync_dialog,
        world_tree_style_dialog,
    )
    targets = (
        (base_pattern_dialog, "BasePatternSettingsDialog"),
        (color_picker, "ColorPickerDialog"),
        (feature_bundle_dialog, "FeatureBundleDialog"),
        (feature_info_dialog, "FeatureInfoDialog"),
        (feature_settings_dialog, "FeatureSettingsDialog"),
        (global_presets_dialog, "GlobalPresetsDialog"),
        (module_settings_dialog, "ModuleSettingsDialog"),
        (music_logic_dialog, "MusicLogicDialog"),
        (presets_dialog, "PresetsDialog"),
        (soundwave_dialog, "SoundWaveSettingsDialog"),
        (soul_sync_dialog, "SoulSyncSettingsDialog"),
        (world_tree_style_dialog, "WorldTreeStyleDialog"),
    )
    for mod, cls_name in targets:
        cls = getattr(mod, cls_name)
        src = inspect.getsource(cls.paintEvent)
        assert "begin_hud_dialog" in src, cls_name
        assert "end_hud_dialog" in src, cls_name
        assert "paint_cyber_frame" not in src, cls_name
        assert "drawPixmap(0, 0, self._bg" not in src, cls_name