"""PresetsDialog 动态 QSS 主题适配专项测试（第四阶段 L3）。

覆盖：
  · 静态模块级 _PRESET_QSS 已移除，QSS 由现有 AuxVisualTokens / current_tokens() 动态生成；
  · 默认主题（glass）以及 dark / light / custom 四套主题的 QSS 生成与 Token 映射；
  · 自定义亮色底（is_bright_surface）自动切换深墨文字，避免白字失读；
  · 保留原字体、字号、圆角、内边距及功能语义色（accent / primary / hover / disabled）；
  · preview 立即刷新、commit 正确保持并落盘、cancel_preview 恢复原主题；
  · 强制 repolish（unpolish + polish + update）覆盖窗口自身及全部 8 个 QLabel / 15 个 QPushButton，
    并通过 Qt StyleChange 事件与真实渲染像素变化验证刷新链路（不只是 QSS 字符串变化）；
  · 主题切换不改变窗口布局、尺寸、控件数量/类型/对象身份，不改变业务状态与交互行为；
  · 窗口关闭 / 销毁后无异常回调、无遗留信号连接、不产生重复注册；
  · 未创建第二套主题管理器，不修改共享 aux_theme 管理器及其他文件。
  所有配置读写均在 pytest tmp_path 临时目录中进行，不触碰真实用户数据。
"""

from __future__ import annotations

import dataclasses
import gc
import hashlib
import os
import re
import weakref
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton  # noqa: E402

from heartwidget.config.aux_appearance import AuxAppearanceConfig, AuxAppearanceStore  # noqa: E402
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import (  # noqa: E402
    AuxThemeManager, build_aux_tokens, current_tokens, set_active_manager,
)
from heartwidget.ui.dialogs import presets_dialog as pd  # noqa: E402
from heartwidget.ui.dialogs.base import GlassDialog  # noqa: E402
from heartwidget.ui.dialogs.presets_dialog import PresetsDialog  # noqa: E402
from heartwidget.ui.theme import ensure_fonts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PW, PH = 480, 420

THEME_CONFIGS = {
    "glass": AuxAppearanceConfig().apply_style("glass"),
    "dark": AuxAppearanceConfig().apply_style("dark"),
    "light": AuxAppearanceConfig().apply_style("light"),
    "custom": AuxAppearanceConfig(
        style="custom", bg_color="#4A3B66", bg_opacity=90,
        border_color="#9E8CC7", border_opacity=55,
    ),
}
BRIGHT_CUSTOM = AuxAppearanceConfig(
    style="custom", bg_color="#F2E8D5", bg_opacity=90,
    border_color="#8C7B5A", border_opacity=55,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    ensure_fonts()
    yield app


@pytest.fixture()
def isolated_manager(tmp_path):
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_appearance.json"))
    set_active_manager(mgr)
    try:
        yield mgr
    finally:
        try:
            mgr.cancel_preview()
        except Exception:
            pass
        set_active_manager(prev)


# ----------------------------------------------------------------------
# 辅助对象与工具
# ----------------------------------------------------------------------
def _make_bgcfg() -> BgCfg:
    cfg = BgCfg()
    cfg.bgp_on = [True, True, False, True, False]
    cfg.mode = "color"
    cfg.c1, cfg.c2, cfg.c3 = "FF010203", "FF040506", "FF070809"
    cfg.angle = 77
    cfg.bgstyle = 2
    cfg.image = ""
    return cfg


class _FakeWindow:
    """只提供 PresetsDialog 所需的 committed_cfg 与 apply_config 接口。"""

    def __init__(self, cfg: BgCfg | None = None) -> None:
        self._cfg = cfg if cfg is not None else _make_bgcfg()
        self.applied: list[dict] = []

    @property
    def committed_cfg(self) -> BgCfg:
        return self._cfg

    def apply_config(self, new_cfg: BgCfg) -> None:
        self._cfg = new_cfg
        self.applied.append(dataclasses.asdict(new_cfg))


def _make_dialog(qapp, tmp_path, window=None, *, show=True, cfg_name="background.ini"):
    win = window if window is not None else _FakeWindow()
    cfg_path = tmp_path / cfg_name
    dlg = PresetsDialog(None, win, str(cfg_path))
    if show:
        dlg.show()
        qapp.processEvents()
        dlg.grab()  # 触发 paintEvent 中的 begin_hud_dialog 注册
        qapp.processEvents()
        qapp.processEvents()
    return dlg, win, cfg_path


def _dispose_dialog(dlg, qapp) -> None:
    try:
        dlg.close()
    except Exception:
        pass
    try:
        dlg.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    except Exception:
        pass
    qapp.processEvents()


def _all_widgets(dlg) -> list:
    return [dlg] + list(dlg.findChildren(QLabel)) + list(dlg.findChildren(QPushButton))


def _inventory(dlg) -> list[dict]:
    out = []
    for w in dlg.findChildren(QLabel) + dlg.findChildren(QPushButton):
        out.append({
            "cls": type(w).__name__,
            "objectName": w.objectName(),
            "text": w.text(),
            "geometry": list(w.geometry().getRect()),
            "font": [w.font().family(), round(w.font().pointSizeF(), 2), bool(w.font().bold())],
            "fixed_width": int(w.minimumWidth()) if w.minimumWidth() == w.maximumWidth() else None,
        })
    out.sort(key=lambda d: (d["cls"], d["geometry"][1], d["geometry"][0], d["text"]))
    return out


def _row_widgets(dlg, idx: int) -> tuple[QLabel, QPushButton, QPushButton, QPushButton]:
    outer = dlg.layout()
    row = outer.itemAt(2 + idx).layout()
    return (
        row.itemAt(0).widget(),
        row.itemAt(1).widget(),
        row.itemAt(2).widget(),
        row.itemAt(3).widget(),
    )


def _grab_image(widget) -> QImage:
    return widget.grab().toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)


