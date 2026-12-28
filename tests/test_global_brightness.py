"""全局亮度：BgCfg.brightness 持久化、应用级压暗 / 提亮特效、设置窗滑杆实时预览 / 回滚。"""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPainterPath  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

from heartwidget.config import BgCfg, PositionStore  # noqa: E402
from heartwidget.config.settings import (  # noqa: E402
    BRIGHTNESS_SCOPE_FEATURE,
    BRIGHTNESS_SCOPE_MAIN,
    BRIGHTNESS_SCOPE_SETTINGS,
    BRIGHTNESS_SCOPES_ALL,
)
from heartwidget.data.models import AcquisitionSnapshot  # noqa: E402
from heartwidget.ui import brightness  # noqa: E402
from heartwidget.ui.brightness import _BrightnessEffect, bright_gain, dim_alpha  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
    brightness.set_brightness(100)


@pytest.fixture(autouse=True)
def _reset_brightness():
    yield
    brightness.set_brightness(100)


# ----------------------------------------------------------------------
# 配置持久化
# ----------------------------------------------------------------------
def test_brightness_config_default_roundtrip_clamp_and_reset(tmp_path):
    cfg = BgCfg()
    assert cfg.brightness == 100
    # 默认值不写进兼容行格式（保持与 C# 版 background.ini 键集合兼容）
    assert not any(line.startswith("brightness=") for line in cfg.to_lines())
    assert "brightness=100" in cfg.to_full_lines()

    cfg.brightness = 42
    assert "brightness=42" in cfg.to_lines()
    assert "brightness=42" in cfg.to_full_lines()
    assert BgCfg.from_lines("\n".join(cfg.to_lines())).brightness == 42
    assert BgCfg.from_lines("\n".join(cfg.to_full_lines())).brightness == 42

    cfg.brightness = 150
    assert "brightness=150" in cfg.to_lines()
    assert "brightness=150" in cfg.to_full_lines()
    assert BgCfg.from_lines("\n".join(cfg.to_lines())).brightness == 150
    assert BgCfg.from_lines("\n".join(cfg.to_full_lines())).brightness == 150

    # 越界 / 非法输入夹紧：0..200
    p = tmp_path / "background.ini"
    p.write_text("mode=color\nbrightness=999\n", encoding="utf-8")
    assert BgCfg.load(p).brightness == 200
    p.write_text("mode=color\nbrightness=200\n", encoding="utf-8")
    assert BgCfg.load(p).brightness == 200
    p.write_text("mode=color\nbrightness=-20\n", encoding="utf-8")
    assert BgCfg.load(p).brightness == 0
    p.write_text("mode=color\nbrightness=oops\n", encoding="utf-8")
    assert BgCfg.load(p).brightness == 100

    # 保存 / 重新加载（完整快照）
    cfg.save(p, full=True)
    assert "brightness=150" in p.read_text(encoding="utf-8")
    assert BgCfg.load(p).brightness == 150

    # 恢复默认复位到 100
    cfg.reset_visual_defaults()
    assert cfg.brightness == 100


def test_dim_alpha_mapping_monotonic_and_bounds():
    assert dim_alpha(100) == 0
    assert dim_alpha(200) == 0
    assert dim_alpha(0) == round(brightness.MAX_DIM * 255)
    assert dim_alpha(50) == round(0.5 * brightness.MAX_DIM * 255)
    vals = [dim_alpha(v) for v in range(101)]
    assert all(vals[i] >= vals[i + 1] for i in range(100))  # 亮度越低 → 遮罩越重
    assert dim_alpha("bad") == 0 and dim_alpha(None) == 0
    assert bright_gain(0) == 1.0 and bright_gain(100) == 1.0
    assert bright_gain(150) == pytest.approx(1.5)
    assert bright_gain(200) == pytest.approx(2.0)
    assert bright_gain(999) == pytest.approx(2.0)
    assert bright_gain("bad") == 1.0
    assert brightness.clamp_brightness(-5) == 0
    assert brightness.clamp_brightness(150) == 150
    assert brightness.clamp_brightness(250) == 200
    assert brightness.clamp_brightness("x") == 100


