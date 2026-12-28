"""UI 交互与全样式渲染回归测试（offscreen，不需要蓝牙/真实显示器）。"""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt  # noqa: E402
from PySide6.QtGui import QColor, QContextMenuEvent, QImage, QPainter, QPixmap  # noqa: E402

from heartwidget.config import BgCfg, PositionStore  # noqa: E402
from heartwidget.data.models import AcquisitionSnapshot, DeviceInfo  # noqa: E402
from heartwidget.ui import constants  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REAL_DATA = PROJECT_ROOT / "用户数据"


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


class FakeController:
    def __init__(self, snap: AcquisitionSnapshot, devices=()) -> None:
        self.snap = snap
        self.devices = list(devices)
        self.calls: list[tuple] = []

    def snapshot(self):
        return self.snap

    def visible_devices(self):
        return self.devices

    def connect_to(self, address):
        self.calls.append(("connect_to", int(address)))

    def rescan(self):
        self.calls.append(("rescan",))

    def close_device_panel(self):
        self.calls.append(("close_device_panel",))

    def open_device_panel(self):
        self.calls.append(("open_device_panel",))

    def manual_connect(self):
        self.calls.append(("manual_connect",))

    def stop(self):
        self.calls.append(("stop",))


class FakeWorker:
    def set_zone_names(self, names):
        self.names = tuple(names)

    def stop(self):
        pass


class FakeMusic:
    def __init__(self) -> None:
        self.paused = False
        self.current_path: str | None = None
        self.toggle_count = 0
        self.sync_calls: list[tuple] = []
        self.refreshed = 0

    def sync(self, bpm, connected, *, immediate=False):
        self.sync_calls.append((bpm, connected))

    def refresh(self):
        self.refreshed += 1

    def toggle_pause(self):
        self.toggle_count += 1
        self.paused = not self.paused
        return self.paused

    def stop(self):
        pass

    def shutdown(self):
        pass


def _snap(**kw) -> AcquisitionSnapshot:
    base = dict(
        status="已连接", panel_message="", panel_open=False, connected=True, busy=False,
        device_name="OPPO Watch 3 Pro", last_address=0x112233445566, hr=118,
        history=(100, 108, 114, 118), last_beat_wall=time.time() - 0.02,
    )
    base.update(kw)
    return AcquisitionSnapshot(**base)


def _devices():
    now = time.monotonic()
    return [
        DeviceInfo(address=0x112233445566, name="OPPO Watch 3 Pro", rssi=-46, seen=now, qualifies=True, is_last=True),
        DeviceInfo(address=0x112233445566, name="Xiaomi Smart Band 10", rssi=-58, seen=now, qualifies=True, is_last=False),
        DeviceInfo(address=0xA1B2C3D4E5F6, name="HRM-123", rssi=-71, seen=now, qualifies=True, is_last=False),
    ]


def _make_window(qapp, tmp_path, snap=None, devices=(), cfg=None, **kwargs):
    from heartwidget.ui.main_window import MainWindow

    (tmp_path / "用户数据").mkdir(exist_ok=True)
    store = PositionStore(tmp_path / "用户数据" / "position.ini")
    ctrl = FakeController(snap or _snap(), devices)
    worker = FakeWorker()
    music = FakeMusic()
    cfg_path = tmp_path / "用户数据" / "background.ini"
    cfg = cfg or BgCfg()
    win = MainWindow(
        cfg=cfg, cfg_path=cfg_path, pos_store=store, controller=ctrl,
        worker=worker, zone_music=music, root=tmp_path, **kwargs,
    )
    win.setGeometry(40, 40, win.width(), win.height())
    return win, ctrl, worker, music, store, cfg_path


# ----------------------------------------------------------------------
# 主窗口鼠标命中 / 预览 / 菜单 / 热键
# ----------------------------------------------------------------------
def test_main_window_click_regions_and_gesture(qapp, tmp_path, monkeypatch):
    from PySide6.QtTest import QTest

    calls = {"settings": 0, "spark": 0, "music": 0, "presets": 0}
    win, ctrl, worker, music, store, _ = _make_window(
        qapp, tmp_path,
        on_open_settings=lambda: calls.__setitem__("settings", calls["settings"] + 1),
        on_open_spark=lambda: calls.__setitem__("spark", calls["spark"] + 1),
        on_open_music_logic=lambda: calls.__setitem__("music", calls["music"] + 1),
        on_open_presets=lambda: calls.__setitem__("presets", calls["presets"] + 1),
    )
    win.show()
    qapp.processEvents()
    win._tick()
    qapp.processEvents()

    # 齿轮 → 打开设置
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.GEAR_RECT.center().toPoint())
    assert calls["settings"] == 1
    # 锁 → 锁定；锁定时齿轮/关闭不可点
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.LOCK_RECT.center().toPoint())
    assert win._locked is True
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.GEAR_RECT.center().toPoint())
    assert calls["settings"] == 1
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.CLOSE_RECT.center().toPoint())
    assert win._closing is False
    # 再点锁 → 解锁
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.LOCK_RECT.center().toPoint())
    assert win._locked is False

    # 曲线左缘 → 右缘滑动 → 监测面板
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, QPoint(10, 112))
    QTest.mouseMove(win, QPoint(300, 112), 10)
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, QPoint(300, 112))
    assert calls["spark"] == 1

    # 热键回调 → 暂停/继续音乐
    win._on_hotkey()
    assert music.toggle_count == 1

    # 右键菜单：用假 QMenu 验证菜单项与回调接线（不弹真实阻塞菜单）
    from heartwidget.ui import main_window as mw_mod

    class _Action:
        def __init__(self, text):
            self.text = text

    class FakeMenu:
        choice = None

        def __init__(self, parent=None):
            self.items = []
            self.by_text = {}
            self.style = ""

        def setStyleSheet(self, style):
            self.style = style

        def addAction(self, text):
            act = _Action(text)
            self.items.append(act)
            self.by_text[text] = act
            return act

        def addSeparator(self):
            self.items.append("---")

        def exec(self, *a, **k):
            return self.by_text.get(FakeMenu.choice)

    monkeypatch.setattr(mw_mod, "QMenu", FakeMenu)
    FakeMenu.choice = None
    win.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, QPoint(100, 60), QPoint(100, 60)))
    menu = FakeMenu()
    # 直接再建一次收集菜单项（通过 exec 返回值路径校验各项回调）
    labels = []
    orig_init = FakeMenu.__init__

    def record_init(self, parent=None):
        orig_init(self, parent)
        labels.append(self)

    FakeMenu.__init__ = record_init
    for text, key in (
        ("设置（样式 / 功能 / 预览）", "settings"),
        ("连接 / 换设备", None),
        ("音乐播放逻辑…", "music"),
        ("预设管理…", "presets"),
    ):
        before = calls.get(key, 0) if key else None
        FakeMenu.choice = text
        win.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, QPoint(100, 60), QPoint(100, 60)))
        if key:
            assert calls[key] == before + 1
        else:
            assert ("manual_connect",) in ctrl.calls
    menu_labels = [getattr(x, "text", x) for x in labels[-1].items]
    assert menu_labels[:3] == ["设置（样式 / 功能 / 预览）", "连接 / 换设备", "音乐播放逻辑…"]
    assert "退出" in menu_labels and "---" in menu_labels
    assert labels[-1].style  # 已应用 MENU_QSS
    FakeMenu.__init__ = orig_init

    win._closing = True
    win._timer.stop()
    win.close()