def _img_digest(img: QImage) -> str:
    conv = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    return hashlib.sha256(conv.constBits().tobytes()).hexdigest()


def _diff_pixels(a: QImage, b: QImage) -> int:
    if (a.width(), a.height()) != (b.width(), b.height()):
        return -1
    ba = a.convertToFormat(QImage.Format_ARGB32_Premultiplied).constBits().tobytes()
    bb = b.convertToFormat(QImage.Format_ARGB32_Premultiplied).constBits().tobytes()
    return sum(1 for i in range(0, len(ba), 4) if ba[i:i + 4] != bb[i:i + 4])


# ----------------------------------------------------------------------
# QSS 解析与期望值
# ----------------------------------------------------------------------
def _rule(qss: str, selector: str) -> str:
    m = re.search(rf"(?:^|\n){re.escape(selector)}\s*\{{([^}}]*)\}}", qss)
    assert m, f"QSS 缺少规则 {selector!r}:\n{qss}"
    return m.group(1)


def _prop(body: str, name: str) -> str:
    m = re.search(rf"(?:^|;)\s*{re.escape(name)}\s*:\s*([^;]+);", body)
    assert m, f"QSS 规则缺少属性 {name!r}: {body!r}"
    return m.group(1).strip()


def _rgba(r: int, g: int, b: int, a: int) -> str:
    return f"rgba({int(r)},{int(g)},{int(b)},{int(a)})"


def _color_rgba(c, alpha: int | None = None) -> str:
    a = c.alpha() if alpha is None else int(alpha)
    return _rgba(c.red(), c.green(), c.blue(), a)


def _expected_fg(tk, toward_light: float) -> str:
    t = max(0.0, min(1.0, float(toward_light)))
    if tk.is_bright_surface:
        dark, light = tk.ink_rgb, tk.surface_rgb
        r, g, b = (int(round(dark[i] + (light[i] - dark[i]) * (1.0 - t))) for i in range(3))
    else:
        base = tk.effective_rgb
        r, g, b = (int(round(base[i] + (255 - base[i]) * t)) for i in range(3))
    return _rgba(r, g, b, 255)


def _assert_qss_matches_tokens(qss: str, tk) -> None:
    label = _rule(qss, "QLabel")
    assert _prop(label, "color") == _expected_fg(tk, 0.78)
    assert _prop(label, "background") == "transparent"
    assert _prop(label, "font-family") == '"Microsoft YaHei UI"'
    assert _prop(label, "font-size") == "12px"

    title = _rule(qss, "QLabel#titleLabel")
    assert _prop(title, "color") == _expected_fg(tk, 0.95)
    assert _prop(title, "font-size") == "16px"
    assert _prop(title, "font-weight") == "bold"

    dim = _rule(qss, "QLabel#dimLabel")
    assert _prop(dim, "color") == _expected_fg(tk, 0.60)

    btn = _rule(qss, "QPushButton")
    assert _prop(btn, "background") == _color_rgba(tk.card)
    assert _prop(btn, "color") == _expected_fg(tk, 0.86)
    assert _prop(btn, "border") == f"1px solid {_color_rgba(tk.accent, tk.alpha_for(38))}"
    assert _prop(btn, "border-radius") == "9px"
    assert _prop(btn, "padding") == "5px 12px"
    assert _prop(btn, "font-family") == '"Microsoft YaHei UI"'
    assert _prop(btn, "font-size") == "12px"

    hover = _rule(qss, "QPushButton:hover")
    assert _prop(hover, "border-color") == _color_rgba(tk.accent, tk.alpha_for(120))
    assert _prop(hover, "background") == _color_rgba(tk.hover)
    assert _prop(hover, "color") == _expected_fg(tk, 0.99)

    disabled = _rule(qss, "QPushButton:disabled")
    assert _prop(disabled, "color") == _expected_fg(tk, 0.42)
    assert _prop(disabled, "border-color") == _color_rgba(tk.card_border)
    assert _prop(disabled, "background") == _color_rgba(tk.disabled)

    primary = _rule(qss, "QPushButton#primaryButton")
    assert _prop(primary, "background") == _color_rgba(tk.selected)
    assert _prop(primary, "color") == _expected_fg(tk, 0.95)
    assert _prop(primary, "font-weight") == "bold"
    assert _prop(primary, "border") == f"1px solid {_color_rgba(tk.accent, tk.alpha_for(120))}"

    primary_hover = _rule(qss, "QPushButton#primaryButton:hover")
    assert _prop(primary_hover, "background") == _color_rgba(tk.accent, tk.alpha_for(42))

    # 不再残留 L2 之前的静态硬编码色值
    for legacy in ("#cbd8e8", "#eef7ff", "#8fa4bf", "#d6e4f5", "#6d8099",
                   "rgba(120,220,255,38)", "rgba(120,232,255,120)",
                   "rgba(120,140,168,24)", "rgba(255,255,255,14)"):
        assert legacy not in qss, f"QSS 仍含旧静态色 {legacy}"