# ----------------------------------------------------------------------
# 全局压暗特效：所有顶层窗口统一生效 + 透明圆角不被涂黑
# ----------------------------------------------------------------------
class _ProbeWindow(QWidget):
    """模拟悬浮窗的透明圆角异形顶层窗（WA_TranslucentBackground + 自定义 clipPath）。"""

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(160, 80)
        self.move(60, 60)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, 160, 80), 20, 20)
        p.setClipPath(path)
        p.fillRect(QRectF(0, 0, 160, 80), QColor(200, 100, 50, 255))
        p.end()


def test_global_brightness_dims_boosts_all_top_level_windows_and_restores(qapp):
    w1 = _ProbeWindow()
    w2 = _ProbeWindow()
    w1.show()
    w2.show()
    qapp.processEvents()
    try:
        base = w1.grab().toImage()
        assert base.pixelColor(80, 40).red() == 200
        assert base.pixelColor(0, 0).alpha() == 0

        assert brightness.set_brightness(50) == 50
        assert brightness.brightness_level() == 50
        qapp.processEvents()
        # 两个已存在的顶层窗口一起被压暗
        for w in (w1, w2):
            eff = w.graphicsEffect()
            assert isinstance(eff, _BrightnessEffect)
            assert eff.alpha() == dim_alpha(50)
            assert eff.gain() == 1.0
        img = w1.grab().toImage()
        c = img.pixelColor(80, 40)
        assert 105 <= c.red() <= 125, c.red()  # 200 * (1 - 107/255) ≈ 116
        assert c.alpha() == 255
        assert img.pixelColor(0, 0).alpha() == 0  # 透明圆角保持完全透明

        # 亮度不是 100 时新 show 的窗口由事件过滤器自动接管
        w3 = _ProbeWindow()
        w3.show()
        qapp.processEvents()
        assert isinstance(w3.graphicsEffect(), _BrightnessEffect)
        c3 = w3.grab().toImage().pixelColor(80, 40)
        assert 105 <= c3.red() <= 125, c3.red()
        w3.close()

        # 0%：约 16% 原始亮度（保留最低可见度）
        assert brightness.set_brightness(0) == 0
        qapp.processEvents()
        c0 = w1.grab().toImage().pixelColor(80, 40)
        assert 25 <= c0.red() <= 40, c0.red()

        # 恢复 100%：摘除特效、颜色还原
        assert brightness.set_brightness(100) == 100
        qapp.processEvents()
        assert w1.graphicsEffect() is None and w2.graphicsEffect() is None
        restored = w1.grab().toImage()
        assert restored.pixelColor(80, 40).red() == 200
        assert restored.pixelColor(0, 0).alpha() == 0

        # 150%：软件提亮 RGB × 1.5，透明圆角不变黑
        assert brightness.set_brightness(150) == 150
        assert brightness.brightness_level() == 150
        qapp.processEvents()
        for w in (w1, w2):
            eff = w.graphicsEffect()
            assert isinstance(eff, _BrightnessEffect)
            assert eff.alpha() == 0
            assert eff.gain() == pytest.approx(1.5)
        img150 = w1.grab().toImage()
        c150 = img150.pixelColor(80, 40)
        assert (c150.red(), c150.green(), c150.blue()) == (255, 150, 75)
        assert c150.alpha() == 255
        assert img150.pixelColor(0, 0).alpha() == 0
        w4 = _ProbeWindow()
        w4.show()
        qapp.processEvents()
        assert isinstance(w4.graphicsEffect(), _BrightnessEffect)
        assert w4.graphicsEffect().gain() == pytest.approx(1.5)
        w4.close()

        # 200%：RGB × 2.0
        assert brightness.set_brightness(200) == 200
        qapp.processEvents()
        eff200 = w1.graphicsEffect()
        assert isinstance(eff200, _BrightnessEffect) and eff200.gain() == pytest.approx(2.0)
        c200 = w1.grab().toImage().pixelColor(80, 40)
        assert (c200.red(), c200.green(), c200.blue()) == (255, 200, 100)
        assert c200.alpha() == 255

        # 非法值回落到 100；超上限钳到 200
        assert brightness.set_brightness("bad") == 100
        qapp.processEvents()
        assert w1.graphicsEffect() is None
        assert brightness.set_brightness(999) == 200
        qapp.processEvents()
        assert isinstance(w1.graphicsEffect(), _BrightnessEffect)
        assert w1.graphicsEffect().gain() == pytest.approx(2.0)
    finally:
        w1.close()
        w2.close()
        brightness.set_brightness(100)
        qapp.processEvents()


