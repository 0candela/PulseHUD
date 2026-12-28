"""辅助窗口统一外观系统测试：独立配置、主题管理、统一绘制、实时刷新与主面板隔离。"""

from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from heartwidget import paths  # noqa: E402
from heartwidget.config.aux_appearance import (  # noqa: E402
    AuxAppearanceConfig,
    AuxAppearanceStore,
    STYLE_ORDER,
    STYLE_PRESETS,
)
from heartwidget.config.settings import BgCfg  # noqa: E402
from heartwidget.ui import aux_theme  # noqa: E402
from heartwidget.ui.aux_theme import (  # noqa: E402
    AuxThemeManager,
    AuxThemeWindowFilter,
    aux_surface_path,
    begin_aux_surface,
    draw_aux_surface,
    end_aux_surface,
    is_aux_window,
    register_aux_window,
    set_active_manager,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def isolated_manager(tmp_path):
    """独立临时管理器，测试结束恢复全局管理器，绝不读写真实用户数据。"""
    prev = aux_theme._global_manager
    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_appearance.json"))
    set_active_manager(mgr)
    try:
        yield mgr
    finally:
        set_active_manager(prev)


def _image_for_widget(widget: QWidget, w: int, h: int) -> QImage:
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    widget.resize(w, h)
    p = QPainter(img)
    widget.render(p, QPoint(0, 0))
    p.end()
    return img


# ----------------------------------------------------------------------
# 1. 独立配置读写与回退
# ----------------------------------------------------------------------
def test_default_config_and_path():
    cfg = AuxAppearanceConfig()
    assert cfg.style == "glass"
    assert cfg.bg_color == "#202A38"
    assert cfg.bg_opacity == 90
    assert cfg.border_on is True
    assert cfg.border_color == "#526176"
    assert cfg.border_opacity == 45
    assert cfg.border_width == 1
    assert cfg.radius == 12
    assert cfg.shadow_on is True
    assert cfg.shadow_strength == 40
    assert cfg.shadow_blur == 18
    assert tuple(STYLE_ORDER) == ("glass", "dark", "light", "custom")
    # 路径固定为 用户数据/aux_appearance.json，不指向 background.ini
    p = paths.aux_appearance_file()
    assert p.name == "aux_appearance.json" and p.parent.name == "用户数据"
    assert p != paths.background_file()


def test_missing_fields_fall_back(tmp_path):
    cfg = AuxAppearanceConfig.from_dict({"style": "dark"})
    assert cfg.style == "dark"
    # 缺失字段回退到对应样式预设 / 默认值
    assert cfg.bg_color == STYLE_PRESETS["dark"]["bg_color"]
    assert cfg.bg_opacity == STYLE_PRESETS["dark"]["bg_opacity"]
    assert cfg.border_color == STYLE_PRESETS["dark"]["border_color"]
    assert cfg.border_on is True and cfg.border_width == 1 and cfg.radius == 12
    assert cfg.shadow_on is True and cfg.shadow_strength == 40 and cfg.shadow_blur == 18
    store = AuxAppearanceStore(tmp_path / "missing.json")
    assert store.config.style == "glass" and store.config.bg_opacity == 90
    assert store.recovered is False


def test_invalid_fields_fall_back_safely(tmp_path):
    cfg = AuxAppearanceConfig.from_dict({
        "style": "not-a-style",
        "bg_color": "not-color",
        "bg_opacity": "oops",
        "border_on": "maybe",
        "border_color": 123,
        "border_opacity": 999,
        "border_width": -5,
        "radius": "bad",
        "shadow_on": [],
        "shadow_strength": "bad",
        "shadow_blur": 999,
    })
    assert cfg.style == "glass"
    assert cfg.bg_color == "#202A38"
    assert cfg.bg_opacity == 90
    assert cfg.border_on is True
    assert cfg.border_color == "#526176"
    assert cfg.border_opacity == 100  # 合法数值越界被夹紧
    assert cfg.border_width == 1     # 非法数值回退默认
    assert cfg.radius == 12
    assert cfg.shadow_on is True
    assert cfg.shadow_strength == 40
    assert cfg.shadow_blur == 40
    # 非 dict 直接整体回退
    assert AuxAppearanceConfig.from_dict(["bad"]).to_dict() == AuxAppearanceConfig().to_dict()
    # 色值兼容 #RRGGBB / #AARRGGBB / 无 #，统一规范成 #RRGGBB
    assert AuxAppearanceConfig.from_dict({"bg_color": "336699"}).bg_color == "#336699"
    assert AuxAppearanceConfig.from_dict({"bg_color": "#FF336699"}).bg_color == "#336699"


def test_config_save_and_reload(tmp_path):
    path = tmp_path / "aux_appearance.json"
    store = AuxAppearanceStore(path)
    cfg = AuxAppearanceConfig()
    cfg = cfg.apply_style("light")
    cfg.radius = 18
    cfg.border_on = False
    cfg.shadow_strength = 65
    store.save(cfg)
    assert path.is_file()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["style"] == "light" and raw["radius"] == 18 and raw["border_on"] is False
    reloaded = AuxAppearanceStore(path)
    assert reloaded.recovered is False
    assert reloaded.config.to_dict() == cfg.to_dict()
    # 第二次保存会生成 .bak，且保留上一次合法配置
    cfg2 = reloaded.config.copy()
    cfg2.bg_opacity = 60
    reloaded.save(cfg2)
    bak = tmp_path / "aux_appearance.json.bak"
    assert bak.is_file()
    assert json.loads(bak.read_text(encoding="utf-8"))["bg_opacity"] == STYLE_PRESETS["light"]["bg_opacity"]
    assert AuxAppearanceStore(path).config.bg_opacity == 60
    assert not (tmp_path / "aux_appearance.json.tmp").exists()


def test_corrupted_file_recovery(tmp_path):
    path = tmp_path / "aux_appearance.json"
    bak = tmp_path / "aux_appearance.json.bak"
    good = AuxAppearanceConfig()
    good.bg_color = "#123456"
    good.radius = 6
    bak.write_text(json.dumps(good.to_dict(), ensure_ascii=False), encoding="utf-8")
    path.write_text("{ this is broken json", encoding="utf-8")
    store = AuxAppearanceStore(path)
    assert store.recovered is True and store.loaded_from_backup is True
    assert store.config.bg_color == "#123456" and store.config.radius == 6
    # 没有可用备份时回退默认，不抛异常
    path2 = tmp_path / "broken2.json"
    path2.write_text("[]", encoding="utf-8")
    store2 = AuxAppearanceStore(path2)
    assert store2.recovered is True and store2.loaded_from_backup is False
    assert store2.config.to_dict() == AuxAppearanceConfig().to_dict()


# ----------------------------------------------------------------------
# 2. 主题管理器：预览、提交、取消、恢复默认、信号
# ----------------------------------------------------------------------
def test_manager_preview_commit_cancel_and_reset(tmp_path):
    path = tmp_path / "aux_appearance.json"
    mgr = AuxThemeManager(AuxAppearanceStore(path))
    fired = []
    mgr.changed.connect(lambda: fired.append(mgr.config.to_dict()))

    mgr.begin_preview()
    draft = mgr.config.copy()
    draft.bg_color = "#334455"
    draft.bg_opacity = 75
    draft.radius = 4
    mgr.preview(draft)
    assert mgr.config.bg_color == "#334455" and mgr.config.bg_opacity == 75
    assert len(fired) >= 1
    # 预览不写盘
    assert not path.exists()
    # 取消预览：回滚进入预览前快照，不写盘
    mgr.cancel_preview()
    assert mgr.config.to_dict() == AuxAppearanceConfig().to_dict()
    assert not path.exists()
    assert mgr.preview_active is False

    # 提交只写独立 aux 配置
    final = mgr.config.copy()
    final.bg_color = "#112233"
    final.radius = 20
    committed = mgr.commit(final)
    assert committed.bg_color == "#112233" and committed.radius == 20
    assert path.is_file()
    assert AuxAppearanceStore(path).config.radius == 20

    # 预览后恢复默认仅在草稿中回滚默认，不破坏磁盘已保存配置
    mgr.begin_preview()
    tmp = mgr.config.copy()
    tmp.bg_opacity = 55
    mgr.preview(tmp)
    mgr.reset_defaults()
    assert mgr.config.to_dict() == AuxAppearanceConfig().to_dict()
    assert AuxAppearanceStore(path).config.bg_opacity == 90
    mgr.cancel_preview()
    assert mgr.config.radius == 20

    # 非预览状态恢复默认会持久化
    mgr.reset_defaults()
    assert AuxAppearanceStore(path).config.to_dict() == AuxAppearanceConfig().to_dict()


def test_aux_config_isolated_from_background_ini(tmp_path):
    bg_path = tmp_path / "background.ini"
    main_cfg = BgCfg()
    main_cfg.bg_opacity = 42
    main_cfg.c1 = "FF112233"
    main_cfg.frame_sync_settings = True
    main_cfg.frame_sync_panel = True
    main_cfg.save(bg_path)
    before = bg_path.read_bytes()

    mgr = AuxThemeManager(AuxAppearanceStore(tmp_path / "aux_appearance.json"))
    cfg = mgr.config.copy()
    cfg.bg_color = "#ABCDEF"
    cfg.bg_opacity = 70
    cfg.radius = 0
    mgr.commit(cfg)
    mgr.reset_defaults()

    # 辅助外观保存/恢复默认完全不触碰 background.ini，也不改主面板配置
    assert bg_path.read_bytes() == before
    after = BgCfg.load(bg_path)
    assert after.bg_opacity == 42 and after.c1 == "FF112233"
    assert after.frame_sync_settings is True and after.frame_sync_panel is True
    # 旧字段仍保留在 background.ini 中（未删除、未迁移）
    text = bg_path.read_text(encoding="utf-8", errors="ignore")
    assert "framesyncset=1" in text and "framesyncpanel=1" in text
    # aux 模块没有任何 apply_config 调用，也不引用主面板 BgCfg / background.ini 读写
    import ast

    tree = ast.parse(inspect.getsource(aux_theme))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "apply_config"]
    assert calls == []
    src = inspect.getsource(aux_theme)
    assert "BgCfg" not in src