def test_lock_engages_closes_other_pages_and_blocks_reopen(qapp, tmp_path, monkeypatch):
    """锁定逻辑：未锁时设置/监控面板可正常打开；点锁上锁瞬间关闭其他页面，
    锁定期间齿轮/双击/左滑/拖拽/右键设置入口全部失效，解锁后恢复。"""
    from PySide6.QtTest import QTest
    from heartwidget.ui import main_window as mw_mod

    calls = {"settings": 0, "spark": 0, "lock": 0}
    win, ctrl, worker, music, store, _ = _make_window(
        qapp, tmp_path,
        on_open_settings=lambda: calls.__setitem__("settings", calls["settings"] + 1),
        on_open_spark=lambda: calls.__setitem__("spark", calls["spark"] + 1),
        on_lock_engaged=lambda: calls.__setitem__("lock", calls["lock"] + 1),
    )
    win.show()
    qapp.processEvents()
    win._tick()
    qapp.processEvents()

    def swipe_curve():
        QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, QPoint(10, 112))
        QTest.mouseMove(win, QPoint(300, 112), 10)
        QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, QPoint(300, 112))

    # —— 未锁：设置、左缘右滑监测面板都能正常打开 ——
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.GEAR_RECT.center().toPoint())
    assert calls["settings"] == 1
    swipe_curve()
    assert calls["spark"] == 1
    assert win._locked is False
    x0, y0 = win.x(), win.y()

    # —— 点锁上锁：触发「关闭主页面以外所有页面」回调 ——
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.LOCK_RECT.center().toPoint())
    assert win._locked is True
    assert calls["lock"] == 1
    assert store.load().locked is True  # 锁定状态持久化到 position.ini

    # —— 锁定期间：齿轮 / 双击顶栏 / 左缘右滑 / 拖拽 全部无效 ——
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.GEAR_RECT.center().toPoint())
    assert calls["settings"] == 1
    QTest.mouseDClick(win, Qt.LeftButton, Qt.NoModifier, QPoint(150, 12))
    assert calls["settings"] == 1
    swipe_curve()
    assert calls["spark"] == 1
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, QPoint(120, 12))
    QTest.mouseMove(win, QPoint(200, 60), 10)
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, QPoint(200, 60))
    assert (win.x(), win.y()) == (x0, y0)

    # —— 右键菜单：锁定时只留禁用提示 + 退出，没有设置/连接/音乐/预设入口 ——
    class _Action:
        def __init__(self, text):
            self.text = text
            self.enabled = True

        def setEnabled(self, value):
            self.enabled = bool(value)

    built: list = []

    class FakeMenu:
        choice = None

        def __init__(self, parent=None):
            self.items = []
            self.by_text = {}
            self.style = ""
            built.append(self)

        def setStyleSheet(self, style):
            self.style = style

        def addAction(self, text):
            act = _Action(text)
            self.items.append(act)
            self.by_text[text] = act
            return act

        def addSeparator(self):
            self.items.append("---")

        def exec(self, *a, **k):
            return self.by_text.get(FakeMenu.choice) if FakeMenu.choice else None

    monkeypatch.setattr(mw_mod, "QMenu", FakeMenu)
    FakeMenu.choice = "设置（样式 / 功能 / 预览）"
    win.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, QPoint(100, 60), QPoint(100, 60)))
    locked_menu = built[-1]
    assert [a.text for a in locked_menu.items if isinstance(a, _Action) and a.enabled] == ["退出"]
    assert any(isinstance(a, _Action) and not a.enabled and "已锁定" in a.text for a in locked_menu.items)
    assert "设置（样式 / 功能 / 预览）" not in locked_menu.by_text
    assert calls["settings"] == 1

    # —— 再点锁解锁：设置、左滑恢复；右键菜单恢复完整入口 ——
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.LOCK_RECT.center().toPoint())
    assert win._locked is False
    assert calls["lock"] == 1  # 解锁不触发关闭回调
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.GEAR_RECT.center().toPoint())
    assert calls["settings"] == 2
    swipe_curve()
    assert calls["spark"] == 2
    win.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, QPoint(100, 60), QPoint(100, 60)))
    unlocked_labels = [getattr(a, "text", a) for a in built[-1].items]
    assert "设置（样式 / 功能 / 预览）" in unlocked_labels and "退出" in unlocked_labels

    win._closing = True
    win._timer.stop()
    win.close()