# ----------------------------------------------------------------------
# 设置窗滑杆 + 真实主窗口预览 / 回滚 / 保存
# ----------------------------------------------------------------------
class _FakeController:
    def __init__(self, snap: AcquisitionSnapshot) -> None:
        self._snap = snap

    def snapshot(self):
        return self._snap

    def visible_devices(self):
        return []

    def close_device_panel(self):
        pass

    def open_device_panel(self):
        pass

    def connect_to(self, address):
        pass

    def rescan(self):
        pass

    def stop(self):
        pass


class _FakeWorker:
    def set_zone_names(self, names):
        self.names = tuple(names)

    def stop(self):
        pass


class _FakeMusic:
    def sync(self, bpm, connected, *, immediate=False):
        pass

    def refresh(self):
        pass

    def toggle_pause(self):
        return False

    def stop(self):
        pass

    def shutdown(self):
        pass


def _make_main(qapp, tmp_path, cfg: BgCfg):
    from heartwidget.ui.main_window import MainWindow

    (tmp_path / "用户数据").mkdir(exist_ok=True)
    store = PositionStore(tmp_path / "用户数据" / "position.ini")
    snap = AcquisitionSnapshot(
        status="已连接", panel_message="", panel_open=False, connected=True, busy=False,
        device_name="OPPO Watch 3 Pro", last_address=0x112233445566, hr=88,
        history=(80, 84, 88), last_beat_wall=time.time(),
    )
    win = MainWindow(
        cfg=cfg, cfg_path=tmp_path / "用户数据" / "background.ini", pos_store=store,
        controller=_FakeController(snap), worker=_FakeWorker(), zone_music=_FakeMusic(),
        root=tmp_path,
    )
    win.setGeometry(40, 40, win.width(), win.height())
    win.show()
    qapp.processEvents()
    return win


def _brightness_hit_y(dlg) -> float:
    """刷新内容缓存并滚动到全局亮度滑杆可见处，返回其在窗体坐标系里的 y。"""
    dlg._invalidate()
    dlg._render_content_cache()
    hit = next((r for r, a, _i in dlg._hits if a == "brightness"), None)
    assert hit is not None, "设置页未找到「全局亮度」滑杆热区"
    dlg._scroll_y = max(0.0, hit.center().y() - 130.0)
    dlg._clamp_scroll()
    y = hit.center().y() - dlg._scroll_y
    assert 52.0 < y < 640.0
    return y