# ----------------------------------------------------------------------
# 3. 统一绘制、实时刷新、新窗口继承与排除主面板
# ----------------------------------------------------------------------
class _ProbeAuxWindow(QWidget):
    """模拟普通辅助窗口：通过统一绘制入口画表面，可记录刷新与钩子调用。"""
    __module__ = "heartwidget.ui._aux_test_probe"

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.paints = 0
        self.hooks = 0

    def _on_aux_theme_changed(self):
        self.hooks += 1

    def paintEvent(self, event):  # noqa: N802
        self.paints += 1
        p = QPainter(self)
        begin_aux_surface(p, QRectF(0, 0, self.width(), self.height()))
        end_aux_surface(p)
        p.end()


def test_draw_aux_surface_respects_config_and_controls_alpha_only(qapp):
    cfg = AuxAppearanceConfig()
    cfg.bg_color = "#336699"
    cfg.bg_opacity = 70
    cfg.radius = 0
    cfg.border_on = False
    cfg.shadow_on = False
    img = QImage(200, 120, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    draw_aux_surface(p, QRectF(0, 0, 200, 120), cfg)
    p.end()
    c = img.pixelColor(100, 60)
    assert abs(c.alpha() - round(255 * 0.70)) <= 3, c.getRgb()
    assert 30 <= c.red() <= 70 and 70 <= c.green() <= 120 and 120 <= c.blue() <= 175, c.getRgb()
    # 圆角生效：radius 0 时四角有底色；radius=24 时四角透明
    cfg.radius = 24
    img2 = QImage(200, 120, QImage.Format_ARGB32_Premultiplied)
    img2.fill(Qt.transparent)
    p = QPainter(img2)
    draw_aux_surface(p, QRectF(0, 0, 200, 120), cfg)
    p.end()
    assert img2.pixelColor(0, 0).alpha() == 0
    assert img2.pixelColor(100, 60).alpha() > 100
    # 不使用整窗透明度：配置中无 setWindowOpacity 调用
    assert "setWindowOpacity" not in inspect.getsource(aux_theme)
    # 背景不透明度只作用于背景，不改变后续控件绘制的不透明度（由调用方原样绘制）
    cfg2 = AuxAppearanceConfig()
    cfg2.bg_opacity = 50
    img3 = QImage(120, 80, QImage.Format_ARGB32_Premultiplied)
    img3.fill(Qt.transparent)
    p = QPainter(img3)
    begin_aux_surface(p, QRectF(0, 0, 120, 80), cfg2)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 255))
    p.drawRect(QRectF(30, 20, 40, 30))
    end_aux_surface(p)
    p.end()
    assert img3.pixelColor(50, 35).alpha() == 255