def _rgba_luma(value: str) -> float:
    m = re.fullmatch(r"rgba\((\d+),(\d+),(\d+),(\d+)\)", value)
    assert m, value
    r, g, b = (int(m.group(i)) for i in (1, 2, 3))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


class _StyleProbe(QObject):
    """记录各控件收到的 Qt 样式刷新事件（StyleChange）。"""

    def __init__(self) -> None:
        super().__init__()
        self.style_changed: dict[int, int] = {}
        self.polished: dict[int, int] = {}

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if ev.type() == QEvent.Type.StyleChange:
            self.style_changed[id(obj)] = self.style_changed.get(id(obj), 0) + 1
        elif ev.type() == QEvent.Type.Polish:
            self.polished[id(obj)] = self.polished.get(id(obj), 0) + 1
        return False


def _install_probe(widgets: list) -> _StyleProbe:
    probe = _StyleProbe()
    for w in widgets:
        w.installEventFilter(probe)
    return probe


# ----------------------------------------------------------------------
# 1. 静态 _PRESET_QSS 移除 / 单主题管理器架构
# ----------------------------------------------------------------------
def test_static_module_qss_removed_and_single_theme_manager_architecture(qapp, isolated_manager, tmp_path):
    assert not hasattr(pd, "_PRESET_QSS")
    src = Path(pd.__file__).resolve().read_text(encoding="utf-8")
    assert Path(pd.__file__).resolve() == ROOT / "heartwidget/ui/dialogs/presets_dialog.py"
    assert "_PRESET_QSS" not in src
    assert "AuxThemeManager(" not in src
    assert "class AuxThemeManager" not in src
    assert "build_aux_tokens" not in src
    assert "current_tokens" in src

    for helper in ("_on_aux_theme_changed", "_apply_theme_qss", "_repolish_widget"):
        assert callable(getattr(PresetsDialog, helper))
    assert issubclass(PresetsDialog, GlassDialog)

    dlg, _, _ = _make_dialog(qapp, tmp_path, show=False)
    try:
        assert isinstance(dlg.styleSheet(), str) and len(dlg.styleSheet()) > 100
        assert dlg._theme_tokens.style == "glass"
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 2. 默认主题（glass）QSS 生成
# ----------------------------------------------------------------------
def test_default_theme_qss_generated_from_current_tokens(qapp, isolated_manager, tmp_path):
    tk = current_tokens()
    assert tk.style == "glass"
    assert isolated_manager.preview_active is False
    dlg, _, _ = _make_dialog(qapp, tmp_path)
    try:
        qss = dlg.styleSheet()
        assert qss == pd._preset_qss(tk)
        assert qss == pd._preset_qss()
        assert dlg._theme_tokens.to_dict() == tk.to_dict()
        _assert_qss_matches_tokens(qss, tk)
        # 语义色保留：主按钮强调色与禁用/悬停底板互不相同，不是统一灰色
        btn = _rule(qss, "QPushButton")
        hover = _rule(qss, "QPushButton:hover")
        disabled = _rule(qss, "QPushButton:disabled")
        assert _prop(btn, "background") != _prop(hover, "background")
        assert _prop(btn, "background") != _prop(disabled, "background")
        assert _prop(btn, "border") != _prop(disabled, "border-color")
        assert _prop(btn, "border").endswith(_color_rgba(tk.accent, tk.alpha_for(38)))
        assert _prop(disabled, "border-color") == _color_rgba(tk.card_border)
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 3/4/5/6. 四主题 QSS 生成（glass / dark / light / custom）
# ----------------------------------------------------------------------
@pytest.mark.parametrize("theme", ["glass", "dark", "light", "custom"])
def test_qss_generated_for_each_theme(qapp, isolated_manager, tmp_path, theme):
    isolated_manager.preview(THEME_CONFIGS[theme])
    tk = current_tokens()
    assert tk.style == theme
    dlg, _, _ = _make_dialog(qapp, tmp_path, cfg_name=f"background_{theme}.ini")
    try:
        qss = dlg.styleSheet()
        assert qss == pd._preset_qss(tk)
        assert qss == pd._preset_qss()
        assert dlg._theme_tokens.to_dict() == tk.to_dict()
        _assert_qss_matches_tokens(qss, tk)
        for other in THEME_CONFIGS:
            if other == theme:
                continue
            other_tk = build_aux_tokens(THEME_CONFIGS[other])
            assert qss != pd._preset_qss(other_tk)
    finally:
        _dispose_dialog(dlg, qapp)