def test_settings_dialog_brightness_slider_drag_default_and_reject(qapp, tmp_path):
    from heartwidget.ui.dialogs import settings_dialog as sd
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    cfg = BgCfg()
    win = _make_main(qapp, tmp_path, cfg)
    dlg = None
    try:
        dlg = SettingsDialog(None, cfg, win, tmp_path / "用户数据" / "background.ini")
        dlg.show()
        qapp.processEvents()

        # 三种背景模式（背景色 / 渐变 / 自定义图片）里「全局亮度」都出现在幻域投影末尾
        for mode in ("color", "gradient", "image"):
            dlg.cfg.mode = mode
            dlg._invalidate()
            dlg._render_content_cache()
            L = dlg._layout()
            assert "bg_bright_y" in L, mode
            assert L["bg_bright_y"] > L["bg_frame_cards"], mode
            assert L["bg_bright_y"] < L["heart_title"], mode
            hit = next((r for r, a, _i in dlg._hits if a == "brightness"), None)
            assert hit is not None and abs(hit.y() - L["bg_bright_y"]) < 0.1, mode
            assert sd._BODY_TOP < _brightness_hit_y(dlg) < sd._BODY_BOTTOM

        dlg.cfg.mode = "color"
        y = _brightness_hit_y(dlg)

        # 按下（约 50%：滑杆 0..200，中点 100%）：草稿写入 + 主窗口/设置窗全局亮度实时生效
        QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(170.0, y).toPoint())
        qapp.processEvents()
        assert dlg._brightness_drag is True
        assert 48 <= dlg.cfg.brightness <= 52, dlg.cfg.brightness
        assert brightness.brightness_level() == dlg.cfg.brightness
        assert isinstance(win.graphicsEffect(), _BrightnessEffect)
        assert isinstance(dlg.graphicsEffect(), _BrightnessEffect)
        assert win.graphicsEffect().gain() == pytest.approx(1.0)
        assert win.graphicsEffect().alpha() == dim_alpha(dlg.cfg.brightness)

        # 按住拖动到约 10%：连续更新
        QTest.mouseMove(dlg, QPointF(58.0, y).toPoint())
        qapp.processEvents()
        assert 8 <= dlg.cfg.brightness <= 12, dlg.cfg.brightness
        assert brightness.brightness_level() == dlg.cfg.brightness
        QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(58.0, y).toPoint())
        qapp.processEvents()
        assert dlg._brightness_drag is False

        # 恢复默认 → 回 100%，特效摘除
        dlg._restore_defaults()
        qapp.processEvents()
        assert dlg.cfg.brightness == 100
        assert brightness.brightness_level() == 100
        assert win.graphicsEffect() is None

        # 再点到约 150% 后取消：草稿不回写，全局亮度回滚到已保存的 100
        y = _brightness_hit_y(dlg)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(450.0, y).toPoint())
        qapp.processEvents()
        assert 148 <= dlg.cfg.brightness <= 152, dlg.cfg.brightness
        assert brightness.brightness_level() == dlg.cfg.brightness
        eff = win.graphicsEffect()
        assert isinstance(eff, _BrightnessEffect)
        assert eff.alpha() == 0
        assert eff.gain() == pytest.approx(1.5, abs=0.03)

        dlg.reject()
        qapp.processEvents()
        dlg = None
        assert brightness.brightness_level() == 100
        assert win.graphicsEffect() is None
        assert win.cfg.brightness == 100
    finally:
        if dlg is not None:
            dlg.close()
        win.close()
        qapp.processEvents()
        brightness.set_brightness(100)


def test_brightness_save_persists_and_applies_on_startup(qapp, tmp_path):
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    cfg = BgCfg()
    win = _make_main(qapp, tmp_path, cfg)
    cfg_path = tmp_path / "用户数据" / "background.ini"
    try:
        dlg = SettingsDialog(None, cfg, win, cfg_path)
        dlg.show()
        qapp.processEvents()
        y = _brightness_hit_y(dlg)
        QTest.mousePress(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(450.0, y).toPoint())
        QTest.mouseRelease(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(450.0, y).toPoint())
        qapp.processEvents()
        assert 148 <= dlg.cfg.brightness <= 152, dlg.cfg.brightness
        assert brightness.brightness_level() == dlg.cfg.brightness

        assert dlg._save() is True
        qapp.processEvents()
        saved_text = cfg_path.read_text(encoding="utf-8")
        assert "brightness=150" in saved_text
        assert win.cfg.brightness == 150
        assert brightness.brightness_level() == 150
        eff = win.graphicsEffect()
        assert isinstance(eff, _BrightnessEffect)
        assert eff.alpha() == 0
        assert eff.gain() == pytest.approx(1.5, abs=0.03)
    finally:
        try:
            win.close()
        except Exception:
            pass
        qapp.processEvents()
        brightness.set_brightness(100)

    # 模拟重启：读盘后的配置在构造主窗口时立即应用 150% 全局亮度
    disk = BgCfg.load(cfg_path)
    assert disk.brightness == 150
    win2 = _make_main(qapp, tmp_path, disk)
    try:
        assert brightness.brightness_level() == 150
        eff2 = win2.graphicsEffect()
        assert isinstance(eff2, _BrightnessEffect)
        assert eff2.alpha() == 0
        assert eff2.gain() == pytest.approx(1.5)
    finally:
        win2.close()
        qapp.processEvents()
        brightness.set_brightness(100)