def test_draw_aux_surface_border_shadow_and_readability(qapp):
    def render(cfg):
        img = QImage(200, 140, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        draw_aux_surface(p, QRectF(0, 0, 200, 140), cfg)
        p.end()
        return img

    base = AuxAppearanceConfig()
    base.radius = 0
    base.bg_color = "#202A38"
    no_border = base.copy()
    no_border.border_on = False
    with_border = base.copy()
    with_border.border_on = True
    with_border.border_color = "#FF0000"
    with_border.border_opacity = 100
    with_border.border_width = 3
    ib0, ib1 = render(no_border), render(with_border)
    c0, c1 = ib0.pixelColor(0, 70), ib1.pixelColor(1, 70)
    assert c0.getRgb() != c1.getRgb()
    assert c1.red() > c0.red(), (c0.getRgb(), c1.getRgb())

    # 阴影开关/强度/模糊变化确实改变底部内部像素
    no_shadow = base.copy()
    no_shadow.shadow_on = False
    shadow = base.copy()
    shadow.shadow_on = True
    shadow.shadow_strength = 100
    shadow.shadow_blur = 30
    is0, is1 = render(no_shadow), render(shadow)
    assert is0.pixelColor(100, 138).getRgb() != is1.pixelColor(100, 138).getRgb()
    # 默认深色玻璃在明亮桌面（白底）合成后仍保持深色底，文字具备可读对比，且不是大面积纯黑
    glass = AuxAppearanceConfig()
    glass.border_on = False
    glass.shadow_on = False
    img = render(glass)
    c = img.pixelColor(100, 70)
    a = c.alpha() / 255.0
    comp = (c.red() * a + 255 * (1 - a), c.green() * a + 255 * (1 - a), c.blue() * a + 255 * (1 - a))
    lum = 0.2126 * comp[0] + 0.7152 * comp[1] + 0.0722 * comp[2]
    assert 25 <= lum <= 110, (c.getRgb(), comp, lum)
    # 浅色预设带可读性深色内雾，中央不会被明亮浅色底冲淡到看不清浅色文字
    light = AuxAppearanceConfig().apply_style("light")
    light.border_on = False
    light.shadow_on = False
    il = render(light)
    cl = il.pixelColor(100, 70)
    al = cl.alpha() / 255.0
    comp_l = (cl.red() * al + 255 * (1 - al), cl.green() * al + 255 * (1 - al), cl.blue() * al + 255 * (1 - al))
    lum_l = 0.2126 * comp_l[0] + 0.7152 * comp_l[1] + 0.0722 * comp_l[2]
    assert lum_l <= 150, (cl.getRgb(), comp_l, lum_l)


def test_theme_change_refreshes_open_aux_windows(qapp, isolated_manager):
    w = _ProbeAuxWindow()
    try:
        w.resize(160, 100)
        w.show()
        qapp.processEvents()
        register_aux_window(w, isolated_manager)
        assert isolated_manager.window_count() == 1
        before_paints, before_hooks = w.paints, w.hooks
        draft = isolated_manager.config.copy()
        draft.bg_color = "#445566"
        isolated_manager.preview(draft)
        qapp.processEvents()
        assert w.hooks == before_hooks + 1
        assert w.paints > before_paints
    finally:
        w.close()


def test_window_filter_auto_registers_and_new_window_inherits_theme(qapp, isolated_manager):
    flt = AuxThemeWindowFilter(isolated_manager, qapp)
    qapp.installEventFilter(flt)
    w = _ProbeAuxWindow()
    try:
        w.resize(140, 90)
        w.show()
        qapp.processEvents()
        assert isolated_manager.window_count() == 1
        # 主题变化后自动刷新
        before = w.hooks
        draft = isolated_manager.config.copy()
        draft.bg_color = "#224466"
        draft.bg_opacity = 80
        draft.radius = 4
        isolated_manager.preview(draft)
        qapp.processEvents()
        assert w.hooks > before
    finally:
        w.close()
        qapp.removeEventFilter(flt)

    # 新窗口打开自动继承当前主题（80% #224466）
    isolated_manager.commit(draft)
    w2 = _ProbeAuxWindow()
    try:
        w2.resize(180, 110)
        w2.show()
        qapp.processEvents()
        img = _image_for_widget(w2, 180, 110)
        c = img.pixelColor(90, 55)
        assert abs(c.alpha() - round(255 * 0.80)) <= 5, c.getRgb()
        assert c.blue() > c.red() and c.blue() > c.green(), c.getRgb()
    finally:
        w2.close()


def test_excluded_windows_and_main_isolation(qapp):
    # 明确排除的四类窗口不会被注册为辅助窗口
    for module, name in (
        ("heartwidget.ui.main_window", "MainWindow"),
        ("heartwidget.ui.spark_window", "SparkWindow"),
        ("heartwidget.ui.desktop_dance_stage", "DesktopDanceStage"),
        ("heartwidget.ui.dialogs.license_dialog", "LicenseDialog"),
    ):
        cls = type(name, (QWidget,), {"__module__": module})
        obj = cls()
        try:
            assert is_aux_window(obj) is False, (module, name)
        finally:
            obj.close()
    # 普通辅助窗口会被识别
    probe = _ProbeAuxWindow()
    try:
        assert is_aux_window(probe) is True
    finally:
        probe.close()
    # 主题管理器完全不引用 MainWindow/SparkWindow
    src = inspect.getsource(aux_theme)
    assert "from .main_window" not in src and "from .spark_window" not in src


# ----------------------------------------------------------------------
# 4. 设置页第十分区：布局、预览、保存、取消回滚与独立恢复默认
# ----------------------------------------------------------------------
class _FakeWin:
    def __init__(self, cfg: BgCfg):
        self._cfg = cfg.clone()
        self.cfg = cfg.clone()
        self.previewing = False
        self.applied = []

    @property
    def committed_cfg(self):
        return self._cfg

    def begin_preview(self, cfg):
        self.cfg = cfg.clone()

    def set_preview_zone(self, zone):
        pass

    def update_preview(self, cfg):
        self.cfg = cfg.clone()

    def toggle_preview(self, enabled):
        self.previewing = bool(enabled)

    def end_preview(self):
        self.previewing = False

    def apply_config(self, cfg):
        self.cfg = cfg.clone()
        self.applied.append(cfg.clone())


def _make_settings_dialog(qapp, tmp_path):
    from heartwidget.ui.dialogs import settings_dialog as sd

    bg_path = tmp_path / "background.ini"
    base = BgCfg()
    base.bg_opacity = 37
    base.c1 = "FF0A0B0C"
    base.save(bg_path)
    win = _FakeWin(base)
    dlg = sd.SettingsDialog(None, win.cfg, win, bg_path)
    dlg._reveal = 1.0
    dlg.show()
    qapp.processEvents()
    return dlg, win, bg_path


def test_settings_dialog_aux_section_layout_and_hits(qapp, tmp_path):
    dlg, win, bg_path = _make_settings_dialog(qapp, tmp_path)
    try:
        L = dlg._layout()
        assert "aux_title" in L and L["aux_title"] > L["dev_title"]
        assert L["bottom"] > L["aux_reset_y"]
        dlg._render_content_cache()
        actions = [a for _r, a, _arg in dlg._hits]
        assert actions.count("aux_style") == 4
        assert actions.count("aux_color") == 2
        assert actions.count("aux_toggle") == 2
        assert actions.count("aux_slider") == 6
        assert actions.count("auxreset") == 1
        assert actions.count("aux_reset") == 1
        # 第十分区无齿轮按钮（设备名称 8、提线木偶 5、辅助外观 9 不带齿轮）
        gears = [int(arg) for _r, a, arg in dlg._hits if a == "gear"]
        assert 9 not in gears and 8 not in gears and 5 not in gears

        # 用真实鼠标事件点击第十分区控件：滚动到辅助分区后点击「浅色半透明」和边框开关
        from PySide6.QtTest import QTest
        from heartwidget.ui.dialogs import settings_dialog as sd

        dlg._scroll_y = max(0.0, float(L["aux_title"]) - float(sd._BODY_TOP) - 6.0)
        dlg._clamp_scroll()
        dlg._invalidate()
        dlg._render_content_cache()
        qapp.processEvents()
        style_rect = next(r for r, a, arg in dlg._hits if a == "aux_style" and arg == "light")
        pt = style_rect.center()
        click = QPoint(int(round(pt.x())), int(round(pt.y() - dlg._scroll_y)))
        assert dlg._hit_at(QPointF(click))[0] == "aux_style"
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, click)
        qapp.processEvents()
        assert dlg._aux_cfg.style == "light"
        # 重新渲染后命中区更新
        border_rect = next(r for r, a, arg in dlg._hits if a == "aux_toggle" and arg == "border")
        old_border = dlg._aux_cfg.border_on
        bp = border_rect.center()
        bclick = QPoint(int(round(bp.x())), int(round(bp.y() - dlg._scroll_y)))
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, bclick)
        qapp.processEvents()
        assert dlg._aux_cfg.border_on is (not old_border)
        # 滑杆真实拖动：按下并移动改变背景不透明度
        bgop_rect = next(r for r, a, arg in dlg._hits if a == "aux_slider" and arg == "bg_opacity")
        y = int(round(bgop_rect.center().y() - dlg._scroll_y))
        x0 = int(round(bgop_rect.x() + bgop_rect.width() * 0.1))  # 50 + 0.1*50 = 55
        QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(x0, y))
        qapp.processEvents()
        assert dlg._aux_drag == "bg_opacity"
        assert 54 <= dlg._aux_cfg.bg_opacity <= 56
        x1 = int(round(bgop_rect.x() + bgop_rect.width() * 0.5))  # 75
        QTest.mouseMove(dlg, QPoint(x1, y))
        qapp.processEvents()
        assert 74 <= dlg._aux_cfg.bg_opacity <= 76
        QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPoint(x1, y))
        qapp.processEvents()
        assert dlg._aux_drag is None
    finally:
        dlg.reject()