def test_bright_custom_surface_uses_dark_ink_qss(qapp, isolated_manager, tmp_path):
    isolated_manager.preview(BRIGHT_CUSTOM)
    tk = current_tokens()
    assert tk.style == "custom" and tk.is_bright_surface is True
    dlg, _, _ = _make_dialog(qapp, tmp_path)
    try:
        qss = dlg.styleSheet()
        assert qss == pd._preset_qss(tk)
        _assert_qss_matches_tokens(qss, tk)
        for sel, prop in (("QLabel", "color"), ("QLabel#titleLabel", "color"),
                          ("QLabel#dimLabel", "color"), ("QPushButton", "color"),
                          ("QPushButton:hover", "color")):
            val = _prop(_rule(qss, sel), prop)
            assert _rgba_luma(val) < 140, f"亮色自定义底应切深墨文字: {sel} {prop}={val}"
        # 禁用态允许更浅的置灰字，但仍须明显深于亮色底
        dis_val = _prop(_rule(qss, "QPushButton:disabled"), "color")
        assert _rgba_luma(dis_val) < 160
        assert _rgba_luma(dis_val) < tk.surface_luma - 60
        # 不是把四主题统一成灰色：边框仍是 Token 强调色
        btn = _rule(qss, "QPushButton")
        assert _prop(btn, "border") == f"1px solid {_color_rgba(tk.accent, tk.alpha_for(38))}"
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 7. preview 立即刷新 + 实际样式刷新链路 + 四主题渲染互异
# ----------------------------------------------------------------------
def test_preview_immediately_updates_qss_repolishes_and_repaints(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    dlg, win, _ = _make_dialog(qapp, tmp_path)
    try:
        assert mgr.window_count() == 1
        widgets = _all_widgets(dlg)
        assert len(widgets) == 24  # 1 窗口 + 8 QLabel + 15 QPushButton
        lbl_title = widgets[1]
        save0 = _row_widgets(dlg, 0)[1]
        disabled_apply = dlg._rows[2]
        assert disabled_apply.isEnabled() is False

        initial_qss = dlg.styleSheet()
        assert initial_qss == pd._preset_qss(current_tokens())
        initial_dlg_img = _grab_image(dlg)
        initial_btn_img = _grab_image(save0)
        initial_dis_img = _grab_image(disabled_apply)
        initial_title_img = _grab_image(lbl_title)

        # spy repolish（构造阶段已完成，之后从 0 开始计数）
        repolish_calls: list[int] = []
        orig_repolish = dlg._repolish_widget

        def spy_repolish(widget):
            repolish_calls.append(id(widget))
            orig_repolish(widget)

        dlg._repolish_widget = spy_repolish
        probe = _install_probe(widgets)

        # preview dark：在 preview 返回后、processEvents 之前立即检查（同步 changed 链路）
        mgr.preview(THEME_CONFIGS["dark"])
        dark_tk = current_tokens()
        assert dark_tk.style == "dark"
        dark_qss = pd._preset_qss(dark_tk)
        assert dlg.styleSheet() == dark_qss
        assert dlg.styleSheet() != initial_qss
        assert dlg._theme_tokens.to_dict() == dark_tk.to_dict()
        _assert_qss_matches_tokens(dlg.styleSheet(), dark_tk)
        assert sorted(repolish_calls) == sorted(id(w) for w in widgets)
        assert len(repolish_calls) == 24 and len(set(repolish_calls)) == 24
        assert all(probe.style_changed.get(id(w), 0) >= 1 for w in widgets)

        qapp.processEvents()
        dark_dlg_img = _grab_image(dlg)
        dark_btn_img = _grab_image(save0)
        dark_dis_img = _grab_image(disabled_apply)
        dark_title_img = _grab_image(lbl_title)
        assert _img_digest(dark_dlg_img) != _img_digest(initial_dlg_img)
        assert _img_digest(dark_btn_img) != _img_digest(initial_btn_img)
        assert _img_digest(dark_dis_img) != _img_digest(initial_dis_img)
        assert _img_digest(dark_title_img) != _img_digest(initial_title_img)
        assert _diff_pixels(initial_btn_img, dark_btn_img) > 50
        assert _diff_pixels(initial_dis_img, dark_dis_img) > 30
        assert _diff_pixels(initial_title_img, dark_title_img) > 30
        assert _diff_pixels(initial_dlg_img, dark_dlg_img) > 5000

        # preview light / custom：每次均立即刷新并产生不同的实际渲染
        repolish_calls.clear()
        mgr.preview(THEME_CONFIGS["light"])
        light_tk = current_tokens()
        light_qss = pd._preset_qss(light_tk)
        assert light_tk.style == "light" and dlg.styleSheet() == light_qss
        assert len(repolish_calls) == 24 and len(set(repolish_calls)) == 24
        qapp.processEvents()
        light_dlg_img = _grab_image(dlg)
        light_btn_img = _grab_image(save0)
        light_dis_img = _grab_image(disabled_apply)
        light_title_img = _grab_image(lbl_title)
        assert _diff_pixels(dark_btn_img, light_btn_img) > 50
        assert _diff_pixels(dark_dis_img, light_dis_img) > 30
        assert _diff_pixels(dark_dlg_img, light_dlg_img) > 5000

        repolish_calls.clear()
        mgr.preview(THEME_CONFIGS["custom"])
        custom_tk = current_tokens()
        custom_qss = pd._preset_qss(custom_tk)
        assert custom_tk.style == "custom" and dlg.styleSheet() == custom_qss
        assert len(repolish_calls) == 24 and len(set(repolish_calls)) == 24
        qapp.processEvents()
        custom_dlg_img = _grab_image(dlg)
        custom_btn_img = _grab_image(save0)
        custom_dis_img = _grab_image(disabled_apply)
        custom_title_img = _grab_image(lbl_title)
        assert _diff_pixels(light_btn_img, custom_btn_img) > 50
        assert _diff_pixels(light_dis_img, custom_dis_img) > 30
        assert _diff_pixels(light_dlg_img, custom_dlg_img) > 5000

        # 四主题：QSS、窗口渲染、启用按钮、禁用按钮、标题文字均互不相同
        qss_set = {initial_qss, dark_qss, light_qss, custom_qss}
        assert len(qss_set) == 4
        assert len({_img_digest(i) for i in (initial_dlg_img, dark_dlg_img, light_dlg_img, custom_dlg_img)}) == 4
        assert len({_img_digest(i) for i in (initial_btn_img, dark_btn_img, light_btn_img, custom_btn_img)}) == 4
        assert len({_img_digest(i) for i in (initial_dis_img, dark_dis_img, light_dis_img, custom_dis_img)}) == 4
        assert len({_img_digest(i) for i in (initial_title_img, dark_title_img, light_title_img, custom_title_img)}) == 4

        # cancel_preview 回滚到 preview 前的 glass：QSS 与全部渲染像素精确恢复
        repolish_calls.clear()
        mgr.cancel_preview()
        assert mgr.preview_active is False
        assert current_tokens().style == "glass"
        assert dlg.styleSheet() == initial_qss
        assert dlg._theme_tokens.to_dict() == current_tokens().to_dict()
        assert len(repolish_calls) == 24 and len(set(repolish_calls)) == 24
        qapp.processEvents()
        back_dlg_img = _grab_image(dlg)
        back_btn_img = _grab_image(save0)
        back_dis_img = _grab_image(disabled_apply)
        assert _img_digest(back_dlg_img) == _img_digest(initial_dlg_img)
        assert _img_digest(back_btn_img) == _img_digest(initial_btn_img)
        assert _img_digest(back_dis_img) == _img_digest(initial_dis_img)
        assert win.applied == []
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 8. commit 保持 + 落盘 + 新窗口继承
# ----------------------------------------------------------------------
def test_commit_keeps_qss_persists_theme_and_new_window_inherits(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    dlg, _, _ = _make_dialog(qapp, tmp_path)
    dlg2 = None
    try:
        repolish_calls: list[int] = []
        orig_repolish = dlg._repolish_widget

        def spy_repolish(widget):
            repolish_calls.append(id(widget))
            orig_repolish(widget)

        dlg._repolish_widget = spy_repolish

        mgr.preview(THEME_CONFIGS["dark"])
        dark_qss = pd._preset_qss(current_tokens())
        qapp.processEvents()
        dark_img = _grab_image(dlg)
        dark_btn_img = _grab_image(_row_widgets(dlg, 0)[1])
        assert dlg.styleSheet() == dark_qss
        assert mgr.preview_active is True

        repolish_calls.clear()
        mgr.commit()
        assert mgr.preview_active is False
        assert mgr.config.style == "dark"
        assert mgr.saved_config.style == "dark"
        assert (tmp_path / "aux_appearance.json").is_file()
        stored = AuxAppearanceStore(tmp_path / "aux_appearance.json").load()
        assert stored.style == "dark"
        assert current_tokens().style == "dark"
        assert dlg.styleSheet() == dark_qss == pd._preset_qss(current_tokens())
        assert dlg._theme_tokens.to_dict() == current_tokens().to_dict()
        assert sorted(repolish_calls) == sorted(id(w) for w in _all_widgets(dlg))
        qapp.processEvents()
        assert _img_digest(_grab_image(dlg)) == _img_digest(dark_img)
        assert _img_digest(_grab_image(_row_widgets(dlg, 0)[1])) == _img_digest(dark_btn_img)

        # commit 后新建窗口直接继承已提交主题
        dlg2 = PresetsDialog(None, _FakeWindow(), str(tmp_path / "background2.ini"))
        assert dlg2.styleSheet() == dark_qss
        assert dlg2._theme_tokens.style == "dark"

        # preview light 后取消：回到最近一次 commit 的 dark
        mgr.preview(THEME_CONFIGS["light"])
        light_qss = pd._preset_qss(current_tokens())
        assert current_tokens().style == "light"
        assert dlg.styleSheet() == light_qss and dlg.styleSheet() != dark_qss
        mgr.cancel_preview()
        assert current_tokens().style == "dark"
        assert mgr.config.style == "dark"
        assert dlg.styleSheet() == dark_qss
        qapp.processEvents()
        assert _img_digest(_grab_image(dlg)) == _img_digest(dark_img)
        assert _img_digest(_grab_image(_row_widgets(dlg, 0)[1])) == _img_digest(dark_btn_img)

        # 未经 preview、直接 commit(light)：同样立即刷新 QSS / repolish / 实际渲染并落盘
        repolish_calls.clear()
        mgr.commit(THEME_CONFIGS["light"])
        assert mgr.preview_active is False and mgr.config.style == "light"
        assert AuxAppearanceStore(tmp_path / "aux_appearance.json").load().style == "light"
        assert dlg.styleSheet() == light_qss == pd._preset_qss(current_tokens())
        assert dlg._theme_tokens.style == "light"
        assert sorted(repolish_calls) == sorted(id(w) for w in _all_widgets(dlg))
        qapp.processEvents()
        committed_light_img = _grab_image(dlg)
        committed_light_btn_img = _grab_image(_row_widgets(dlg, 0)[1])
        assert _img_digest(committed_light_img) != _img_digest(dark_img)
        assert _img_digest(committed_light_btn_img) != _img_digest(dark_btn_img)
        assert _diff_pixels(dark_btn_img, committed_light_btn_img) > 50
    finally:
        if dlg2 is not None:
            _dispose_dialog(dlg2, qapp)
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 9. 主题切换不改变布局 / 控件数量类型 / 对象身份
# ----------------------------------------------------------------------
def test_theme_switches_keep_layout_widget_count_types_and_identity(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    dlg, _, _ = _make_dialog(qapp, tmp_path)
    try:
        widgets_before = _all_widgets(dlg)
        ids_before = [id(w) for w in widgets_before]
        inv_before = _inventory(dlg)
        rows_before = list(dlg._rows)
        row_ids_before = [id(b) for b in rows_before]
        geometry_before = dlg.geometry().getRect()
        fixed_before = (dlg.width(), dlg.height(), dlg.minimumWidth(), dlg.minimumHeight(),
                        dlg.maximumWidth(), dlg.maximumHeight())
        outer = dlg.layout()
        margins = outer.contentsMargins()
        layout_before = (margins.left(), margins.top(), margins.right(), margins.bottom(),
                         outer.spacing(), outer.count())
        title_before = dlg.windowTitle()
        flags_before = int(dlg.windowFlags())
        labels_before = [w.text() for w in dlg.findChildren(QLabel)]
        buttons_before = [w.text() for w in dlg.findChildren(QPushButton)]

        assert fixed_before == (PW, PH, PW, PH, PW, PH)
        assert layout_before == (22, 54, 22, 16, 10, 9)  # 标题/提示/5 行/note/stretch
        assert len(dlg.findChildren(QLabel)) == 8
        assert len(dlg.findChildren(QPushButton)) == 15
        assert labels_before == [
            "预设管理 · 背景预设",
            "把当前主窗的背景（模式 / 三色 / 角度 / 图片）存入槽位，之后可一键应用。",
            "背景预设 1", "背景预设 2", "背景预设 3", "背景预设 4", "背景预设 5",
            "提示：神经链路预设（lnkp0~4）字段已与 C# V17 兼容读写，界面入口将在后续版本接入。",
        ]
        assert buttons_before == ["保存当前", "应用", "清空"] * 5
        for i in range(5):
            lbl, save_b, apply_b, clear_b = _row_widgets(dlg, i)
            assert lbl.text() == f"背景预设 {i + 1}" and lbl.width() == 92
            assert (save_b.text(), apply_b.text(), clear_b.text()) == ("保存当前", "应用", "清空")
            assert apply_b is dlg._rows[i]
            for b in (save_b, apply_b, clear_b):
                assert b.parent() is dlg

        for theme in ("dark", "light", "custom", "glass"):
            mgr.preview(THEME_CONFIGS[theme])
            qapp.processEvents()
            assert dlg._theme_tokens.style == theme
            widgets_now = _all_widgets(dlg)
            assert [id(w) for w in widgets_now] == ids_before
            assert all(a is b for a, b in zip(widgets_now, widgets_before))
            assert _inventory(dlg) == inv_before
            assert [id(b) for b in dlg._rows] == row_ids_before
            assert all(a is b for a, b in zip(dlg._rows, rows_before))
            assert dlg.geometry().getRect() == geometry_before
            assert (dlg.width(), dlg.height(), dlg.minimumWidth(), dlg.minimumHeight(),
                    dlg.maximumWidth(), dlg.maximumHeight()) == fixed_before
            margins = dlg.layout().contentsMargins()
            assert (margins.left(), margins.top(), margins.right(), margins.bottom(),
                    dlg.layout().spacing(), dlg.layout().count()) == layout_before
            assert dlg.windowTitle() == title_before
            assert int(dlg.windowFlags()) == flags_before
            assert [w.text() for w in dlg.findChildren(QLabel)] == labels_before
            assert [w.text() for w in dlg.findChildren(QPushButton)] == buttons_before
            assert len(widgets_now) == 24
            for w in widgets_now[1:]:
                assert w.parent() is dlg
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 10. 主题切换不改变业务状态与交互行为
# ----------------------------------------------------------------------
def test_theme_switches_keep_business_state_and_interactions(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    cfg = _make_bgcfg()
    win = _FakeWindow(cfg)
    dlg, _, cfg_path = _make_dialog(qapp, tmp_path, window=win)
    try:
        widgets_before = _all_widgets(dlg)
        ids_before = [id(w) for w in widgets_before]
        enabled_before = [bool(b.isEnabled()) for b in dlg._rows]
        assert enabled_before == [True, True, False, True, False]
        cfg_before = dataclasses.asdict(cfg)
        assert not cfg_path.exists()

        # 主题预览只改外观：业务配置、文件、按钮启用状态、对象身份均不变
        mgr.preview(THEME_CONFIGS["dark"])
        qapp.processEvents()
        assert dlg._theme_tokens.style == "dark"
        assert dataclasses.asdict(win._cfg) == cfg_before
        assert not cfg_path.exists()
        assert [bool(b.isEnabled()) for b in dlg._rows] == enabled_before
        assert [id(w) for w in _all_widgets(dlg)] == ids_before
        assert win.applied == []

        # dark 下点击空槽 2「保存当前」：业务保存成功，启用的「应用」按钮变为可用，QSS 仍为 dark
        lbl2, save2, apply2, clear2 = _row_widgets(dlg, 2)
        assert lbl2.text() == "背景预设 3"
        assert apply2 is dlg._rows[2] and not apply2.isEnabled()
        save2.click()
        qapp.processEvents()
        assert win._cfg.bgp_on[2] is True
        assert win._cfg.bgp_mode[2] == "color"
        assert win._cfg.bgp_c1[2] == "FF010203"
        assert win._cfg.bgp_angle[2] == 77
        assert win._cfg.bgp_style[2] == 2
        assert apply2.isEnabled() is True
        assert cfg_path.is_file()
        assert dlg.styleSheet() == pd._preset_qss(current_tokens())
        assert dlg._theme_tokens.style == "dark"
        assert [id(w) for w in _all_widgets(dlg)] == ids_before

        # 修改主窗配置后切到 light；点击「应用」应恢复槽 2 数据且 QSS 仍为 light
        win._cfg.c1 = "FFAAAAAA"
        win._cfg.angle = 10
        mgr.preview(THEME_CONFIGS["light"])
        qapp.processEvents()
        assert dlg._theme_tokens.style == "light"
        assert win._cfg.bgp_on[2] is True
        apply2.click()
        qapp.processEvents()
        assert len(win.applied) == 1
        applied = win.applied[-1]
        assert applied["c1"] == "FF010203" and applied["angle"] == 77 and applied["bgstyle"] == 2
        assert win._cfg.c1 == "FF010203" and win._cfg.angle == 77 and win._cfg.bgstyle == 2
        assert dlg.styleSheet() == pd._preset_qss(current_tokens())
        assert dlg._theme_tokens.style == "light"
        assert [id(w) for w in _all_widgets(dlg)] == ids_before

        # 切到 custom 后点击「清空」：槽 2 清空、应用按钮禁用，QSS 仍为 custom
        mgr.preview(THEME_CONFIGS["custom"])
        qapp.processEvents()
        assert dlg._theme_tokens.style == "custom"
        clear2.click()
        qapp.processEvents()
        assert win._cfg.bgp_on[2] is False
        assert win._cfg.bgp_mode[2] == "" and win._cfg.bgp_c1[2] == "" and win._cfg.bgp_angle[2] == 0
        assert apply2.isEnabled() is False
        assert dlg.styleSheet() == pd._preset_qss(current_tokens())
        assert dlg._theme_tokens.style == "custom"
        assert [id(w) for w in _all_widgets(dlg)] == ids_before

        # 空槽应用按钮禁用时点击无效：不触发 apply_config、不改配置
        cfg_after_clear = dataclasses.asdict(win._cfg)
        QTest.mouseClick(apply2, Qt.LeftButton)
        qapp.processEvents()
        assert len(win.applied) == 1
        assert dataclasses.asdict(win._cfg) == cfg_after_clear
        assert dlg.styleSheet() == pd._preset_qss(current_tokens())

        # 主题切换后 Esc 关闭交互保持
        QTest.keyClick(dlg, Qt.Key_Escape)
        qapp.processEvents()
        assert dlg.result() == QDialog.Rejected
        assert not dlg.isVisible()
        # 关闭后（对象尚存活）主题变化不抛异常
        mgr.preview(THEME_CONFIGS["glass"])
        qapp.processEvents()
        assert dlg._theme_tokens.style == "glass"
        assert dlg.styleSheet() == pd._preset_qss(current_tokens())
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 11. repolish 正确执行（unpolish + polish + update）
# ----------------------------------------------------------------------
def test_repolish_executed_for_self_and_every_child_widget(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    dlg, _, _ = _make_dialog(qapp, tmp_path)
    try:
        widgets = _all_widgets(dlg)
        expected_ids = [id(w) for w in widgets]
        assert len(widgets) == 24
        probe = _install_probe(widgets)
        calls: list[int] = []
        orig = dlg._repolish_widget

        def spy(widget):
            calls.append(id(widget))
            orig(widget)

        dlg._repolish_widget = spy

        # 直接调用 hook：即使 QSS 可能相同也必须全部 repolish
        dlg._on_aux_theme_changed()
        assert calls == expected_ids
        assert len(set(calls)) == 24
        for w in widgets:
            assert w.style() is not None
            assert probe.style_changed.get(id(w), 0) >= 1
        assert dlg.styleSheet() == pd._preset_qss(current_tokens())

        # 通过 manager preview 再验证一次：24 个控件各收到一次 repolish 与 StyleChange
        calls.clear()
        probe.style_changed.clear()
        mgr.preview(THEME_CONFIGS["light"])
        assert sorted(calls) == sorted(expected_ids)
        assert len(calls) == 24 and len(set(calls)) == 24
        for w in widgets:
            assert probe.style_changed.get(id(w), 0) >= 1
        qapp.processEvents()
        assert _img_digest(_grab_image(dlg)) != ""
        assert dlg._theme_tokens.style == "light"
    finally:
        _dispose_dialog(dlg, qapp)


# ----------------------------------------------------------------------
# 12. 窗口关闭 / 销毁后无异常信号回调、无遗留连接
# ----------------------------------------------------------------------
def test_closed_and_destroyed_window_has_no_error_callbacks_or_signal_leak(qapp, isolated_manager, tmp_path):
    mgr = isolated_manager
    baseline_receivers = mgr.receivers("2changed()")
    dlg, _, _ = _make_dialog(qapp, tmp_path)
    try:
        assert mgr.window_count() == 1
        # PresetsDialog 不直接 connect 到 manager.changed（只通过 manager 的 weakref 注册）
        assert mgr.receivers("2changed()") == baseline_receivers
        dlg_weak = weakref.ref(dlg)

        dlg.close()
        qapp.processEvents()
        assert not dlg.isVisible()
        # 关闭但尚未销毁：多次主题 preview / commit / cancel 不抛异常，刷新仍安全
        for theme in ("dark", "light", "custom", "glass"):
            mgr.preview(THEME_CONFIGS[theme])
            qapp.processEvents()
            assert dlg.styleSheet() == pd._preset_qss(current_tokens())
            assert dlg._theme_tokens.style == theme
            assert not dlg.isVisible()
            assert dlg.windowOpacity() == 1.0
        mgr.preview(THEME_CONFIGS["dark"])
        mgr.commit()
        mgr.preview(THEME_CONFIGS["light"])
        mgr.cancel_preview()
        assert mgr.config.style == "dark"

        # 真正销毁：deleteLater + DeferredDelete
        dlg.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
        del dlg
        gc.collect()
        qapp.processEvents()
        assert dlg_weak() is None
        dlg = None

        # 管理器刷新时自动清理失效 weakref，不触发异常回调
        mgr.refresh_all()
        assert mgr.window_count() == 0
        for theme in ("glass", "light", "custom", "dark"):
            mgr.preview(THEME_CONFIGS[theme])
            mgr.commit()
            qapp.processEvents()
            assert mgr.window_count() == 0
        mgr.preview(THEME_CONFIGS["light"])
        mgr.cancel_preview()
        mgr.changed.emit()  # 直接再触发一次刷新
        qapp.processEvents()
        assert mgr.window_count() == 0
        assert mgr.receivers("2changed()") == baseline_receivers
        assert not (tmp_path / "background.ini").exists()
    finally:
        try:
            if dlg is not None:
                _dispose_dialog(dlg, qapp)
        except Exception:
            pass