# ----------------------------------------------------------------------
# 全局亮度作用页面：配置持久化 / 窗口归类 / 分页面生效 / 设置页按钮 / 整体预设
# ----------------------------------------------------------------------
class _ScopedProbe(_ProbeWindow):
    def __init__(self, scope: str):
        super().__init__()
        self.setProperty("brightness_scope", scope)


def test_brightness_scopes_config_roundtrip_clamp_reset_and_legacy(tmp_path):
    cfg = BgCfg()
    assert cfg.brightness_scopes == BRIGHTNESS_SCOPES_ALL == 7
    # 默认全选时兼容行格式不写新键；完整快照始终写
    assert not any(line.startswith("brightnessscopes=") for line in cfg.to_lines())
    assert "brightnessscopes=7" in cfg.to_full_lines()

    # 亮度仍是 100 时，仅修改作用页面也要持久化
    only_main = BgCfg()
    only_main.brightness_scopes = BRIGHTNESS_SCOPE_MAIN
    assert "brightnessscopes=1" in only_main.to_lines()
    loaded = BgCfg.from_lines("\n".join(only_main.to_lines()))
    assert loaded.brightness_scopes == 1 and loaded.brightness == 100

    cfg.brightness = 150
    cfg.brightness_scopes = BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_FEATURE
    assert "brightnessscopes=5" in cfg.to_lines()
    assert "brightnessscopes=5" in cfg.to_full_lines()
    assert BgCfg.from_lines("\n".join(cfg.to_lines())).brightness_scopes == 5
    assert BgCfg.from_lines("\n".join(cfg.to_full_lines())).brightness_scopes == 5

    # 旧配置无 brightnessscopes：默认全选（兼容此前所有窗口都受全局亮度影响）
    legacy = BgCfg.from_lines("mode=color\nbrightness=140\n")
    assert legacy.brightness == 140 and legacy.brightness_scopes == 7

    # 越界 / 非法输入夹紧：0..7，非法回落 7
    for raw, expected in (("0", 0), ("2", 2), ("7", 7), ("999", 7), ("-3", 0), ("oops", 7), ("", 7)):
        p = tmp_path / "background.ini"
        p.write_text(f"mode=color\nbrightnessscopes={raw}\n", encoding="utf-8")
        assert BgCfg.load(p).brightness_scopes == expected, raw

    # 恢复默认同时复位作用页面为全选
    cfg.reset_visual_defaults()
    assert cfg.brightness == 100 and cfg.brightness_scopes == 7


def test_brightness_window_scope_classification_and_inheritance(qapp):
    class _MainStub(QWidget):
        pass

    class _SettingsStub(QWidget):
        pass

    class _CloseStub(QWidget):
        pass

    class _FeatureStub(QWidget):
        pass

    class _AttrStub(QWidget):
        brightness_scope = "settings"

    _MainStub.__module__ = "heartwidget.ui.main_window"
    _SettingsStub.__module__ = "heartwidget.ui.dialogs.settings_dialog"
    _CloseStub.__module__ = "heartwidget.ui.dialogs.close_dialog"
    _FeatureStub.__module__ = "heartwidget.ui.dialogs.feature_settings_dialog"
    _AttrStub.__module__ = "heartwidget.ui.dialogs.feature_settings_dialog"

    main = _MainStub()
    settings = _SettingsStub()
    close = _CloseStub()
    feature = _FeatureStub()
    unknown = QWidget()
    child = QWidget(settings)
    attr = _AttrStub()
    try:
        assert brightness.window_scope(main) == "main"
        assert brightness.window_scope(settings) == "settings"
        assert brightness.window_scope(close) == "main"
        assert brightness.window_scope(feature) == "feature"
        assert brightness.window_scope(unknown) == "feature"  # 未登记窗口默认功能页面
        assert brightness.window_scope(child) == "settings"  # 未知子窗沿父窗口继承
        assert brightness.window_scope(attr) == "settings"  # 类属性覆盖优先于模块默认

        feature.setProperty("brightness_scope", "main")
        assert brightness.window_scope(feature) == "main"  # 动态属性优先
        assert brightness.window_scope_bit(settings) == BRIGHTNESS_SCOPE_SETTINGS
    finally:
        for w in (main, settings, close, feature, unknown, child, attr):
            w.close()