def test_locked_blocks_connect_pill_and_lock_closure_includes_device_panel(qapp, tmp_path):
    from PySide6.QtTest import QTest

    win, ctrl, _, _, _, _ = _make_window(
        qapp, tmp_path, snap=_snap(connected=False, hr=0, status="等待手环广播…"),
    )
    win.show()
    qapp.processEvents()
    win._tick()
    qapp.processEvents()
    # 上锁后「连接手环」不再打开设备选择页
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.LOCK_RECT.center().toPoint())
    assert win._locked is True
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.CONNECT_RECT.center().toPoint())
    assert ("open_device_panel",) not in ctrl.calls
    # 若锁定时设备页恰好处于打开态（防御分支），也会被一并关闭
    ctrl.snap = _snap(connected=False, hr=0, status="等待手环广播…", panel_open=True)
    win._close_other_pages()
    assert ("close_device_panel",) in ctrl.calls
    win._closing = True
    win._timer.stop()
    win.close()


def test_main_window_drag_saves_position(qapp, tmp_path):
    from PySide6.QtTest import QTest

    win, ctrl, worker, music, store, _ = _make_window(qapp, tmp_path)
    win.show()
    qapp.processEvents()
    x0, y0 = win.x(), win.y()
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, QPoint(120, 12))
    QTest.mouseMove(win, QPoint(160, 42), 10)
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, QPoint(160, 42))
    assert (win.x(), win.y()) != (x0, y0)
    saved = store.load()
    assert (saved.x, saved.y) == (win.x(), win.y())
    win._closing = True
    win._timer.stop()
    win.close()


def test_connect_button_and_device_panel_clicks(qapp, tmp_path):
    from PySide6.QtTest import QTest
    from heartwidget.ui.main_window import MainWindow

    devices = _devices()
    win, ctrl, _, _, _, _ = _make_window(
        qapp, tmp_path, snap=_snap(connected=False, hr=0, status="等待手环广播…"), devices=devices,
    )
    win.show()
    qapp.processEvents()
    win._tick()
    qapp.processEvents()

    # 点击「连接手环」→ 打开设备面板
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.CONNECT_RECT.center().toPoint())
    assert ("open_device_panel",) in ctrl.calls

    # 设备面板打开状态
    ctrl.snap = _snap(connected=False, hr=0, status="等待手环广播…", panel_open=True, panel_message="选择要连接的设备")
    win._tick()
    qapp.processEvents()
    win.repaint()
    qapp.processEvents()
    assert win.height() == constants.HEIGHT_PANEL
    assert len(win._row_rects) == 3

    # 点第一行设备 → connect_to(地址)
    r = win._row_rects[0][0]
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, r.center().toPoint())
    assert ("connect_to", devices[0].address) in ctrl.calls

    # 重新扫描 / 取消
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.REFRESH_RECT.center().toPoint())
    assert ("rescan",) in ctrl.calls
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.CANCEL_RECT.center().toPoint())
    assert ("close_device_panel",) in ctrl.calls

    # 面板模式下点右上角 × → 应关闭面板（而不是被当成拖动）
    before = len([c for c in ctrl.calls if c == ("close_device_panel",)])
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.CLOSE_RECT.center().toPoint())
    after = len([c for c in ctrl.calls if c == ("close_device_panel",)])
    assert after == before + 1

    win._closing = True
    win._timer.stop()
    win.close()


def test_close_button_quits_window(qapp, tmp_path):
    from PySide6.QtTest import QTest

    win, ctrl, _, _, _, _ = _make_window(qapp, tmp_path)
    win.show()
    qapp.processEvents()
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.CLOSE_RECT.center().toPoint())
    assert win._closing is True
    assert ("stop",) in ctrl.calls


def test_main_window_is_taskbar_window_and_close_requests_prompt(qapp, tmp_path):
    from PySide6.QtTest import QTest

    calls: list[str] = []
    win, _ctrl, _worker, _music, _store, _cfg_path = _make_window(
        qapp, tmp_path, on_request_close=lambda: calls.append("request"))
    win.show()
    qapp.processEvents()
    flags = win.windowFlags()
    assert win.windowType() == Qt.Window
    assert bool(flags & Qt.FramelessWindowHint) is True
    assert bool(flags & Qt.WindowStaysOnTopHint) is True

    # 自绘 X 只发起关闭请求，不直接退出（由 app 的关闭弹窗决定去向）
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, constants.CLOSE_RECT.center().toPoint())
    assert calls == ["request"] and win._closing is False
    # 任务栏关闭 / Alt+F4 走同一个 closeEvent → request_close 入口
    win.close()
    qapp.processEvents()
    assert calls == ["request", "request"]
    assert win.isVisible() is True and win._closing is False

    win._closing = True
    win._timer.stop()
    win.close()


