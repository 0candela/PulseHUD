"""辅助窗口内部视觉 Token 层测试：派生规则、状态、公共绘制接口与主题联动。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import (  # noqa: E402
    AUX_PANEL_ROLES,
    AuxThemeManager,
    AuxVisualTokens,
    aux_border_color,
    aux_panel_path,
    aux_role_color,
    aux_role_radius,
    build_aux_tokens,
    current_tokens,
    draw_aux_panel,
    get_aux_tokens,
    resolve_aux_accent,
    set_active_manager,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def isolated_manager(tmp_path):
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_appearance.json"))
    set_active_manager(mgr)
    try:
        yield mgr
    finally:
        set_active_manager(prev)


def _luma(rgb) -> float:
    return 0.2126 * float(rgb[0]) + 0.7152 * float(rgb[1]) + 0.0722 * float(rgb[2])


def _render_panel(cfg: AuxAppearanceConfig | None = None, *, w: int = 160, h: int = 100,
                  rect: QRectF | None = None, **kwargs) -> QImage:
    tk = build_aux_tokens(cfg) if cfg is not None else build_aux_tokens()
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
    draw_aux_panel(p, rect or QRectF(6, 6, w - 12, h - 12), tokens=tk, **kwargs)
    p.end()
    return img


# ----------------------------------------------------------------------
# 1. Token 结构、默认玻璃锚定与管理器联动
# ----------------------------------------------------------------------
def test_default_glass_tokens_anchor_settings_reference():
    cfg = AuxAppearanceConfig()
    tk = build_aux_tokens(cfg)
    assert isinstance(tk, AuxVisualTokens)
    assert tk.style == "glass" and tk.bg_opacity == 90
    assert tk.surface_rgb == (32, 42, 56)
    assert tk.ink_rgb == (10, 16, 30)
    # 默认玻璃锚定设置窗现有卡片/行底色（旧代码为 rgb(10,16,30,12~28)）
    assert tk.card.getRgb() == (10, 16, 30, 16)
    assert tk.panel.getRgb() == (10, 16, 30, 28)
    assert tk.muted.getRgb() == (10, 16, 30, 12)
    assert tk.canvas.getRgb() == (7, 12, 24, 132)
    # 选中态与设置窗原有柔光青/紫/粉渐变参数一致
    assert tk.selected.getRgb() == (56, 232, 255, 26)
    assert tk.selected_alt.getRgb() == (150, 140, 250, 18)
    assert tk.selected_warm.getRgb() == (244, 114, 182, 24)
    assert tk.selected_border.getRgb() == (150, 228, 255, 64)
    assert tk.selected_glow.getRgb() == (56, 180, 235, 34)
    # 圆角从 12px 派生：panel 10 / card 8 / control 6；发丝线 0.9px
    assert tk.radius_window == 12
    assert tk.radius_panel == 10 and tk.radius_card == 8 and tk.radius_control == 6
    assert tk.hairline_width == 0.9
    assert tk.is_bright_surface is False
    assert AUX_PANEL_ROLES == ("panel", "card", "muted", "canvas")


def test_tokens_attached_to_manager_and_follow_preview_commit_cancel(tmp_path, isolated_manager):
    path = tmp_path / "aux_appearance.json"
    mgr = AuxThemeManager(AuxAppearanceStore(path))
    baseline = build_aux_tokens(AuxAppearanceConfig())
    assert mgr.tokens.to_dict() == baseline.to_dict()
    assert get_aux_tokens() is isolated_manager.tokens
    assert current_tokens() is isolated_manager.tokens

    before_obj = mgr.tokens
    mgr.begin_preview()
    draft = mgr.config.copy()
    draft.style = "dark"
    draft.bg_color = "#151B26"
    draft.bg_opacity = 82
    draft.radius = 18
    draft.border_color = "#FF5533"
    draft.border_opacity = 80
    mgr.preview(draft)
    assert mgr.tokens is not before_obj
    assert mgr.tokens.style == "dark"
    assert mgr.tokens.bg_opacity == 82
    assert mgr.tokens.radius_window == 18
    assert mgr.tokens.radius_card == 12  # 12px 上限
    assert mgr.tokens.border.red() > mgr.tokens.border.blue()
    assert mgr.tokens.card.alpha() < baseline.card.alpha()

    # 取消预览：Token 随配置一起回滚
    mgr.cancel_preview()
    assert mgr.tokens.to_dict() == baseline.to_dict()

    # 提交后落盘并保持新 Token
    mgr.begin_preview()
    mgr.preview(draft)
    mgr.commit()
    assert path.is_file()
    assert mgr.tokens.style == "dark" and mgr.tokens.bg_opacity == 82
    # 重新加载磁盘配置也同步 Token
    mgr.reload()
    assert mgr.tokens.style == "dark" and mgr.tokens.radius_window == 18

    # 恢复默认后回到基线 Token
    mgr.reset_defaults()
    assert mgr.tokens.to_dict() == baseline.to_dict()

    # 显式传配置不会污染当前管理器
    explicit = get_aux_tokens(AuxAppearanceConfig().apply_style("light"))
    assert explicit.style == "light" and explicit is not mgr.tokens

    # copy() 不共享可变的 QColor 实例
    cp = baseline.copy()
    cp.card.setAlpha(200)
    assert baseline.card.alpha() == 16


def test_explicit_token_override_and_invalid_role_fallback():
    tk = build_aux_tokens(AuxAppearanceConfig(style="custom", bg_color="#553311"))
    assert aux_role_color("card", tk).getRgb() == tk.card.getRgb()
    assert aux_role_color("unknown-role", tk).getRgb() == tk.card.getRgb()
    assert aux_border_color("panel", tk).getRgb() == tk.border.getRgb()
    assert aux_border_color("muted", tk).getRgb() == tk.card_border.getRgb()
    assert aux_role_radius("unknown-role", tk) == tk.radius_card
    path = aux_panel_path(QRectF(0, 0, 100, 60), role="unknown-role", tokens=tk)
    assert path.boundingRect().width() == pytest.approx(100.0)
    assert path.boundingRect().height() == pytest.approx(60.0)


# ----------------------------------------------------------------------
# 2. 颜色 / 透明度 / 边框 / 圆角联动与浅色、自定义亮色、低透明度
# ----------------------------------------------------------------------
def test_tokens_link_bg_color_opacity_border_and_radius():
    base = build_aux_tokens(AuxAppearanceConfig())
    custom = AuxAppearanceConfig(
        style="custom",
        bg_color="#336699",
        bg_opacity=60,
        border_color="#FF2200",
        border_opacity=90,
        border_width=3,
        radius=20,
    )
    tk = build_aux_tokens(custom)
    # 背景颜色：底板墨色由 bg_color 派生（#336699 偏蓝）
    assert tk.surface_rgb == (51, 102, 153)
    assert tk.ink_rgb == (16, 39, 83)
    assert tk.card.blue() > tk.card.red()
    assert tk.card.red() != base.card.red()
    # 背景不透明度：内部底板 Alpha 降低但仍保留可见层次
    assert tk.card.alpha() < base.card.alpha()
    assert tk.panel.alpha() < base.panel.alpha()
    assert tk.card.alpha() >= 5 and tk.panel.alpha() >= 10
    # 边框颜色与透明度联动
    assert tk.border.red() > tk.border.blue()
    assert tk.border.alpha() > base.border.alpha()
    assert tk.border.alpha() >= 14 and tk.border.alpha() <= 96
    # 圆角与边框粗细联动（内部圆角有上限，避免小卡片过圆）
    assert tk.radius_window == 20
    assert tk.radius_panel == 16 and tk.radius_card == 12 and tk.radius_control == 10
    assert tk.hairline_width == 1.2 and tk.hairline_width > base.hairline_width

    # 低透明度 50%：Token Alpha 继续下降且不归零
    low = AuxAppearanceConfig()
    low.bg_opacity = 50
    tl = build_aux_tokens(low)
    assert tl.card.alpha() < base.card.alpha() and tl.card.alpha() >= 5
    assert tl.panel.alpha() < base.panel.alpha() and tl.panel.alpha() >= 10
    assert tl.muted.alpha() < base.muted.alpha() and tl.muted.alpha() >= 4
    assert tl.selected.alpha() < base.selected.alpha() and tl.selected.alpha() >= 10
    assert base.alpha_for(16) == 16
    assert 5 <= tl.alpha_for(16) < base.alpha_for(16)

    # 暖色背景派生暖色墨色
    warm = build_aux_tokens(AuxAppearanceConfig(style="custom", bg_color="#553311"))
    assert warm.card.red() > warm.card.blue()
    assert warm.card.red() > base.card.red() and warm.card.blue() < base.card.blue()

    # 关闭边框或边框透明度为 0：中性边框透明
    off = AuxAppearanceConfig()
    off.border_on = False
    to = build_aux_tokens(off)
    assert to.border.alpha() == 0 and to.border_strong.alpha() == 0
    assert to.card_border.alpha() == 0 and to.hover_border.alpha() == 0
    zero = AuxAppearanceConfig()
    zero.border_opacity = 0
    tz = build_aux_tokens(zero)
    assert tz.border.alpha() == 0 and tz.card_border.alpha() == 0

    # 圆角 0 时全部为直角
    square = AuxAppearanceConfig()
    square.radius = 0
    ts = build_aux_tokens(square)
    assert (ts.radius_window, ts.radius_panel, ts.radius_card, ts.radius_control) == (0, 0, 0, 0)


def test_light_and_bright_custom_tokens_keep_dark_readable_panels():
    light = AuxAppearanceConfig().apply_style("light")
    tl = build_aux_tokens(light)
    assert tl.style == "light"
    assert tl.surface_rgb == (220, 231, 243)
    # 浅色预设按内层阅读雾合成有效底色
    assert tl.effective_rgb != tl.surface_rgb
    assert _luma(tl.effective_rgb) < _luma(tl.surface_rgb) - 60
    assert tl.ink_rgb == (10, 16, 30)
    assert tl.card.alpha() >= 16 and tl.panel.alpha() >= 28
    assert _luma(tl.card.getRgb()[:3]) < tl.surface_luma * 0.5
    assert tl.canvas.alpha() >= 94 and _luma(tl.canvas.getRgb()[:3]) < 40

    # 自定义亮色：自动切换深色阅读底板并提高 Alpha；低透明度也保底可读
    bright = AuxAppearanceConfig(style="custom", bg_color="#F2F4F7", bg_opacity=90)
    tb = build_aux_tokens(bright)
    assert tb.is_bright_surface is True
    assert tb.card.alpha() >= 84 and tb.panel.alpha() >= 110 and tb.muted.alpha() >= 54
    assert _luma(tb.card.getRgb()[:3]) < 40
    assert _luma(tb.canvas.getRgb()[:3]) < 40
    low_bright = AuxAppearanceConfig(style="custom", bg_color="#F2F4F7", bg_opacity=50)
    tlb = build_aux_tokens(low_bright)
    assert tlb.is_bright_surface is True
    assert tlb.card.alpha() >= 84 and tlb.panel.alpha() >= 110

    # 默认深色表面不触发亮色保护
    assert build_aux_tokens(AuxAppearanceConfig()).is_bright_surface is False


def test_tokens_preserve_semantic_accents():
    tk = build_aux_tokens()
    success = tk.accent_for("success")
    warning = tk.accent_for("warning")
    danger = tk.accent_for("danger")
    assert success.green() > success.red() and success.green() > success.blue()
    assert warning.red() > 200 and warning.green() > 150 and warning.blue() < 120
    assert danger.red() > 240 and danger.green() < 140 and danger.blue() < 160
    assert tk.accent_for("selected").getRgb()[:3] == (56, 232, 255)
    assert tk.accent_for("primary").getRgb()[:3] == (56, 232, 255)
    # 传入 QColor 时原样保留；语义名可解析
    assert resolve_aux_accent("danger", tk).getRgb()[:3] == danger.getRgb()[:3]
    custom = QColor(12, 200, 90)
    assert resolve_aux_accent(custom, tk).getRgb() == custom.getRgb()


# ----------------------------------------------------------------------
# 3. draw_aux_panel 公共绘制接口：角色、状态、边框、圆角、主题联动
# ----------------------------------------------------------------------
def test_draw_aux_panel_roles_and_default_alpha(qapp):
    card = _render_panel(role="card")
    panel = _render_panel(role="panel")
    muted = _render_panel(role="muted")
    canvas = _render_panel(role="canvas")
    # 低 Alpha 预乘位图存在 1~2 级量化误差：Alpha 精确校验，色相/明度按范围校验
    cc = card.pixelColor(80, 50)
    pc = panel.pixelColor(80, 50)
    mc = muted.pixelColor(80, 50)
    cv = canvas.pixelColor(80, 50)
    assert cc.alpha() == 16 and cc.red() <= 20 and cc.blue() > cc.red()
    assert pc.alpha() == 28 and pc.red() <= 20 and pc.blue() > pc.red()
    assert mc.alpha() == 12 and mc.red() <= 20 and mc.blue() > mc.red()
    assert cv.alpha() == 132 and 4 <= cv.red() <= 16 and 8 <= cv.green() <= 20 and 18 <= cv.blue() <= 32
    assert pc.alpha() > cc.alpha() > mc.alpha()


def test_draw_aux_panel_states_hover_selected_disabled(qapp):
    base = _render_panel(role="card")
    hover = _render_panel(role="card", hover=True)
    disabled = _render_panel(role="card", disabled=True)
    selected = _render_panel(role="card", selected=True)
    danger_selected = _render_panel(role="card", selected=True, accent="danger")

    bc, hc = base.pixelColor(80, 50), hover.pixelColor(80, 50)
    assert hc.alpha() > bc.alpha()
    assert _luma(hc.getRgb()[:3]) > _luma(bc.getRgb()[:3])
    dc = disabled.pixelColor(80, 50)
    assert dc.alpha() < bc.alpha() and dc.alpha() >= 4

    # 选中态：低透明度强调色渐变 + 选中描边，不再是普通底灰
    sc = selected.pixelColor(80, 50)
    assert sc.alpha() > bc.alpha() and sc.blue() > sc.red()
    assert selected.pixelColor(80, 6).getRgb() != base.pixelColor(80, 6).getRgb()
    # 传入语义强调色只改变选中态强调色，不改变中性卡片色
    qc = danger_selected.pixelColor(80, 50)
    assert qc.red() > qc.blue()
    assert danger_selected.pixelColor(80, 6).red() > selected.pixelColor(80, 6).red()


def test_draw_aux_panel_border_toggle_radius_and_glow(qapp):
    border_on = _render_panel(role="card", border=True)
    border_off = _render_panel(role="card", border=False)
    assert border_on.pixelColor(80, 50).getRgb() == border_off.pixelColor(80, 50).getRgb()
    assert border_on.pixelColor(80, 6).getRgb() != border_off.pixelColor(80, 6).getRgb()

    # 圆角显式参数与角色 Token：radius 0 四角填充；radius 24 四角透明
    square = _render_panel(role="card", radius=0)
    round_img = _render_panel(role="card", radius=24)
    assert square.pixelColor(7, 7).alpha() > 0
    assert round_img.pixelColor(7, 7).alpha() == 0
    assert round_img.pixelColor(80, 50).alpha() > 0

    # 非选中态开启 glow 会产生强调色柔光描边，但内容区底色不变
    plain = _render_panel(role="card", hover=False)
    glowing = _render_panel(role="card", glow=True, accent="success")
    assert plain.pixelColor(80, 50).getRgb() == glowing.pixelColor(80, 50).getRgb()
    assert plain.pixelColor(80, 5).getRgb() != glowing.pixelColor(80, 5).getRgb()


def test_draw_aux_panel_follows_theme_tokens_and_low_opacity(qapp):
    default_card = _render_panel(AuxAppearanceConfig(), role="card")
    custom_card = _render_panel(
        AuxAppearanceConfig(style="custom", bg_color="#336699", bg_opacity=70, radius=20),
        role="card",
    )
    low_card = _render_panel(AuxAppearanceConfig(bg_opacity=50), role="card")
    light_panel = _render_panel(AuxAppearanceConfig().apply_style("light"), role="panel")
    dark_panel = _render_panel(AuxAppearanceConfig(), role="panel")

    dc = default_card.pixelColor(80, 50)
    cc = custom_card.pixelColor(80, 50)
    lc = low_card.pixelColor(80, 50)
    assert cc.blue() > cc.red() and cc.getRgb() != dc.getRgb()
    assert cc.alpha() < dc.alpha() and cc.alpha() >= 5
    assert lc.alpha() < dc.alpha() and lc.alpha() >= 5
    # 浅色预设内部面板 Alpha 更高、与默认玻璃面板颜色不同
    assert light_panel.pixelColor(80, 50).alpha() > dark_panel.pixelColor(80, 50).alpha()

    # 自定义边框颜色会体现在边缘像素
    red_border_cfg = AuxAppearanceConfig(
        style="custom", bg_color="#202A38", border_color="#FF2020", border_opacity=100, radius=0
    )
    red_img = _render_panel(red_border_cfg, role="card")
    red_edge = red_img.pixelColor(80, 6)
    assert red_edge.red() > red_edge.blue() and red_edge.red() > 120

    # 关闭边框：绘制结果不再带描边
    no_border_cfg = AuxAppearanceConfig()
    no_border_cfg.border_on = False
    img_b = _render_panel(no_border_cfg, role="card", border=True)
    img_n = _render_panel(no_border_cfg, role="card", border=False)
    assert img_b.pixelColor(80, 6).getRgb() == img_n.pixelColor(80, 6).getRgb()

    # 非正矩形安全返回空路径，不抛异常
    empty = _render_panel(rect=QRectF(0, 0, 0, 0), role="card")
    assert empty.pixelColor(1, 1).alpha() == 0