def test_global_brightness_scopes_apply_and_new_windows(qapp):
    wm = _ScopedProbe("main")
    ws = _ScopedProbe("settings")
    wf = _ScopedProbe("feature")
    extra = []
    for w in (wm, ws, wf):
        w.show()
    qapp.processEvents()
    try:
        # 仅主页面：主页面 50%，设置页/功能页保持 100%
        assert brightness.set_brightness(50, scopes=BRIGHTNESS_SCOPE_MAIN) == 50
        assert brightness.brightness_scopes() == BRIGHTNESS_SCOPE_MAIN
        qapp.processEvents()
        assert isinstance(wm.graphicsEffect(), _BrightnessEffect)
        assert wm.graphicsEffect().alpha() == dim_alpha(50)
        assert ws.graphicsEffect() is None and wf.graphicsEffect() is None

        # 生效范围内新 show 的窗口自动接管；范围外的新窗口不加特效
        wm2 = _ScopedProbe("main")
        wf2 = _ScopedProbe("feature")
        extra += [wm2, wf2]
        wm2.show()
        wf2.show()
        qapp.processEvents()
        assert isinstance(wm2.graphicsEffect(), _BrightnessEffect)
        assert wm2.graphicsEffect().alpha() == dim_alpha(50)
        assert wf2.graphicsEffect() is None

        # 勾选主页面 + 设置页面：两页 150%，功能页回到 100%
        brightness.set_brightness(150, scopes=BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_SETTINGS)
        qapp.processEvents()
        for w in (wm, wm2, ws):
            eff = w.graphicsEffect()
            assert isinstance(eff, _BrightnessEffect) and eff.gain() == pytest.approx(1.5)
        assert wf.graphicsEffect() is None and wf2.graphicsEffect() is None

        # 三个全勾：三页全部提亮
        brightness.set_brightness(150, scopes=BRIGHTNESS_SCOPES_ALL)
        qapp.processEvents()
        for w in (wm, ws, wf):
            eff = w.graphicsEffect()
            assert isinstance(eff, _BrightnessEffect) and eff.gain() == pytest.approx(1.5)

        # 只保留功能页面：保留滑杆亮度 150%，主页面/设置页面摘除特效回 100%
        assert brightness.set_brightness_scopes(BRIGHTNESS_SCOPE_FEATURE) == BRIGHTNESS_SCOPE_FEATURE
        qapp.processEvents()
        assert brightness.brightness_level() == 150
        assert wm.graphicsEffect() is None and ws.graphicsEffect() is None
        eff = wf.graphicsEffect()
        assert isinstance(eff, _BrightnessEffect) and eff.gain() == pytest.approx(1.5)

        # 一个都不勾：所有页面回到 100%（滑杆亮度值保留），全部摘除特效
        assert brightness.set_brightness_scopes(0) == 0
        qapp.processEvents()
        assert brightness.brightness_level() == 150
        for w in (wm, ws, wf, wm2, wf2):
            assert w.graphicsEffect() is None

        # apply_cfg_brightness 同时读取亮度值与作用页面掩码
        cfg = BgCfg()
        cfg.brightness = 140
        cfg.brightness_scopes = BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_FEATURE
        brightness.apply_cfg_brightness(cfg)
        qapp.processEvents()
        assert brightness.brightness_level() == 140
        assert brightness.brightness_scopes() == (BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_FEATURE)
        assert wm.graphicsEffect().gain() == pytest.approx(1.4)
        assert ws.graphicsEffect() is None
        assert wf.graphicsEffect().gain() == pytest.approx(1.4)
    finally:
        for w in [wm, ws, wf, *extra]:
            w.close()
        qapp.processEvents()
        brightness.set_brightness(100, BRIGHTNESS_SCOPES_ALL)