# ----------------------------------------------------------------------
# 全样式渲染（直接调用 painters，异常会直接抛出）
# ----------------------------------------------------------------------
def test_all_painters_render_without_error(qapp, tmp_path):
    from heartwidget.ui.painters.curve_panel import paint_curve_panel
    from heartwidget.ui.painters.decor import DECOR_NAMES, paint_decor
    from heartwidget.ui.painters.device_panel import paint_device_panel
    from heartwidget.ui.painters.header import HeaderState, paint_header
    from heartwidget.ui.painters.heart import HEART_PRESETS, paint_heart
    from heartwidget.ui.painters.readout import ReadoutState, paint_readout
    from heartwidget.ui.theme import ensure_fonts

    ensure_fonts()
    fa, fb = QColor("#38E8FF"), QColor("#F472B6")

    def canvas(w=320, h=140):
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)
        return img, p

    # 10 种动态心脏
    for key, _ in HEART_PRESETS:
        img, p = canvas()
        paint_heart(p, 100, 80, 80, 70, key, 1.3, pulse=0.12, col_a=fa, col_b=fb)
        p.end()
        assert not img.isNull()

    # 10 种装饰（逐个单独开启 + 全部开启）
    for i in range(len(DECOR_NAMES)):
        img, p = canvas()
        on = [j == i for j in range(10)]
        paint_decor(p, QRectF(0, 0, 320, 140), on, 1.7, fa, 0.6)
        p.end()
    img, p = canvas()
    paint_decor(p, QRectF(0, 0, 320, 140), [True] * 10, 2.3, fa, 0.9)
    p.end()

    # 4 种材质背景 + 缓存命中 + 图片模式
    from heartwidget.ui.painters.background import BackgroundCache, render_background

    for style in range(4):
        c = BgCfg()
        c.bgstyle = style
        pix = render_background(QSize(320, 140), c, root=tmp_path)
        assert not pix.isNull() and pix.size() == QSize(320, 140)
    cache = BackgroundCache()
    c = BgCfg()
    p1 = cache.get(QSize(320, 140), c, root=tmp_path)
    p2 = cache.get(QSize(320, 140), c, root=tmp_path)
    assert p1 is p2
    (tmp_path / "用户数据" / "背景").mkdir(parents=True, exist_ok=True)
    src = QPixmap(400, 300)
    src.fill(QColor("#204060"))
    src.save(str(tmp_path / "用户数据" / "背景" / "bg.png"))
    c.mode, c.image = "image", "背景\\bg.png"
    pix = render_background(QSize(320, 140), c, root=tmp_path)
    assert not pix.isNull()

    # 6 种字体样式 + 6 种波形 + 读数区 + 顶栏 + 设备页
    c = BgCfg()
    data = [100 + int(10 * (i % 7)) for i in range(40)]
    for style in range(6):
        c.fontstyle = style
        for wave in range(6):
            img, p = canvas()
            paint_curve_panel(p, constants.CURVE_RECT, data, wave=wave, font_a=fa, font_b=fb, t=1.1)
            p.end()
            assert not img.isNull()
    for show in (True, False):
        for pulse in (0.0, 0.16):
            img, p = canvas()
            cfg = BgCfg()
            paint_readout(
                p, 320,
                ReadoutState(hr=118 if show else 0, show_data=show, pulse=pulse, heart_image=None,
                             status_text="已连接" if show else "等待手环广播…"),
                cfg, 1.4, fa, fb,
            )
            p.end()
    for locked in (True, False):
        img, p = canvas()
        paint_header(p, 320, HeaderState(locked=locked, panel_open=False, label="过载",
                                         label_color=QColor("#FFD640"), accent=fa))
        p.end()
    devices = _devices()
    for devs in (devices, []):
        img, p = canvas(320, 292)
        rows = paint_device_panel(p, 320, message="选择要连接的设备", devices=devs, accent=fa, font_a=fa, font_b=fb)
        p.end()
        assert len(rows) == len(devs)

    # 自定义心脏图片
    (tmp_path / "用户数据" / "心脏").mkdir(parents=True, exist_ok=True)
    hp = QPixmap(64, 64)
    hp.fill(QColor("#FF3355"))
    hp.save(str(tmp_path / "用户数据" / "心脏" / "heart.png"))
    img, p = canvas()
    paint_heart(p, 100, 80, 80, 70, "心脏\\heart.png", 1.3, image=hp)
    p.end()


def test_main_window_renders_every_heart_decor_style_and_zone(qapp, tmp_path):
    from heartwidget.ui.painters.decor import DECOR_NAMES
    from heartwidget.ui.painters.heart import HEART_PRESETS

    win, ctrl, _, _, _, _ = _make_window(qapp, tmp_path, snap=_snap(hr=118, history=tuple(range(90, 130))))
    win.show()
    qapp.processEvents()
    base = BgCfg()
    for key, _ in HEART_PRESETS:
        c = base.clone()
        c.heart = key
        win.begin_preview(c)
        assert not win.grab().isNull()
    # 3D 心脏（内置模型 + 灵魂同步率里替换的 GLB 模型）
    c = base.clone()
    c.heart = "preset:3d"
    c.heart3d_scale = 18
    c.heart3d_theme = "zone"
    c.heart3d_particles = 120
    win.begin_preview(c)
    assert not win.grab().isNull()
    c.heart3d = "心脏\自定义.glb"
    win.begin_preview(c)
    assert not win.grab().isNull()  # 缺失模型自动回退内置 3D 心脏，不崩
    for i in range(len(DECOR_NAMES)):
        c = base.clone()
        c.decor_on = [j == i for j in range(10)]
        win.begin_preview(c)
        assert not win.grab().isNull()
    for style in range(4):
        c = base.clone()
        c.bgstyle = style
        win.begin_preview(c)
        assert not win.grab().isNull()
    for wave in range(6):
        c = base.clone()
        c.wave = wave
        win.begin_preview(c)
        assert not win.grab().isNull()
    for style in range(6):
        c = base.clone()
        c.fontstyle = style
        win.begin_preview(c)
        assert not win.grab().isNull()
    # 自定义心脏图片
    (tmp_path / "用户数据" / "心脏").mkdir(parents=True, exist_ok=True)
    hp = QPixmap(64, 64)
    hp.fill(QColor("#FF3355"))
    hp.save(str(tmp_path / "用户数据" / "心脏" / "heart.png"))
    c = base.clone()
    c.heart = "心脏\\heart.png"
    win.begin_preview(c)
    assert win._heart_pixmap(c.heart) is not None
    assert not win.grab().isNull()
    win.end_preview()
    for zone in range(5):
        win.set_preview_zone(zone)
        win.toggle_preview(True)
        assert win.preview_bpm == (45, 86, 118, 152, 175)[zone]
        assert not win.grab().isNull()
    win.toggle_preview(False)
    assert win.preview_bpm is None
    win._closing = True
    win._timer.stop()
    win.close()