def test_settings_dialog_aux_preview_save_cancel_and_independent_reset(qapp, tmp_path):
    dlg, win, bg_path = _make_settings_dialog(qapp, tmp_path)
    aux_path = tmp_path / "aux_appearance.json"
    bg_before = bg_path.read_bytes()
    try:
        assert dlg._aux_mgr is not None
        # 默认即为深色磨砂玻璃 90%
        assert dlg._aux_cfg.style == "glass" and dlg._aux_cfg.bg_opacity == 90
        # 实时预览切换样式/滑杆：只发 changed，不写任何文件
        dlg._activate("aux_style", "light")
        assert dlg._aux_cfg.style == "light"
        assert dlg._aux_cfg.bg_color == STYLE_PRESETS["light"]["bg_color"]
        assert dlg._aux_cfg.bg_opacity == STYLE_PRESETS["light"]["bg_opacity"]
        assert dlg._aux_mgr.config.style == "light"
        dlg._set_aux_slider_from_x("bg_opacity", 30.0 + 560.0 * 0.2)  # 50 + 0.2*50 = 60
        assert dlg._aux_cfg.bg_opacity == 60
        assert bg_path.read_bytes() == bg_before
        assert not aux_path.exists()
        # 滑杆控件边界值
        dlg._set_aux_slider_from_x("radius", 30.0)  # 0
        assert dlg._aux_cfg.radius == 0
        dlg._set_aux_slider_from_x("radius", 999.0)  # 24
        assert dlg._aux_cfg.radius == 24
        # 开关与颜色
        old_border = dlg._aux_cfg.border_on
        dlg._activate("aux_toggle", "border")
        assert dlg._aux_cfg.border_on is (not old_border)
        old_shadow = dlg._aux_cfg.shadow_on
        dlg._activate("aux_toggle", "shadow")
        assert dlg._aux_cfg.shadow_on is (not old_shadow)

        # 主界面 _restore_defaults 不得重置辅助外观
        aux_before_main_reset = dlg._aux_cfg.to_dict()
        dlg._restore_defaults()
        qapp.processEvents()
        assert dlg._aux_cfg.to_dict() == aux_before_main_reset

        # 辅助分区独立恢复默认：只重置辅助外观
        dlg._activate("auxreset", None)
        assert dlg._aux_cfg.to_dict() == AuxAppearanceConfig().to_dict()
        main_cfg_after_reset = dlg.cfg.clone()
        # 再改一次用于保存
        dlg._activate("aux_style", "dark")
        dlg._set_aux_slider_from_x("radius", 30.0 + 560.0 * (18.0 / 24.0))
        assert dlg._aux_cfg.radius == 18
        assert dlg._save() is True
        assert aux_path.is_file()
        saved = json.loads(aux_path.read_text(encoding="utf-8"))
        assert saved["style"] == "dark" and saved["radius"] == 18
        # 主 background.ini 仍是主配置，不被写入辅助字段，主面板配置按自身逻辑保存
        bg_text = bg_path.read_text(encoding="utf-8", errors="ignore")
        assert "shadow_blur" not in bg_text and "border_width" not in bg_text
        assert BgCfg.load(bg_path).c1 == main_cfg_after_reset.c1
    finally:
        try:
            dlg.reject()
        except Exception:
            pass

    # 重新打开：读取到上次保存的辅助配置；取消/Esc 回滚预览且不改磁盘
    dlg2, win2, bg2 = _make_settings_dialog(qapp, tmp_path)
    try:
        assert dlg2._aux_cfg.style == "dark" and dlg2._aux_cfg.radius == 18
        before_disk = aux_path.read_bytes()
        dlg2._activate("aux_style", "light")
        assert dlg2._aux_cfg.style == "light"
        dlg2.reject()
        assert dlg2._aux_cfg.style == "dark" and dlg2._aux_cfg.radius == 18
        assert aux_path.read_bytes() == before_disk
    finally:
        pass