def test_settings_brightness_scope_buttons_removed_and_brightness_applies_globally(qapp, tmp_path):
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    cfg = BgCfg()
    win = _make_main(qapp, tmp_path, cfg)
    probe = _ScopedProbe("feature")
    probe.show()
    qapp.processEvents()
    dlg = None
    try:
        dlg = SettingsDialog(None, cfg, win, tmp_path / "用户数据" / "background.ini")
        dlg.show()
        qapp.processEvents()

        # 三个「主页面 / 设置页面 / 功能页面」作用页面按钮已移除；三种背景模式下均无按钮命中区
        for mode in ("color", "gradient", "image"):
            dlg.cfg.mode = mode
            dlg._invalidate()
            dlg._render_content_cache()
            L = dlg._layout()
            assert "bg_bright_y" in L and "bg_bright_scope_y" not in L
            assert not any(act == "brightness_scope" for _r, act, _arg in dlg._hits)
            assert len([r for r, act, _arg in dlg._hits if act == "brightness"]) == 1

        dlg.cfg.mode = "color"
        dlg._invalidate()
        dlg._render_content_cache()

        # 全局亮度滑杆仍可用：拖到约 150%，默认三页全部生效
        y = _brightness_hit_y(dlg)
        QTest.mouseClick(dlg, Qt.LeftButton, Qt.NoModifier, QPointF(450.0, y).toPoint())
        qapp.processEvents()
        assert 148 <= dlg.cfg.brightness <= 152
        assert dlg.cfg.brightness_scopes == BRIGHTNESS_SCOPES_ALL
        assert brightness.brightness_level() == dlg.cfg.brightness
        assert brightness.brightness_scopes() == BRIGHTNESS_SCOPES_ALL
        for w in (win, dlg, probe):
            eff = w.graphicsEffect()
            assert isinstance(eff, _BrightnessEffect) and eff.gain() == pytest.approx(1.5, abs=0.03)

        # 旧的作用页面/边框同步动作不再存在且不会改变配置
        dlg._activate("brightness_scope", BRIGHTNESS_SCOPE_MAIN)
        dlg._activate("framesyncset", None)
        dlg._activate("framesyncpanel", None)
        assert dlg.cfg.brightness_scopes == BRIGHTNESS_SCOPES_ALL
        assert dlg.cfg.frame_sync_settings is False and dlg.cfg.frame_sync_panel is False

        # 恢复默认：亮度回 100%，作用页面回全选
        dlg._restore_defaults()
        qapp.processEvents()
        assert dlg.cfg.brightness == 100 and dlg.cfg.brightness_scopes == BRIGHTNESS_SCOPES_ALL
        assert brightness.brightness_level() == 100 and brightness.brightness_scopes() == BRIGHTNESS_SCOPES_ALL
        for w in (win, dlg, probe):
            assert w.graphicsEffect() is None
    finally:
        if dlg is not None:
            dlg.close()
        probe.close()
        win.close()
        qapp.processEvents()
        brightness.set_brightness(100, BRIGHTNESS_SCOPES_ALL)