# ----------------------------------------------------------------------
# 设置弹窗 / 调色器 / 预设管理 / 音乐逻辑 / 监测面板
# ----------------------------------------------------------------------
def test_settings_dialog_full_flow(qapp, tmp_path):
    from heartwidget.ui.dialogs.settings_dialog import SettingsDialog

    win, ctrl, worker, music, store, cfg_path = _make_window(qapp, tmp_path)
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    BgCfg().save(cfg_path)
    win.show()
    qapp.processEvents()

    dlg = SettingsDialog(win, win._cfg, win, cfg_path)
    dlg.show()
    qapp.processEvents()
    assert (dlg.width(), dlg.height()) == (620, 860)

    # 十个折叠分区标题存在且可点（含新增的「辅助窗口外观」分区）
    from PySide6.QtWidgets import QPushButton

    headers = [b for b in dlg.findChildren(QPushButton) if b.objectName() == "sectionHeader"]
    assert len(headers) == 10
    for b in headers:
        before = b.text()
        b.click()
        assert b.text() != before
        b.click()

    # 字体样式 / 心脏 / 装饰 / 区间开关 / DIY 阈值
    dlg._set_fontstyle(3)
    assert dlg.cfg.fontstyle == 3 and win.cfg.fontstyle == 3
    dlg._set_heart("preset:aemeathBlue")
    assert dlg.cfg.heart == "preset:aemeathBlue"
    assert "爱弥斯" in dlg._heart_label.text()
    dlg._set_all_decor(False)
    assert dlg.cfg.decor_on == [False] * 10
    dlg._toggle_decor(2, True)
    assert dlg.cfg.decor_on[2] is True
    for i in range(5):
        dlg._set_zone_on(i, False)
    assert all(r.isEnabled() for r in dlg._diy_rows)
    dlg._set_zone_on(1, True)
    assert not any(r.isEnabled() for r in dlg._diy_rows)
    dlg._set_custom_bpm(2, 130)
    assert dlg.cfg.custom_bpm[2] == 130

    # 选色器回调
    def fake_pick(initial_argb, on_preview=None, title="高级调色器"):
        c = QColor(10, 20, 30, 255)
        if on_preview:
            on_preview(c)
        return "FF0A141E"

    dlg.pick_color = fake_pick
    dlg._pick_color("c1")
    assert dlg.cfg.c1 == "FF0A141E"
    assert "FF0A141E" in dlg._color_buttons["c1"].text()

    # 选曲 / 背景图 / 心脏图
    mp3 = REAL_DATA / "音乐" / "过载" / "雨爱DJ.mp3"
    dlg.pick_file = lambda *a, **k: str(mp3)
    dlg._pick_music("zone_music", 1)
    assert dlg.cfg.zone_music[1].replace("/", "\\").endswith("雨爱DJ.mp3")
    assert "雨爱DJ.mp3" in dlg._music_labels[("zone_music", 1)].text()

    img = tmp_path / "bg_test.png"
    pm = QPixmap(80, 60)
    pm.fill(QColor("#123456"))
    pm.save(str(img))
    dlg.pick_file = lambda *a, **k: str(img)
    dlg._pick_background_image()
    assert dlg.cfg.mode == "image" and dlg.cfg.image == str(img)

    heart_img = tmp_path / "heart_test.png"
    hp = QPixmap(64, 64)
    hp.fill(QColor("#FF2244"))
    hp.save(str(heart_img))
    dlg.pick_file = lambda *a, **k: str(heart_img)
    dlg._pick_heart_image()
    assert dlg.cfg.heart == str(heart_img)

    # 预览开关（C# 语义：只有启用档位可被选中预览）
    dlg._set_zone_on(4, True)
    dlg._select_preview_zone(4)
    dlg._preview_btn.click()
    assert dlg._previewing is True and win.preview_bpm == 175
    assert "停止" in dlg._preview_btn.text()
    dlg._preview_btn.click()
    assert dlg._previewing is False and win.preview_bpm is None

    # 保存并应用
    saved_heart = dlg.cfg.heart
    saved_c1 = dlg.cfg.c1
    dlg._save()
    assert cfg_path.is_file()
    reloaded = BgCfg.load(cfg_path)
    assert reloaded.heart == saved_heart and reloaded.c1 == saved_c1
    assert reloaded.zone_music[1].replace("/", "\\").endswith("雨爱DJ.mp3")
    assert win._preview_cfg is None and win._cfg.c1 == saved_c1
    assert music.refreshed >= 1

    # 取消回滚
    dlg2 = SettingsDialog(win, win._cfg, win, cfg_path)
    dlg2.show()
    qapp.processEvents()
    old_c1 = win.cfg.c1
    dlg2.cfg.c1 = "FFFFFFFF"
    dlg2.window.update_preview(dlg2.cfg)
    assert win.cfg.c1 == "FFFFFFFF"
    dlg2.reject()
    assert win._preview_cfg is None and win.cfg.c1 == old_c1

    # 恢复默认：保留区间音乐 / zone_on
    win._cfg.zone_music[0] = "音乐\\过载\\雨爱DJ.mp3"
    win._cfg.zone_on[0] = False
    dlg3 = SettingsDialog(win, win._cfg, win, cfg_path)
    dlg3.cfg.c1 = "FF111111"
    dlg3.cfg.heart = "preset:holo"
    dlg3.cfg.zone_music[0] = "音乐\\过载\\雨爱DJ.mp3"
    dlg3.cfg.zone_on[0] = False
    dlg3._restore_defaults()
    assert dlg3.cfg.c1 == "FF050914" and dlg3.cfg.heart == ""
    assert dlg3.cfg.zone_music[0] == "音乐\\过载\\雨爱DJ.mp3"
    assert dlg3.cfg.zone_on[0] is False
    dlg3.reject()

    win._closing = True
    win._timer.stop()
    win.close()


def test_color_picker_dialog(qapp, tmp_path):
    from heartwidget.ui.dialogs.color_picker import ColorPickerDialog

    seen: list[QColor] = []
    dlg = ColorPickerDialog(None, QColor(0x38, 0xE8, 0xFF, 255), on_preview=seen.append)
    dlg.show()
    qapp.processEvents()
    assert (dlg.width(), dlg.height()) == (440, 620)
    assert not dlg.grab().isNull()
    assert dlg.selected_color().alpha() == 255

    dlg.set_hsv(hue=120, sat=200, val=180)
    assert dlg.hue == 120 and dlg.sat == 200 and dlg.val == 180
    assert len(seen) >= 1
    dlg._hex.blockSignals(True)
    dlg._hex.setText("80FF0000")
    dlg._hex.blockSignals(False)
    dlg._hex_entered()
    c = dlg.selected_color()
    assert (c.red(), c.green(), c.blue(), c.alpha()) == (255, 0, 0, 128)

    dlg._q_invert()
    c2 = dlg.selected_color()
    assert (c2.red(), c2.green(), c2.blue()) == (0, 255, 255)
    dlg._q_hsv(dv=28)
    dlg._q_hsv(sat_scale=0.28)
    dlg._q_random()
    dlg._q_complement()
    dlg._q_restore()
    r = dlg.selected_color()
    assert (r.red(), r.green(), r.blue(), r.alpha()) == (0x38, 0xE8, 0xFF, 255)

    # 鼠标点 HSV 方块 / 色相条 / 透明度滑块
    from PySide6.QtTest import QTest

    QTest.mouseClick(dlg._sv, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
    assert dlg.sat < 60 and dlg.val > 200
    QTest.mouseClick(dlg._hue_bar, Qt.LeftButton, Qt.NoModifier, QPoint(dlg._hue_bar.width() // 2, 5))
    assert 150 <= dlg.hue <= 210
    dlg._sliders["A"][0].setValue(64)
    assert dlg.selected_color().alpha() == 64
    dlg.reject()


def test_presets_music_logic_and_spark_window(qapp, tmp_path):
    from PySide6.QtTest import QTest
    from heartwidget.ui.dialogs.music_logic_dialog import MusicLogicDialog
    from heartwidget.ui.dialogs.presets_dialog import PresetsDialog
    from heartwidget.ui.spark_window import SparkWindow

    win, ctrl, _, music, store, cfg_path = _make_window(qapp, tmp_path)
    win._cfg.c1, win._cfg.c2, win._cfg.c3 = "FF010203", "FF040506", "FF070809"
    win._cfg.angle = 77
    win._cfg.bgstyle = 2
    presets = PresetsDialog(win, win, cfg_path)
    presets.show()
    qapp.processEvents()
    presets._save_slot(0)
    assert cfg_path.is_file() and win._cfg.bgp_on[0] is True
    win._cfg.c1 = "FFAAAAAA"
    win._cfg.angle = 10
    presets._apply_slot(0)
    assert win._cfg.c1 == "FF010203" and win._cfg.angle == 77 and win._cfg.bgstyle == 2
    presets._clear_slot(0)
    assert win._cfg.bgp_on[0] is False
    presets._apply_slot(0)  # 空槽位不应改变当前配置
    assert win._cfg.c1 == "FF010203"
    assert not presets.grab().isNull()
    presets.reject()

    music.current_path = str(REAL_DATA / "音乐" / "过载" / "雨爱DJ.mp3")
    ml = MusicLogicDialog(win, win)
    ml.show()
    qapp.processEvents()
    assert "雨爱DJ.mp3" in ml._status.text()
    ml._toggle_btn.click()
    assert music.paused is True and "继续" in ml._toggle_btn.text()
    ml.close()

    spark = SparkWindow()
    spark.show()
    qapp.processEvents()
    assert not spark.grab().isNull()
    QTest.keyClick(spark, Qt.Key_Escape)
    assert spark.isVisible() is False
    spark2 = SparkWindow()
    spark2.show()
    qapp.processEvents()
    QTest.mouseClick(spark2, Qt.LeftButton, Qt.NoModifier, QPoint(spark2.width() - 16, 16))
    assert spark2.isVisible() is False

    win._closing = True
    win._timer.stop()
    win.close()


def test_preview_button_lives_in_holo_section_and_toggles_preview(qapp, tmp_path):
    from heartwidget.ui.dialogs import settings_dialog as sd

    win, _ctrl, _worker, music, _store, cfg_path = _make_window(
        qapp, tmp_path, _snap(hr=88, connected=True))
    win.show()
    qapp.processEvents()
    dlg = sd.SettingsDialog(win, win._cfg.clone(), win, cfg_path)
    dlg.show()
    dlg._reveal = 1.0
    qapp.processEvents()

    # 底部固定栏不再有全局「预览」按钮；「取消」移到原预览位置，与「保存并应用」只留 6px 间距
    hit_bottom = dlg._hit_at(QPointF(459.0, 820.0))
    assert hit_bottom is not None and hit_bottom[0] == "cancel"
    assert sd._RCANCEL.x() == 420.0 and sd._RCANCEL.width() == 78.0
    assert sd._ROK.x() - sd._RCANCEL.right() == 6.0

    # 全息视界「预览」按钮紧挨在一键启用左侧（x=392..470，一键启用从 478 开始）
    L = dlg._layout()
    pr = sd._tier_preview_rect(L["tier_all"])
    assert pr.right() <= 470.5 and pr.height() == 22.0
    dlg._select_preview_zone(2)
    dlg._scroll_y = max(0.0, L["tier_all"] - 220.0)
    dlg._clamp_scroll()
    dlg._invalidate()
    qapp.processEvents()
    center = pr.center()
    screen_pt = QPointF(center.x(), center.y() - dlg._scroll_y)
    assert sd._BODY_TOP <= screen_pt.y() <= sd._BODY_BOTTOM
    hit = dlg._hit_at(screen_pt)
    assert hit is not None and hit[0] == "prev"

    dlg._activate("prev", None)
    assert dlg._previewing is True and win.preview_bpm == 118
    assert music.sync_calls[-1] == (120, True)  # 预览音频按第三档音乐门槛 120
    assert not dlg.grab().isNull()

    dlg._activate("prev", None)
    assert dlg._previewing is False and win.preview_bpm is None
    assert music.sync_calls[-1] == (88, True)
    dlg.reject()
    win._closing = True
    win._timer.stop()
    win.close()


def test_preview_plays_zone_music_and_switches_with_tier(qapp, tmp_path):
    from heartwidget.audio.zone_music import ZoneMusicManager
    from heartwidget.ui.main_window import MainWindow

    root = tmp_path
    for folder, name in (("过载", "雨爱DJ.mp3"), ("临界", "Borderline.mp2"), ("爆星", "拉海洛之心.mp3")):
        d = root / "用户数据" / "音乐" / folder
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(b"fake")

    class RecPlayer:
        def __init__(self):
            self.played: list[tuple[str, bool]] = []
            self.current_path: str | None = None

        def play(self, path, loop=True):
            self.played.append((str(path), loop))
            self.current_path = str(path)
            return True

        def pause(self):
            pass

        def resume(self):
            pass

        def stop(self):
            self.current_path = None

        def close(self):
            self.current_path = None

    player = RecPlayer()
    holder: dict = {}
    cfg = BgCfg()
    mgr = ZoneMusicManager(lambda: holder["win"].cfg, root=root, player=player)
    store = PositionStore(root / "用户数据" / "position.ini")
    win = MainWindow(
        cfg=cfg, cfg_path=root / "用户数据" / "background.ini", pos_store=store,
        controller=FakeController(_snap(hr=88, connected=True)), worker=FakeWorker(),
        zone_music=mgr, root=root,
    )
    holder["win"] = win
    win.begin_preview(cfg)

    win.set_preview_zone(2)
    win.toggle_preview(True)
    assert player.current_path and player.current_path.endswith("雨爱DJ.mp3")
    assert len(player.played) == 1
    win._tick()
    win._tick()
    assert len(player.played) == 1

    win.set_preview_zone(3)
    win.toggle_preview(True)
    assert player.current_path and player.current_path.endswith("Borderline.mp2")
    win.set_preview_zone(4)
    win.toggle_preview(True)
    assert player.current_path and player.current_path.endswith("拉海洛之心.mp3")
    assert len(player.played) == 3

    # 预览无音乐档位：停播
    win.set_preview_zone(0)
    win.toggle_preview(True)
    assert player.current_path is None
    # 再预览带音乐档位后退出预览：回到真实心率 88（同调，无音乐）→ 停播
    win.set_preview_zone(2)
    win.toggle_preview(True)
    assert player.current_path and player.current_path.endswith("雨爱DJ.mp3")
    win.toggle_preview(False)
    assert win.preview_bpm is None and player.current_path is None

    win._closing = True
    win._timer.stop()
    win.close()


def test_stale_heart_signal_stops_music_and_hidden_settings_ends_preview(qapp, tmp_path):
    from heartwidget.ui.dialogs import settings_dialog as sd

    win, ctrl, _worker, music, _store, cfg_path = _make_window(qapp, tmp_path)
    try:
        # 正常连接且心跳刚到达：允许区间音乐
        win._sync_zone_music()
        assert music.sync_calls[-1] == (118, True)
        # 蓝牙断开回调丢失/延迟：超过 10 秒无新心跳 → 必须按未连接停播
        ctrl.snap = _snap(connected=True, hr=118, last_beat_wall=time.time() - 11.0)
        win._sync_zone_music()
        assert music.sync_calls[-1] == (118, False)
        # 明确未连接（即使 last_beat_wall 残留最近时间）→ 停播
        ctrl.snap = _snap(connected=False, hr=0, last_beat_wall=time.time())
        win._sync_zone_music()
        assert music.sync_calls[-1] == (0, False)

        # 设置窗预览：显示时按预览 BPM 播；一旦隐藏（任意路径）立刻结束预览并回到真实未连接状态
        win.show()
        qapp.processEvents()
        win.set_preview_zone(2)
        dlg = sd.SettingsDialog(win, win._cfg.clone(), win, cfg_path)
        dlg._reveal = 1.0
        dlg.show()
        qapp.processEvents()
        dlg._toggle_preview()
        assert win.preview_bpm == 118  # 界面预览心率保持原版 118
        assert music.sync_calls[-1] == (120, True)  # 音乐第三档门槛 120
        dlg.hide()
        qapp.processEvents()
        assert win.preview_bpm is None
        assert music.sync_calls[-1] == (0, False)
    finally:
        win._closing = True
        win._timer.stop()
        win.close()


def test_curve_swipe_can_start_under_digits_and_ends_near_right(qapp, tmp_path):
    """右滑打开监测面板：起手范围放宽到标题栏以下任意位置，右侧宽限范围更大，
    且以拖动中到达过的最右位置为准；短暂无心率数据时也能滑出。"""
    from PySide6.QtTest import QTest
    from heartwidget.ui import constants

    calls = {"spark": 0}
    win, ctrl, _worker, _music, _store, _cfg = _make_window(
        qapp, tmp_path, snap=_snap(hr=78, connected=True),
        on_open_spark=lambda: calls.__setitem__("spark", calls["spark"] + 1),
    )
    try:
        win.show()
        qapp.processEvents()
        win._tick()
        qapp.processEvents()

        def swipe(x0, x1, y=112):
            QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, QPoint(x0, y))
            QTest.mouseMove(win, QPoint(x1, y), 10)
            QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, QPoint(x1, y))
            qapp.processEvents()

        width = win.width()
        assert width == constants.WIDTH
        assert constants.SWIPE_ZONE_TOP <= 22.0
        assert constants.SWIPE_END_RIGHT_MARGIN >= 90.0

        # 原起点（「8」下方附近）、右侧宽限区内释放：打开
        swipe(90, width - constants.SWIPE_END_RIGHT_MARGIN + 2)
        assert calls["spark"] == 1

        # 旧版盲区（x 在 24~84 之间）现在也能起手：打开
        swipe(45, 245)
        assert calls["spark"] == 2

        # 标题栏以下、旧曲线带上方（如心形/数字附近 y=40）也能起手：打开
        swipe(30, 250, y=40)
        assert calls["spark"] == 3

        # 更靠近右缘的宽限：x=235 已进入右侧 90px 宽限区：打开
        swipe(100, 235)
        assert calls["spark"] == 4

        # 快速划过右侧后回拖再松手：仍按到达过的最右位置触发：打开
        QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, QPoint(70, 112))
        QTest.mouseMove(win, QPoint(250, 112), 10)
        QTest.mouseMove(win, QPoint(150, 112), 10)
        QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, QPoint(150, 112))
        qapp.processEvents()
        assert calls["spark"] == 5

        # 只滑一小段、没到右侧宽限区：不打开
        swipe(10, 110)
        assert calls["spark"] == 5

        # 虽向右滑得多，但还没到右侧宽限区（x=220 < 230）：不打开
        swipe(90, 220)
        assert calls["spark"] == 5

        # 在右侧原地轻点/小幅拖动，位移不足：不打开
        swipe(280, 300)
        assert calls["spark"] == 5

        # 全程从左滑到右（旧操作习惯）仍可用
        swipe(10, 300)
        assert calls["spark"] == 6

        # 心率短暂为 0 / 未连接时，从 Connect 按钮以外区域右滑仍可打开面板
        ctrl.snap = _snap(hr=0, connected=False, status="未连接")
        win._tick()
        qapp.processEvents()
        swipe(30, 250)
        assert calls["spark"] == 7
    finally:
        win._closing = True
        win._timer.stop()
        win.close()