def test_brightness_scope_save_reload_and_global_preset_roundtrip(qapp, tmp_path):
    from heartwidget.config.global_presets import AUTO_SLOT, GlobalPresetStore
    from heartwidget.ui.dialogs.global_presets_dialog import GlobalPresetsDialog
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    cfg = BgCfg()
    cfg_path = tmp_path / "用户数据" / "background.ini"
    win = _make_main(qapp, tmp_path, cfg)
    win2 = None
    probe = _ScopedProbe("feature")
    probe.show()
    qapp.processEvents()
    dlg = None
    dlg2 = None
    gdlg = None
    try:
        dlg = SettingsDialog(None, cfg, win, cfg_path)
        dlg.show()
        qapp.processEvents()
        # 150% + 仅主页面/功能页面（设置页面不勾）
        dlg.cfg.brightness = 150
        dlg.cfg.brightness_scopes = BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_FEATURE
        dlg._emit()
        qapp.processEvents()
        assert win.graphicsEffect().gain() == pytest.approx(1.5, abs=0.03)
        assert probe.graphicsEffect().gain() == pytest.approx(1.5, abs=0.03)
        assert dlg.graphicsEffect() is None  # 设置页面未勾 → 设置窗本身 100%

        assert dlg._save() is True
        qapp.processEvents()
        saved_text = cfg_path.read_text(encoding="utf-8")
        assert "brightness=150" in saved_text
        assert "brightnessscopes=5" in saved_text

        disk = BgCfg.load(cfg_path)
        assert disk.brightness == 150
        assert disk.brightness_scopes == (BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_FEATURE)
        assert brightness.brightness_level() == 150
        assert brightness.brightness_scopes() == (BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_FEATURE)

        # 保存成功 → 整体预设 0 档自动快照也包含亮度范围
        store = GlobalPresetStore.for_cfg_path(cfg_path)
        auto = store.slot_cfg(AUTO_SLOT)
        assert auto is not None and auto.brightness == 150 and auto.brightness_scopes == 5

        # 模拟重启：读盘后主页面/功能页面 150%，设置页面 100%
        win.close()
        win2 = _make_main(qapp, tmp_path, disk)
        assert win2.graphicsEffect().gain() == pytest.approx(1.5, abs=0.03)
        assert probe.graphicsEffect().gain() == pytest.approx(1.5, abs=0.03)
        dlg2 = SettingsDialog(None, disk, win2, cfg_path)
        dlg2.show()
        qapp.processEvents()
        assert dlg2.cfg.brightness == 150 and dlg2.cfg.brightness_scopes == 5
        assert dlg2.graphicsEffect() is None  # 设置页面未勾选，新建设置窗也是 100%
        assert win2.graphicsEffect().gain() == pytest.approx(1.5, abs=0.03)

        # 手动整体预设 1 档：亮度 180% + 主页面/设置页面
        slot_cfg = disk.clone()
        slot_cfg.brightness = 180
        slot_cfg.brightness_scopes = BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_SETTINGS
        store.save_slot(1, slot_cfg)
        restored = store.slot_cfg(1)
        assert restored is not None and restored.brightness == 180 and restored.brightness_scopes == 3

        # 通过整体预设窗口加载 1 档：草稿与实时特效同步切到 180% 且仅主页面/设置页面生效
        gdlg = GlobalPresetsDialog(dlg2, cfg=dlg2.cfg, cfg_path=cfg_path, on_changed=dlg2._emit)
        gdlg._do_action("apply", 1)
        qapp.processEvents()
        assert dlg2.cfg.brightness == 180
        assert dlg2.cfg.brightness_scopes == (BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_SETTINGS)
        assert brightness.brightness_level() == 180
        assert brightness.brightness_scopes() == (BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_SETTINGS)
        assert win2.graphicsEffect().gain() == pytest.approx(1.8, abs=0.03)
        assert dlg2.graphicsEffect().gain() == pytest.approx(1.8, abs=0.03)
        assert probe.graphicsEffect() is None  # 功能页面未勾选 → 100%

        # 整体预设保存当前配置到 2 档并重新读盘确认范围与亮度都在
        gdlg._do_action("save", 2)
        saved_slot = store.slot_cfg(2)
        assert saved_slot is not None
        assert saved_slot.brightness == 180
        assert saved_slot.brightness_scopes == (BRIGHTNESS_SCOPE_MAIN | BRIGHTNESS_SCOPE_SETTINGS)
        info = GlobalPresetStore.for_cfg_path(cfg_path).slot_info(2)
        assert info["exists"] and info["saved_at"]
    finally:
        if gdlg is not None:
            gdlg.close()
        if dlg2 is not None:
            dlg2.close()
        if dlg is not None:
            dlg.close()
        try:
            if win2 is not None:
                win2.close()
        except Exception:
            pass
        try:
            win.close()
        except Exception:
            pass
        probe.close()
        qapp.processEvents()
        brightness.set_brightness(100, BRIGHTNESS_SCOPES_ALL)