def test_zone_label_rapid_clicks_do_not_open_settings(qapp, tmp_path):
    """顶栏区间名（如「同调」）只展示状态：连续快速点击不应误触双击打开设置页。"""
    from PySide6.QtTest import QTest

    calls = {"settings": 0}
    win, ctrl, _worker, _music, _store, _cfg = _make_window(
        qapp, tmp_path, snap=_snap(hr=80, connected=True),
        on_open_settings=lambda: calls.__setitem__("settings", calls["settings"] + 1),
    )
    try:
        win.show()
        qapp.processEvents()
        win._tick()
        qapp.processEvents()
        label, _col = win._header_label(ctrl.snapshot(), win.cfg, False, True, 80)
        assert label == "同调"
        ly = win._layout_now()
        zone_pt = QPoint(int(ly.z_right - 10), 14)
        assert win._in_zone_label(QPointF(zone_pt))

        # 连点多次（含系统判定的双击事件）都不应打开设置页
        for _ in range(5):
            QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, zone_pt)
            QTest.mouseDClick(win, Qt.LeftButton, Qt.NoModifier, zone_pt)
            qapp.processEvents()
        assert calls["settings"] == 0

        # 顶栏空白区域双击仍保留原入口（不影响原有打开设置方式）
        QTest.mouseDClick(win, Qt.LeftButton, Qt.NoModifier, QPoint(150, 12))
        qapp.processEvents()
        assert calls["settings"] == 1
    finally:
        win._closing = True
        win._timer.stop()
        win.close()